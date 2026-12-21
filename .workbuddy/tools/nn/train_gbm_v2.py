# -*- coding: utf-8 -*-
"""把「决策内去均值」这条线压到极限：GBM 的四种组内目标 + 与线性 pairwise 的集成。

★★ 核心洞察（来自 diag_nonlinear.py）★★
普通 GBM oof Q 损失 0.86 —— 比线性还差，因为它把容量花在拟合**组间方差**上。
q 的总方差里 70.7% 是组间（「这手牌值 30 点还是 5 点」），
而决策只关心组内 29.3%（「这 11 张里切哪张」）。
按决策内去均值后，同一个 GBM 的 oof 变成 Q 0.5196 / ρ 0.7357 —— 全场最好。

所以「怎么训练」的答案是：**换目标的归一化方式**，不是换损失、不是加容量。

★★ 四种组内目标，差在「一个决策该占多少权重」★★
1. `dm`    ：y = q − mean(q_in_decision)
   问题：q 组内跨度大的决策（一次满贯级判断）梯度也大，主导训练。
2. `std`   ：y = (q − mean) / std_in_decision
   每个决策权重相等。但跨度小的决策（几乎并列）被放大到和跨度大的一样重要，
   而它们的 q 本身可能是噪声。
3. `rank`  ：y = 组内秩 → [−1, 1]
   完全丢掉「差多少点」，只学顺序。对 ρ 最直接，但对 ΔQ 不敏感。
4. `rank_w`：`rank` 目标 × 权重 std_in_decision
   顺序优先，但让「真的差很多点」的决策说话更响。

★★ 还要测一件事：线性 pairwise 加去均值有没有用 ★★
没有。pairwise 用的是 s_i − s_j，组内常数自动消掉，去均值是恒等变换。
所以去均值只对**无不变性的模型**（GBM/MLP）有增益 —— 这条要写清楚，
否则会误以为「去均值是通用技巧」。

用法：
  python train_gbm_v2.py
"""
import os
import pickle
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd  # noqa: E402
from grid_oof import spearman, paired_t  # noqa: E402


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
    return dict(q=q, ptr=ptr, seed=seed, X=X, pd=pd, rel=rel,
                hz=hz, hv=hv, cols=cols,
                dcost=np.where(np.isfinite(hv), hz * hv, 0.0))


