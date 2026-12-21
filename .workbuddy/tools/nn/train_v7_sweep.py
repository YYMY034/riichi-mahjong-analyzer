#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v7 扫描：主力头（秩目标 MLP）的容量 / 训练量 / 正则。

★为什么扫这个★
v6 的集成里 `mlp_rank_avg` 是绝对主力：
    mlp_rank_avg  Q 0.3842  ρ +0.7318   ← 单独就顶掉集成一半
    lin_pw        Q 0.4368  ρ +0.7095
    mlp_lw2       Q 0.4577  ρ +0.6925   ← 最弱，等权给它 1/3 是浪费
    ens_eq        Q 0.3651  ρ +0.7369
集成只比最好的单头好 0.019，说明**瓶颈在主头本身**，不在组合方式。
而主头一直是 (96,48) / 80 epoch / l2=1e-4，从没扫过。

★口径★
同一份 real_v6 + 同一套折划分（种子 20261028，按局分组），
每折 1 个 seed，只比 Q损失 / ρ / 相对点炮。挑出来的配置再用 3 seed 复核。
"""
import argparse
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from grid_oof import spearman, paired_t                  # noqa: E402
from train_heads import build_design_pd                  # noqa: E402
from train_mlp_v4 import mlp_fit_predict                 # noqa: E402
from train_nn_v3 import make_rank_target                 # noqa: E402

N_FOLD = 5
FOLD_SEED = 20261028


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
    ap.add_argument('--seeds', type=int, default=1)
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

    cfgs = [
        # (hidden, epochs, lr, l2)
        ((96, 48), 80, 2.5e-3, 1e-4),        # 现行基线
        ((96, 48), 160, 2.5e-3, 1e-4),
        ((192, 96), 80, 2.5e-3, 1e-4),
        ((192, 96), 160, 2.5e-3, 1e-4),
        ((256, 128), 160, 2.5e-3, 1e-4),
        ((192, 96), 160, 1e-3, 1e-4),
        ((192, 96), 160, 2.5e-3, 1e-3),
        ((192, 96), 160, 2.5e-3, 1e-5),
    ]

    print('决策 %d / 维数 %d / 折 %d / 每配置 seed %d'
          % (len(ids), X.shape[1], N_FOLD, args.seeds))
    print('%-18s %6s %8s %8s %8s %8s'
          % ('配置(hidden,ep,lr,l2)', '秒', 'Q损失', 'ρ', '相对点炮', 'vs基线'))
    base = None
    results = []
    for hidden, ep, lr, l2 in cfgs:
        pv = np.full(len(q), np.nan)
        t0 = time.time()
        for k, hold in enumerate(folds):
            tr = [i for i in ids if int(seed[i]) not in hold]
            te = [i for i in ids if int(seed[i]) in hold]
            rtr, rte = rows_of(tr), rows_of(te)
            acc = None
            for s in range(args.seeds):
                p, _ = mlp_fit_predict(X[rtr], rk[rtr], X[rte], ptr, tr, te,
                                       hidden=hidden, epochs=ep, lr=lr, l2=l2,
                                       seed=s * 17 + k, loss='mse')
                acc = p if acc is None else acc + p
            pv[rte] = acc / args.seeds
        dq = np.zeros(len(ids)); rl = np.full(len(ids), np.nan)
        dh = np.zeros(len(ids)); bh = np.zeros(len(ids))
        for m, i in enumerate(ids):
            s, e = ptr[i], ptr[i + 1]
            b = s + int(np.argmax(q[s:e]))
            j = s + int(np.argmax(pv[s:e]))
            dq[m] = q[b] - q[j]; dh[m] = hz[j]
            bh[m] = np.nanmean(hz[s:e])
            rl[m] = spearman(pv[s:e], q[s:e])
        rel = dh.mean() / np.nanmean(bh)
        if base is None:
            base = dq
        d = base - dq
        t, p = paired_t(d)
        tag = '%dx%d/ep%d/lr%g/l2%g' % (hidden[0], hidden[1], ep, lr, l2)
        print('%-18s %6.0f %8.4f %+8.4f %8.3f %+8.4f(p=%.2f)'
              % (tag, time.time() - t0, dq.mean(), np.nanmean(rl), rel,
                 d.mean(), p))
        results.append((tag, dq.mean(), np.nanmean(rl), rel, d.mean(), p))

    results.sort(key=lambda r: r[1])
    print('\n按 Q损失 排序：')
    for r in results:
        print('  %-34s Q %.4f  ρ %+0.4f  相对点炮 %.3f' % r[:4])
    return 0


if __name__ == '__main__':
    sys.exit(main())
