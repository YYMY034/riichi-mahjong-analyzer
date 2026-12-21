# -*- coding: utf-8 -*-
"""诚实版 A/B：用 **oof 头**量同一条 ΔQ，全程只在一个坐标系里算。

★★ 为什么不能跨文件逐行比 ★★
`real_v5.npz`（OFF）和 `ab_ens.npz`（ON）两次导出的**候选块行序不同**：
实测 `engine` 96.7% 相同、`best` 只有 66.4%、`q` 只有 86.1% 相同。
同一批牌、同一批候选，但块内顺序被打乱了（ON 那次 `rescore_final`
改过 results 顺序，导出侧记录的候选顺序跟着变）。
所以 `eng_off[i]` 与 `eng_on[i]` **不是同一个候选**，逐行相减毫无意义。
`ab_compare.py` 用 `(seed, turn)` + 牌名配对，是正确做法。

★★ 那为什么还要这个脚本 ★★
因为 `ab_ens.npz` 是拿**全量 ckpt** 导出的 —— 2440 个决策全在训练集里，
`ab_compare` 报的 ΔQ −0.67 是**样本内**的，不能当线上预期。
但重跑一次 23 分钟的导出只为换 oof 头不值得：**重放是固定牌谱**，
候选集合与 q 完全相同，所以只要在 `real_v5` 自己的坐标系里，
把「引擎推荐」和「oof 头推荐」都取出来，就能得到同一个量的诚实估计。

★★ 三个口径 ★★
  A. 引擎推荐（real_v5 的 `engine`）
  C. oof 头推荐（ens_b 的 oof 分数 argmax）
  B. 全量头 —— 由 `ab_compare.py` 单独给出（样本内，虚高）
分母统一用 `best`（Mortal 的策略选择），与 `ab_compare` 对齐。

用法：
  python ab_honest.py
"""
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def main():
    import train_pairwise as TP
    from train_heads import build_design_pd
    from train_nn_v3 import make_rank_target
    from train_mlp_v4 import mlp_fit_predict
    from grid_oof import paired_t

    d = np.load(os.path.join(HERE, 'buffer', 'real_v5.npz'), allow_pickle=True)
    z = np.load(os.path.join(HERE, 'buffer', 'j1_oof.npz'), allow_pickle=True)

    q = d['q'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    best = d['best'].astype(np.int64)
    eng = d['engine'].astype(np.int64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    danger = hz * hv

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
    X = np.concatenate([F, pd.reshape(-1, 1), rel.reshape(-1, 1)], axis=1)[:, cols]

    n_dec = len(ptr) - 1
    ids = [i for i in range(n_dec) if ptr[i + 1] - ptr[i] >= 2
           and np.isfinite(X[ptr[i]:ptr[i + 1]]).all()]
    games = np.array(sorted({int(seed[i]) for i in ids}))
    np.random.default_rng(20261028).shuffle(games)
    folds = [set(games[k::5].tolist()) for k in range(5)]
    rk = make_rank_target(q, ptr, ids)

    def rows_of(dd):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in dd])

    # ---------- oof ens_b 分数 ----------
    cache = os.path.join(HERE, 'buffer', 'ens_oof_scores.npz')
    if os.path.exists(cache):
        ens = np.load(cache)['ens']
        print('读取缓存的 oof 集成分 %s' % os.path.basename(cache))
    else:
        keys = ['rank0', 'rank1', 'rank2', 'lw2', 'pw']
        pv = {k: np.full(len(q), np.nan) for k in keys}
        print('重算 oof 集成分（5 折，约 2 分钟）')
        t0 = time.time()
        for k, hold in enumerate(folds):
            tr = [i for i in ids if int(seed[i]) not in hold]
            te = [i for i in ids if int(seed[i]) in hold]
            rtr, rte = rows_of(tr), rows_of(te)
            for s in range(3):
                p, _ = mlp_fit_predict(X[rtr], rk[rtr], X[rte], ptr, tr, te,
                                       seed=s * 17 + k, loss='mse')
                pv['rank%d' % s][rte] = p
            p, _ = mlp_fit_predict(X[rtr], q[rtr], X[rte], ptr, tr, te,
                                   seed=5 + k, loss='listwise', tau=2.0)
            pv['lw2'][rte] = p
            TP.ptr_global = ptr
            mp = TP.fit_pairwise(X, q, ptr, tr, iters=400, lr=0.05)
            pv['pw'][rte] = TP.pred(mp, X[rte])
            print('  折%d 完成（%.0fs）' % (k, time.time() - t0), flush=True)

        def z_in(v):
            o = v.copy()
            for i in ids:
                s, e = ptr[i], ptr[i + 1]
                seg = o[s:e]
                sd = seg.std()
                o[s:e] = (seg - seg.mean()) / (sd if sd > 1e-9 else 1.0)
            return o

        rank_avg = (pv['rank0'] + pv['rank1'] + pv['rank2']) / 3.0
        ens = (z_in(rank_avg) + z_in(pv['lw2']) + z_in(pv['pw'])) / 3.0
        np.savez(cache, ens=ens)
        print('→ 缓存到 %s' % os.path.basename(cache))

    # ---------- 同坐标系配对 ----------
    print('\n' + '=' * 86)
    print('诚实 A/B（全部在 real_v5 坐标系内；分母 = `best`）')
    print('=' * 86)
    L_a, L_c, H_a, H_c, D_a, D_c = [], [], [], [], [], []
    P_a, P_c = [], []
    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        b = int(best[i])
        g = int(eng[i])
        if not (s <= b < e) or not (s <= g < e):
            continue
        j = s + int(np.argmax(ens[s:e]))
        P_a.append(g); P_c.append(j)
        L_a.append(q[b] - q[g]); H_a.append(hz[g]); D_a.append(danger[g])
        L_c.append(q[b] - q[j]); H_c.append(hz[j]); D_c.append(danger[j])
    L_a, L_c = np.array(L_a), np.array(L_c)
    H_a, H_c = np.array(H_a), np.array(H_c)
    D_a, D_c = np.array(D_a), np.array(D_c)
    P_a, P_c = np.array(P_a), np.array(P_c)
    n = len(L_a)

    def nmean(v):
        v = v[np.isfinite(v)]
        return float(v.mean()) if len(v) else float('nan')

    print('  可评估决策 %d' % n)
    print('  %-18s %10s %10s %12s' % ('口径', 'Q损失', '点炮率', '放铳损失'))
    print('  %-18s %10.4f %10.5f %12.4f'
          % ('A 引擎推荐', L_a.mean(), H_a.mean(), nmean(D_a)))
    print('  %-18s %10.4f %10.5f %12.4f'
          % ('C oof 头（诚实）', L_c.mean(), H_c.mean(), nmean(D_c)))

    dq = L_c - L_a
    t, p = paired_t(dq)
    dh = H_c - H_a
    th, ph = paired_t(dh)
    print('\n  ΔQ（C − A） = %+0.4f  配对 t=%+.2f  p=%.2g' % (dq.mean(), t, p))
    print('  Δ点炮率    = %+0.5f（%+.1f%%）  p=%.3g'
          % (dh.mean(), 100 * dh.mean() / H_a.mean(), ph))
    okd = np.isfinite(D_a) & np.isfinite(D_c)
    dd = (D_c - D_a)[okd]
    td, pdd = paired_t(dd)
    print('  Δ放铳损失  = %+0.4f  配对 t=%+.2f  p=%.3g  （本口径：Δ>0 = 改善）'
          % (dd.mean(), td, pdd))
    print('  换手率 = %.1f%%（%d/%d）'
          % (100 * np.mean(P_c != P_a), int((P_c != P_a).sum()), n))

    # 两半区
    gid = np.array([int(seed[i]) for i in ids
                    if ptr[i + 1] - ptr[i] >= 2
                    and np.isfinite(X[ptr[i]:ptr[i + 1]]).all()
                    and ptr[i] <= best[i] < ptr[i + 1]
                    and ptr[i] <= eng[i] < ptr[i + 1]])
    ug = np.array(sorted(set(gid.tolist())))
    np.random.default_rng(7).shuffle(ug)
    h1 = set(ug[:len(ug) // 2].tolist())
    m1 = np.array([int(s) in h1 for s in gid])
    print('\n  两半区 ΔQ：半区1 %+0.4f / 半区2 %+0.4f'
          % (dq[m1].mean(), dq[~m1].mean()))

    # 改判子集
    ch = P_c != P_a
    print('\n  在改判的 %d 个里：改善 %.1f%% / 变差 %.1f%%'
          % (ch.sum(), 100 * np.mean(dq[ch] < -1e-9), 100 * np.mean(dq[ch] > 1e-9)))
    print('  其中 ΔQ = %+0.4f' % dq[ch].mean())

    print('\n  ★ 参照 ★')
    print('    ab_compare 的全量头（样本内）ΔQ = −0.6714')
    print('    本脚本 oof 头（诚实）      ΔQ = %+0.4f' % dq.mean())
    print('    诚实值约为样本内的 %.0f%%'
          % (100 * dq.mean() / -0.6714))
    return 0


if __name__ == '__main__':
    sys.exit(main())
