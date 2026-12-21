# -*- coding: utf-8 -*-
"""决定性检验：瓶颈是**模型容量（非线性）**还是**信息本身**？

★★ 为什么必须做这个 ★★
`diag_headroom.py` 显示线性 ridge 的泛化 gap 只有 0.02（in-sample 0.6327 vs
oof 0.6531）。但那只是**线性模型类**内部的 gap —— 它说明「在 86 维线性空间里
已经榨干」，不能说明「86 维里没有非线性结构」。
特征分辨率检验又显示硬缺口只有 0.16%，所以「特征太粗」也被否证。

剩下两种可能：
  A. 86 维里有**非线性**结构，线性头抓不到 → 换非线性头就能降。
  B. 86 维对 q 的解释力本来就到顶了（组内 R² 0.41）→ 只能加信息。

区分方法：梯度提升树（GBM）。
  · GBM 的 in-sample 损失远低于线性 → 结构是**非线性**的（支持 A）
  · GBM 的 oof 损失也低于线性 → A 成立，换头即可
  · GBM 的 oof 损失 ≈ 线性 → B 成立，必须加信息

★★ 三个头同折对照 ★★
  linear-ridge（现状） / linear-pairwise / gbm-mse / gbm-pairwise-ish
注意 GBM 优化的是 MSE，不是排序 —— 所以还要看 ρ 和 Q 损失，
不能只看 MSE。MSE 低而 ρ 不升，说明它在拟合 q 的绝对尺度（无用）。

用法：
  python diag_nonlinear.py
"""
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd  # noqa: E402
from train_danger import ridge_fit, ridge_pred  # noqa: E402
from grid_oof import spearman  # noqa: E402


