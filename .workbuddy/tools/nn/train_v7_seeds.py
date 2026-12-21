#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v7：seed 平均的学习曲线（1→10 个 seed 的 Q/ρ 曲线）。

★为什么专测这个★
扫描证明**加大网络 / 训练更久全部更差**（ep160 Q 0.4426→0.4880，
192x96→0.4702），说明当前 (96,48)/80ep 已经在过拟合边界上。
而 1 seed 0.4426 → 3 seed 平均 0.3842（−13%），
说明这个模型的**方差**远大于它的**偏差**问题 ——
继续降损失的正确方向是「多训几个取平均」，不是「把单个训得更强」。

这里一次训 10 个 seed，然后看前 k 个的平均，画出边际收益，
决定线上到底放几个（每个 seed 是一个 55KB 的 npz，推理时多一次前向）。
"""
import argparse
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from grid_oof import spearman                  # noqa: E402
from train_heads import build_design_pd        # noqa: E402
from train_mlp_v4 import mlp_fit_predict       # noqa: E402
from train_nn_v3 import make_rank_target       # noqa: E402

N_FOLD = 5
FOLD_SEED = 20261028
K_MAX = 10


def load(npz, pd_path):
    d = np.load(os.path.join(HERE, npz), allow_pickle=True)
    z = np.load(os.path.join(HERE, pd_path), allow_pickle=True)
    q = d['q'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    hz = d['hz'].astype(np.float64)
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
    return dict(q=q, ptr=ptr, seed=seed, hz=hz, X=F2[:, cols])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--npz', default='buffer/real_v6.npz')
    ap.add_argument('--pd', default='buffer/j1_oof_v6.npz')
    ap.add_argument('--k', type=int, default=K_MAX)
    args = ap.parse_args()

    D = load(args.npz, args.pd)
    q, ptr, seed, X, hz = D['q'], D['ptr'], D['seed'], D['X'], D['hz']
    n_dec = len(ptr) - 1
    ids = [i for i in range(n_dec)
           if ptr[i + 1] - ptr[i] >= 2
           and np.isfinite(X[ptr[i]:ptr[i + 1]]).all()]
    rk = make_rank_target(q, ptr, ids)
    games = np.array(sorted({int(seed[i]) for i in ids}))
    np.random.default_rng(FOLD_SEED).shuffle(games)
    folds = [set(games[k::N_FOLD].tolist()) for k in range(N_FOLD)]

    def rows_of(dd):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in dd])

    # 每折训 k 个 seed，把每个 seed 的预测都存下来
    P = [np.full(len(q), np.nan) for _ in range(args.k)]
    t0 = time.time()
    for fi, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        rtr, rte = rows_of(tr), rows_of(te)
        for s in range(args.k):
            p, _ = mlp_fit_predict(X[rtr], rk[rtr], X[rte], ptr, tr, te,
                                   seed=s * 31 + fi, loss='mse')
            P[s][rte] = p
        print('  折%d 完成 %d 个 seed（%.0fs）'
              % (fi, args.k, time.time() - t0), flush=True)

    print('\n%-6s %8s %8s %8s %8s' % ('k', 'Q损失', 'ρ', '相对点炮', '相对 k=1'))
    base = None
    for k in range(1, args.k + 1):
        v = np.nanmean(np.stack([P[j] for j in range(k)]), axis=0)
        dq = np.zeros(len(ids)); rl = np.full(len(ids), np.nan)
        dh = np.zeros(len(ids)); bh = np.zeros(len(ids))
        for m, i in enumerate(ids):
            s, e = ptr[i], ptr[i + 1]
            b = s + int(np.argmax(q[s:e]))
            j = s + int(np.argmax(v[s:e]))
            dq[m] = q[b] - q[j]; dh[m] = hz[j]
            bh[m] = np.nanmean(hz[s:e])
            rl[m] = spearman(v[s:e], q[s:e])
        if base is None:
            base = dq.mean()
        print('%-6d %8.4f %+8.4f %8.3f %8.3f'
              % (k, dq.mean(), np.nanmean(rl),
                 dh.mean() / np.nanmean(bh), dq.mean() / base))
    return 0


if __name__ == '__main__':
    sys.exit(main())