def main():
    from sklearn.ensemble import HistGradientBoostingRegressor
    import train_pairwise as TP

    D = build_X()
    q, ptr, seed, X, pd, rel = D['q'], D['ptr'], D['seed'], D['X'], D['pd'], D['rel']
    hz, dcost = D['hz'], D['dcost']
    n_dec = len(ptr) - 1
    ids = [i for i in range(n_dec) if ptr[i + 1] - ptr[i] >= 2
           and np.isfinite(X[ptr[i]:ptr[i + 1]]).all()]

    def rows_of(dd):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in dd])

    all_i = rows_of(ids)
    games = np.array(sorted({int(seed[i]) for i in ids}))
    np.random.default_rng(20261028).shuffle(games)
    folds = [set(games[k::5].tolist()) for k in range(5)]

    # ---------- 组内统计量 ----------
    mu_in = np.zeros(len(q))
    sd_in = np.zeros(len(q))
    rk_in = np.zeros(len(q))
    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        v = q[s:e]
        m = v.mean()
        sd = v.std()
        mu_in[s:e] = m
        sd_in[s:e] = sd if sd > 1e-9 else 1.0
        # 组内秩 → [−1, 1]
        order = np.argsort(np.argsort(v, kind='stable'), kind='stable')
        rk_in[s:e] = (order / max(e - s - 1, 1)) * 2.0 - 1.0
    sd_med = np.median(sd_in[all_i])
    print('组内 q 标准差：中位 %.3f  p90 %.3f  max %.3f'
          % (sd_med, np.percentile(sd_in[all_i], 90), sd_in[all_i].max()))

    # 去均值特征（训练和预测都要用同一定义 —— 组内减均值）
    Xd = X.copy()
    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        Xd[s:e] -= Xd[s:e].mean(axis=0)

    def gbm(**kw):
        p = dict(max_iter=500, learning_rate=0.05, max_leaf_nodes=31,
                 min_samples_leaf=30, l2_regularization=1.0,
                 early_stopping=False, random_state=0)
        p.update(kw)
        return HistGradientBoostingRegressor(**p)

    # 四种目标
    targets = {
        'dm':     (q - mu_in, None),
        'std':    ((q - mu_in) / sd_in, None),
        'rank':   (rk_in, None),
        'rank_w': (rk_in, sd_in),      # 权重
    }

    pv = {k: np.full(len(q), np.nan) for k in targets}
    pv['ens'] = np.full(len(q), np.nan)
    pv['lin_pw'] = np.full(len(q), np.nan)

    print('\n开始 5 折训练（4 个 GBM 变体 + 线性 pairwise）')
    t_all = time.time()
    for k, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        rtr, rte = rows_of(tr), rows_of(te)
        for nm, (y, w) in targets.items():
            m = gbm()
            if w is None:
                m.fit(Xd[rtr], y[rtr])
            else:
                m.fit(Xd[rtr], y[rtr], sample_weight=w[rtr])
            p = m.predict(Xd[rte])
            # 还原到 q 尺度
            if nm == 'std':
                p = p * sd_in[rte] + mu_in[rte]
            elif nm == 'rank':
                p = p * sd_med + mu_in[rte]
            elif nm == 'rank_w':
                p = p * sd_med + mu_in[rte]
            else:
                p = p + mu_in[rte]
            pv[nm][rte] = p
        # 线性 pairwise（组内尺度，加回组内均值以便与 GBM 可比）
        TP.ptr_global = ptr
        mp = TP.fit_pairwise(X, q, ptr, tr, iters=400, lr=0.05)
        pv['lin_pw'][rte] = TP.pred(mp, X[rte]) + mu_in[rte]
        print('  折%d 完成（%.0fs）' % (k, time.time() - t_all), flush=True)

    # 集成：GBM(dm) 与线性 pairwise 在组内 z 尺度上平均
    def z_in(v):
        o = v.copy()
        for i in ids:
            s, e = ptr[i], ptr[i + 1]
            seg = o[s:e]
            sd = seg.std()
            o[s:e] = (seg - seg.mean()) / (sd if sd > 1e-9 else 1.0)
        return o

    zz = {k: z_in(pv[k]) for k in pv}
    for nm in ('dm', 'std', 'rank', 'rank_w', 'lin_pw'):
        zz[nm] = z_in(pv[nm])
    pv['ens'] = 0.5 * zz['dm'] + 0.5 * zz['lin_pw']
    pv['ens2'] = 0.5 * zz['rank'] + 0.5 * zz['lin_pw']
    pv['ens3'] = (zz['dm'] + zz['rank'] + zz['lin_pw']) / 3.0

    # ---------- 评估 ----------
    def evaluate(v, lam):
        dq = np.zeros(len(ids)); rl = np.full(len(ids), np.nan)
        dh = np.zeros(len(ids)); dd = np.zeros(len(ids))
        for m, i in enumerate(ids):
            s, e = ptr[i], ptr[i + 1]
            b = s + int(np.argmax(q[s:e]))
            if lam > 0:
                sc = v[s:e] - lam * rel[s:e]
            else:
                sc = v[s:e]
            j = s + int(np.argmax(sc))
            dq[m] = q[b] - q[j]
            dh[m] = hz[j]
            dd[m] = dcost[b] - dcost[j]
            rl[m] = spearman(v[s:e], q[s:e])
        return dq, rl, dh, dd

    print('\n' + '=' * 92)
    print('λ=0（纯排序，不加危险闸门）')
    print('=' * 92)
    print('  %-10s %10s %10s %10s' % ('头', 'Q损失', 'ρ', '点炮率'))
    base = None
    res = {}
    for nm in ('lin_pw', 'dm', 'std', 'rank', 'rank_w', 'ens', 'ens2', 'ens3'):
        dq, rl, dh, dd = evaluate(pv[nm], 0.0)
        res[nm] = (dq, rl, dh, dd)
        print('  %-10s %10.4f %+10.4f %10.5f' % (nm, dq.mean(), np.nanmean(rl), dh.mean()))
        if nm == 'lin_pw':
            base = (dq, rl, dh, dd)

    print('\n  相对线性 pairwise 的配对检验（局级聚类）：')
    gid = np.array([int(seed[i]) for i in ids])
    ug = np.array(sorted(set(gid.tolist())))
    grp = {s: np.where(gid == s)[0] for s in ug}

    def gm(v):
        return np.array([np.nanmean(v[grp[s]]) for s in ug])

    for nm in ('dm', 'std', 'rank', 'rank_w', 'ens', 'ens2', 'ens3'):
        a_q = res[nm][0] - base[0]
        a_r = res[nm][1] - base[1]
        t1, p1 = paired_t(gm(a_q))
        t2, p2 = paired_t(gm(a_r))
        print('    %-8s ΔQ %+0.4f (t=%+0.2f p=%.3f)   Δρ %+0.4f (t=%+0.2f p=%.4f)'
              % (nm, a_q.mean(), t1, p1, np.nanmean(a_r), t2, p2))

    # ---------- λ 扫描（危险闸门） ----------
    print('\n' + '=' * 92)
    print('λ 扫描（危险闸门；各头的分数尺度不同，必须各自重扫）')
    print('=' * 92)
    print('  %-8s %s' % ('头', '  '.join('%13s' % ('λ=%g' % l) for l in (0, 0.5, 1.0, 1.5, 2.0))))
    best = {}
    for nm in ('lin_pw', 'dm', 'rank', 'ens', 'ens3'):
        cells = []
        for lam in (0.0, 0.5, 1.0, 1.5, 2.0):
            dq, rl, dh, dd = evaluate(pv[nm], lam)
            cells.append('%5.3f/%6.4f' % (dq.mean(), dh.mean()))
            if nm not in best or dq.mean() < best[nm][1]:
                best[nm] = (lam, dq.mean(), dh.mean(), np.nanmean(rl))
        print('  %-8s %s' % (nm, '  '.join('%13s' % c for c in cells)))
    print('\n  各头最优 λ（按 Q 损失）：')
    for nm, (lam, qq, hh, rr) in best.items():
        print('    %-8s λ=%-4g Q %.4f  点炮率 %.5f  ρ %+.4f' % (nm, lam, qq, hh, rr))

    # ---------- 两半区稳健性 ----------
    print('\n' + '=' * 92)
    print('两半区稳健性（λ=0，Δ 相对线性 pairwise）')
    print('=' * 92)
    g2 = ug.copy()
    np.random.default_rng(7).shuffle(g2)
    h1 = set(g2[:len(g2) // 2].tolist())
    m1 = np.array([int(seed[i]) in h1 for i in ids])
    for nm in ('dm', 'rank', 'ens', 'ens3'):
        a_q = res[nm][0] - base[0]
        a_r = res[nm][1] - base[1]
        print('  %-8s ΔQ 半区1 %+0.4f / 半区2 %+0.4f    Δρ 半区1 %+0.4f / 半区2 %+0.4f'
              % (nm, a_q[m1].mean(), a_q[~m1].mean(),
                 np.nanmean(a_r[m1]), np.nanmean(a_r[~m1])))

    # ---------- 存最好的头 ----------
    win = min(best, key=lambda k: best[k][1])
    print('\n  按 Q 损失最优的头：%s（λ=%g）' % (win, best[win][0]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