def build_X():
    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    z = np.load(os.path.join(HERE, 'buffer', 'j1_oof.npz'), allow_pickle=True)
    q = d['q'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    F = build_design_pd(d['feats'].astype(np.float64),
                        d['aux'].astype(np.float64), ptr)
    pd = np.nan_to_num(z['pd'].astype(np.float64), nan=0.0)
    cols = z['cols'].astype(np.int64)
    rel = np.zeros(len(q))
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        p = pd[s:e]
        mn, mx = p.min(), p.max()
        rel[s:e] = (p - mn) / (mx - mn) if mx - mn > 1e-6 else 0.0
    F2 = np.concatenate([F, pd.reshape(-1, 1), rel.reshape(-1, 1)], axis=1)
    X = F2[:, cols]
    return dict(q=q, ptr=ptr, seed=seed, X=X, pd=pd,
                hz=hz, hv=hv, cols=cols)


def main():
    from sklearn.ensemble import HistGradientBoostingRegressor

    D = build_X()
    q, ptr, seed, X, pd = D['q'], D['ptr'], D['seed'], D['X'], D['pd']
    n_dec = len(ptr) - 1
    ids = [i for i in range(n_dec) if ptr[i + 1] - ptr[i] >= 2
           and np.isfinite(X[ptr[i]:ptr[i + 1]]).all()]

    def rows_of(dd):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in dd])

    all_i = rows_of(ids)
    games = np.array(sorted({int(seed[i]) for i in ids}))
    np.random.default_rng(20261028).shuffle(games)
    folds = [set(games[k::5].tolist()) for k in range(5)]

    def metrics(pv):
        dq, rl = np.zeros(len(ids)), np.full(len(ids), np.nan)
        for m, i in enumerate(ids):
            s, e = ptr[i], ptr[i + 1]
            b = s + int(np.argmax(q[s:e]))
            j = s + int(np.argmax(pv[s:e]))
            dq[m] = q[b] - q[j]
            rl[m] = spearman(pv[s:e], q[s:e])
        return dq, rl

    print('=' * 88)
    print('瓶颈定位：线性 vs 非线性（GBM），同折')
    print('=' * 88)
    print('  决策 %d / 行 %d / 特征 %d 维' % (len(ids), len(all_i), X.shape[1]))

    # ---------- 线性 ridge ----------
    t0 = time.time()
    pv_lin_in = ridge_pred(ridge_fit(X[all_i], q[all_i], l2=3.0), X)
    pv_lin = np.full(len(q), np.nan)
    for hold in folds:
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        m = ridge_fit(X[rows_of(tr)], q[rows_of(tr)], l2=3.0)
        pv_lin[rows_of(te)] = ridge_pred(m, X[rows_of(te)])
    print('\n  线性 ridge 用时 %.0fs' % (time.time() - t0))

    # ---------- GBM ----------
    def gbm_fit(Xtr, ytr, **kw):
        p = dict(max_iter=400, learning_rate=0.06, max_leaf_nodes=31,
                 min_samples_leaf=40, l2_regularization=1.0,
                 early_stopping=False, random_state=0)
        p.update(kw)
        return HistGradientBoostingRegressor(**p).fit(Xtr, ytr)

    t0 = time.time()
    gb_in = gbm_fit(X[all_i], q[all_i])
    pv_gb_in = gb_in.predict(X)
    print('  GBM in-sample 用时 %.0fs' % (time.time() - t0))

    t0 = time.time()
    pv_gb = np.full(len(q), np.nan)
    for k, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        m = gbm_fit(X[rows_of(tr)], q[rows_of(tr)])
        pv_gb[rows_of(te)] = m.predict(X[rows_of(te)])
        print('    折%d 完成' % k, flush=True)
    print('  GBM oof 用时 %.0fs' % (time.time() - t0))

    # ---------- 组内去均值的 GBM（去掉决策级偏移，逼它学排序） ----------
    t0 = time.time()
    Xd = X.copy(); qd = q.copy()
    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        Xd[s:e] -= Xd[s:e].mean(axis=0)
        qd[s:e] -= qd[s:e].mean()
    pv_gd = np.full(len(q), np.nan)
    for hold in folds:
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        m = gbm_fit(Xd[rows_of(tr)], qd[rows_of(tr)])
        pv_gd[rows_of(te)] = m.predict(Xd[rows_of(te)])
    print('  GBM 组内去均值 oof 用时 %.0fs' % (time.time() - t0))

    # ---------- 汇总 ----------
    print('\n' + '=' * 88)
    print('结果')
    print('=' * 88)
    print('  %-22s %10s %10s %10s' % ('头', 'Q损失', 'ρ', 'MSE(q)'))
    rows = []
    for nm, pv in (('线性 ridge  in-sample', pv_lin_in),
                   ('线性 ridge  oof', pv_lin),
                   ('GBM        in-sample', pv_gb_in),
                   ('GBM        oof', pv_gb),
                   ('GBM 组内去均值 oof', pv_gd)):
        dq, rl = metrics(pv)
        mse = np.nanmean((pv[all_i] - q[all_i]) ** 2)
        rows.append((nm, dq.mean(), np.nanmean(rl), mse))
        print('  %-22s %10.4f %+10.4f %10.3f' % (nm, dq.mean(), np.nanmean(rl), mse))

    print('\n  泛化 gap：')
    print('    线性：Q %+0.4f  ρ %+0.4f  MSE %+0.3f'
          % (rows[1][1] - rows[0][1], rows[1][2] - rows[0][2], rows[1][3] - rows[0][3]))
    print('    GBM ：Q %+0.4f  ρ %+0.4f  MSE %+0.3f'
          % (rows[3][1] - rows[2][1], rows[3][2] - rows[2][2], rows[3][3] - rows[2][3]))

    print('\n  ★ 判读 ★')
    gb_in_gain = rows[2][1] - rows[0][1]
    gb_oof_gain = rows[3][1] - rows[1][1]
    print('    GBM 的 in-sample Q 损失比线性好 %+0.4f' % gb_in_gain)
    print('    GBM 的 oof      Q 损失比线性好 %+0.4f' % gb_oof_gain)
    if gb_in_gain < -0.10 and gb_oof_gain < -0.03:
        print('    → 结论 A：存在非线性结构，且能泛化 ⇒ **换非线性头有效**')
    elif gb_in_gain < -0.10 and gb_oof_gain >= -0.03:
        print('    → 结论 A-：非线性结构存在但泛化不了 ⇒ 数据量不够，加数据有效')
    else:
        print('    → 结论 B：86 维特征对 q 的解释力已到顶 ⇒ **必须加信息**')

    # 参照：pairwise 线性头
    print('\n  参照（前面已测，同折）：线性 pairwise oof Q损失 0.5229 / ρ +0.6931')
    print('  若 GBM oof 打不过 pairwise，说明「换损失」比「换容量」更划算。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
