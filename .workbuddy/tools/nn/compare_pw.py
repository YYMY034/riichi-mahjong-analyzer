# -*- coding: utf-8 -*-
"""pairwise 头 vs 当前部署的 ridge 头：同折 oof 上的正式对照。

★★ 为什么这是干净对照 ★★
两个头的特征、折划分、危险列完全相同，唯一区别是**损失函数**
（ridge 拟合 q 的绝对值 vs 决策内成对 logistic）。
所以差异只能归因于损失，不能归因于数据或特征。

★★ 判据（与前面几轮一致）★★
· ΔQ 两半区都负
· Δ放铳率两半区都不升
· 局级聚类配对 t 检验

用法：
  python compare_pw.py
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from grid_oof import paired_t, spearman  # noqa: E402


def main():
    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    dcost = np.where(np.isfinite(hv), hz * hv, 0.0)

    z = np.load(os.path.join(HERE, 'buffer', 'j1_oof.npz'), allow_pickle=True)
    pd = z['pd'].astype(np.float64)

    # ridge 的 oof 预测在 j1_oof.npz 里；pairwise 的重训一次拿 oof
    pv_ridge = z['pv'].astype(np.float64)
    import train_pairwise as TP
    from train_heads import build_design_pd
    Fm = d['feats'].astype(np.float64)
    Am = d['aux'].astype(np.float64)
    F = build_design_pd(Fm, Am, ptr)
    TP.ptr_global = ptr
    X = TP.build_X(F, pd, z['cols'].astype(np.int64))
    n_dec = len(ptr) - 1
    ids = [i for i in range(n_dec) if ptr[i + 1] - ptr[i] >= 2
           and np.isfinite(X[ptr[i]:ptr[i + 1]]).all()]
    games = np.array(sorted({int(seed[i]) for i in ids}))
    np.random.default_rng(20261028).shuffle(games)
    folds = [set(games[k::5].tolist()) for k in range(5)]

    def rows_of(dd):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in dd])

    pv_pair = np.full(len(q), np.nan)
    for k, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        mp = TP.fit_pairwise(X, q, ptr, tr, iters=400, lr=0.05)
        pv_pair[rows_of(te)] = TP.pred(mp, X[rows_of(te)])
        print('  折%d 完成' % k, flush=True)

    recs = [dict(s=ptr[i], e=ptr[i + 1], seed=int(seed[i]))
            for i in ids]
    n = len(recs)
    gid = np.array([r['seed'] for r in recs])
    ug = np.array(sorted(set(gid.tolist())))
    grp = {s: np.where(gid == s)[0] for s in ug}

    def gmean(v):
        out = []
        for ix in grp.values():
            sub = v[ix][np.isfinite(v[ix])]
            out.append(sub.mean() if len(sub) else np.nan)
        return np.array(out)

    def evaluate(pv, lam):
        dq = np.zeros(n); dd = np.zeros(n); dh = np.zeros(n)
        rl = np.full(n, np.nan)
        for m, r in enumerate(recs):
            s, e = r['s'], r['e']
            b = s + int(np.argmax(q[s:e]))
            p = pd[s:e]
            mn, mx = p.min(), p.max()
            rel = (p - mn) / (mx - mn) if mx - mn > 1e-6 else np.zeros_like(p)
            sc = pv[s:e] - lam * rel
            j = s + int(np.argmax(sc))
            dq[m] = q[b] - q[j]
            dd[m] = dcost[b] - dcost[j]
            dh[m] = hz[j]
            rl[m] = spearman(sc, q[s:e])
        return dq, dd, dh, rl

    LAM_R, LAM_P = 1.5, 1.5
    rq, rd, rh, rr = evaluate(pv_ridge, LAM_R)
    pq, pd_, ph, pr = evaluate(pv_pair, LAM_P)

    print('\n' + '=' * 88)
    print('同折 oof 对照（top全部 候选；ridge λ=%g vs pairwise λ=%g）'
          % (LAM_R, LAM_P))
    print('=' * 88)
    print('  %-10s %9s %10s %10s %9s' % ('头', 'Q损失', '放铳损失', '放铳率', 'ρ'))
    print('  %-10s %9.4f %10.4f %10.5f %+9.4f'
          % ('ridge', rq.mean(), rd.mean(), rh.mean(), np.nanmean(rr)))
    print('  %-10s %9.4f %10.4f %10.5f %+9.4f'
          % ('pairwise', pq.mean(), pd_.mean(), ph.mean(), np.nanmean(pr)))

    print('\n  配对比较（pairwise − ridge）：')
    for nm, a in (('ΔQ', pq - rq), ('Δ放铳', pd_ - rd),
                  ('Δ放铳率', ph - rh), ('Δρ', pr - rr)):
        t, p = paired_t(gmean(a))
        print('    %-9s %+0.4f  t=%+0.2f  p=%.4f' % (nm, np.nanmean(a), t, p))

    games2 = ug.copy()
    np.random.default_rng(7).shuffle(games2)
    h1 = set(games2[:len(games2) // 2].tolist())
    m1 = np.array([r['seed'] in h1 for r in recs])
    print('\n  两半区：')
    for nm, a in (('ΔQ', pq - rq), ('Δ放铳率', ph - rh)):
        print('    %-9s 半区1 %+0.4f  半区2 %+0.4f' %
              (nm, a[m1].mean(), a[~m1].mean()))

    print('\n  通道分解（pairwise 相对 Mortal 最优的剩余损失）：')
    dv = pq - pd_
    print('    打点通道 %+0.4f（%.0f%%）  放铳通道 %+0.4f（%.0f%%）'
          % (dv.mean(), 100 * dv.mean() / pq.mean(),
             pd_.mean(), 100 * pd_.mean() / pq.mean()))
    print('\n  参照：ridge λ=1.5 的打点 %+0.4f / 放铳 %+0.4f'
          % ((rq - rd).mean(), rd.mean()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
