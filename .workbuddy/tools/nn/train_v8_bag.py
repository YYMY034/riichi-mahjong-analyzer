#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v8b：多样性实验 —— 按局 bootstrap 采样 vs 只换随机初始化。

★为什么试这个★
seed 曲线（1→8）把主力头从 0.4426 降到 0.3755，但集成 Q 反而从 0.3651 涨到 0.3696。
主力头更准了，集成没变好 —— 说明瓶颈是**成员之间太相关**，不是成员不够准。
换初始化只能改变训练轨迹，样本集完全一样，所以几个 seed 的错误高度同步。

按局 bootstrap（每次有放回抽局）会改变**训练样本本身**，
理论上能把成员间的误差相关度压下去。这是比「多训几个 seed」更对症的杠杆。

口径：同一套 5 折（种子 20261028，按局分组），比较
  A. 3 seed 换初始化（现行）
  B. 3 seed 按局 bootstrap
每个成员都只用训练折里的局，测试折完全不碰。
"""
import argparse
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from grid_oof import spearman, paired_t        # noqa: E402
from train_heads import build_design_pd        # noqa: E402
from train_mlp_v4 import mlp_fit_predict        # noqa: E402
from train_nn_v3 import make_rank_target        # noqa: E402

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
    ap.add_argument('--n-seed', type=int, default=3)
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

    out = {m: np.full(len(q), np.nan) for m in ('plain', 'bag')}
    t0 = time.time()
    for fi, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        rte = rows_of(te)
        # A. 只换初始化
        acc = None
        for s in range(args.n_seed):
            p, _ = mlp_fit_predict(X[rows_of(tr)], rk[rows_of(tr)], X[rte],
                                   ptr, tr, te, seed=s * 17 + fi, loss='mse')
            acc = p if acc is None else acc + p
        out['plain'][rte] = acc / args.n_seed
        # B. 按局 bootstrap（有放回抽局）
        acc = None
        rng = np.random.default_rng(9000 + fi)
        by_game = {}
        for i in tr:
            by_game.setdefault(int(seed[i]), []).append(i)
        gl = sorted(by_game)
        for s in range(args.n_seed):
            pick = rng.choice(gl, size=len(gl), replace=True)
            bag = [i for g in pick for i in by_game[g]]
            bag = sorted(set(bag))          # 去重：同一局抽中两次不重复计权重
            p, _ = mlp_fit_predict(X[rows_of(bag)], rk[rows_of(bag)], X[rte],
                                   ptr, bag, te, seed=s * 17 + fi, loss='mse')
            acc = p if acc is None else acc + p
        out['bag'][rte] = acc / args.n_seed
        print('  折%d（%.0fs）' % (fi, time.time() - t0), flush=True)

    print('\n%-8s %8s %8s %8s %8s' % ('方案', 'Q损失', 'ρ', '点炮率', '相对点炮'))
    res = {}
    for m in ('plain', 'bag'):
        v = out[m]
        dq = np.zeros(len(ids)); rl = np.full(len(ids), np.nan)
        dh = np.zeros(len(ids)); bh = np.zeros(len(ids))
        for k, i in enumerate(ids):
            s, e = ptr[i], ptr[i + 1]
            b = s + int(np.argmax(q[s:e]))
            j = s + int(np.argmax(v[s:e]))
            dq[k] = q[b] - q[j]; dh[k] = hz[j]
            bh[k] = np.nanmean(hz[s:e])
            rl[k] = spearman(v[s:e], q[s:e])
        res[m] = dq
        print('%-8s %8.4f %+8.4f %8.5f %8.3f'
              % (m, dq.mean(), np.nanmean(rl), dh.mean(),
                 dh.mean() / np.nanmean(bh)))
    d = res['plain'] - res['bag']
    t, p = paired_t(d)
    print('bootstrap − 换初始化：ΔQ %+0.4f（t=%+0.2f, p=%.4f）'
          % (d.mean(), t, p))
    return 0


if __name__ == '__main__':
    sys.exit(main())
