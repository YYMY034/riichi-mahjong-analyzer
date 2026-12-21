#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v7 实验：① 场况 ctx 到底值多少 ② 集成权重能不能学出来（替代等权）。

两件事都只动训练侧，不碰引擎。

★为什么 ctx 值得单独测★
`ctx` 是 6 个场况量（分差 / 顺位 / 剩余牌山 / 庄家 / 局进度 / 分差离散度），
在 `real_v6.npz` 里一直躺着，**从来没进过任何训练矩阵**。
它在同一决策内是常数，所以：
  · 线性头对它完全无感 —— 常数项只给所有候选加同一个数，argmax 不变
  · MLP 能通过非线性把它当**调制器**用（"落后时少看危险度"）← 押し引き
所以这个实验看的是「MLP + ctx 能不能学到交互」，不是「加了几列特征」。

★为什么 stacking 要嵌套★
4~5 个权重虽然少，但直接用「同一批 oof 拟合并评估」会偏乐观。
这里每折只用**其余折**的 oof 分数拟合权重，再预测本折，口径与模型选择一致。
"""
import argparse
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from grid_oof import spearman, paired_t                  # noqa: E402
from train_danger import ridge_fit, ridge_pred           # noqa: E402
from train_heads import build_design_pd                  # noqa: E402
from train_mlp_v4 import mlp_fit_predict                 # noqa: E402
from train_nn_v3 import make_rank_target                 # noqa: E402
import train_pairwise as TP                              # noqa: E402

N_FOLD = 5
FOLD_SEED = 20261028


def load(npz, pd_path, use_ctx):
    d = np.load(os.path.join(HERE, npz), allow_pickle=True)
    z = np.load(os.path.join(HERE, pd_path), allow_pickle=True)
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
    parts = [F, pd.reshape(-1, 1), rel.reshape(-1, 1)]
    if use_ctx:
        ctx = d['ctx'].astype(np.float64)          # (n_dec, 6)
        assert ctx.shape[0] == len(ptr) - 1, ctx.shape
        wide = np.zeros((len(q), ctx.shape[1]))
        for i in range(len(ptr) - 1):
            wide[ptr[i]:ptr[i + 1]] = ctx[i]
        parts.append(wide)
    F2 = np.concatenate(parts, axis=1)
    if use_ctx:
        keep = list(cols) + list(range(88, 88 + ctx.shape[1]))
    else:
        keep = list(cols)
    return dict(q=q, ptr=ptr, seed=seed, hz=hz,
                dcost=np.where(np.isfinite(hv), hz * hv, 0.0),
                X=F2[:, keep], n_ctx=(ctx.shape[1] if use_ctx else 0))


def z_in(v, ptr, ids):
    o = v.copy()
    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        seg = o[s:e]
        sd = seg.std()
        o[s:e] = (seg - seg.mean()) / (sd if sd > 1e-9 else 1.0)
    return o


def run(tag, use_ctx, npz, pd_path):
    D = load(npz, pd_path, use_ctx)
    q, ptr, seed, X = D['q'], D['ptr'], D['seed'], D['X']
    hz = D['hz']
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

    keys = ['lin_pw', 'mlp_rank_avg', 'mlp_lw2']
    pv = {k: np.full(len(q), np.nan) for k in keys}
    t0 = time.time()
    for k, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        rtr, rte = rows_of(tr), rows_of(te)
        TP.ptr_global = ptr
        mp = TP.fit_pairwise(X, q, ptr, tr, iters=400, lr=0.05)
        pv['lin_pw'][rte] = TP.pred(mp, X[rte])
        ps = []
        for s in range(3):
            p, _ = mlp_fit_predict(X[rtr], rk[rtr], X[rte], ptr, tr, te,
                                   seed=s * 17 + k, loss='mse')
            ps.append(p)
        pv['mlp_rank_avg'][rte] = sum(ps) / 3.0
        p, _ = mlp_fit_predict(X[rtr], q[rtr], X[rte], ptr, tr, te,
                               seed=5 + k, loss='listwise', tau=2.0)
        pv['mlp_lw2'][rte] = p
        print('  [%s] 折%d (%.0fs)' % (tag, k, time.time() - t0), flush=True)

    z = {k: z_in(pv[k], ptr, ids) for k in keys}
    pv['ens_eq'] = (z['mlp_rank_avg'] + z['mlp_lw2'] + z['lin_pw']) / 3.0

    # ---- 嵌套 stacking：每折用其余折的 oof 拟合权重 ----
    F = np.stack([z[k] for k in keys], axis=1)      # (rows, 3)
    stack = np.full(len(q), np.nan)
    W = []
    for k, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        rtr, rte = rows_of(tr), rows_of(te)
        w = ridge_fit(F[rtr], rk[rtr], l2=1.0)
        stack[rte] = ridge_pred(w, F[rte])
        W.append(w['w'])
    pv['ens_st'] = stack
    Wm = np.mean([np.asarray(w) for w in W], axis=0)

    def ev(v):
        dq = np.zeros(len(ids)); rl = np.full(len(ids), np.nan)
        dh = np.zeros(len(ids)); bh = np.zeros(len(ids))
        for m, i in enumerate(ids):
            s, e = ptr[i], ptr[i + 1]
            b = s + int(np.argmax(q[s:e]))
            j = s + int(np.argmax(v[s:e]))
            dq[m] = q[b] - q[j]; dh[m] = hz[j]
            bh[m] = np.nanmean(hz[s:e])
            rl[m] = spearman(v[s:e], q[s:e])
        return dq, rl, dh, bh

    print('\n[%s] 决策 %d / 维数 %d（ctx %d）'
          % (tag, len(ids), X.shape[1], D['n_ctx']))
    print('  %-14s %8s %8s %8s %8s' % ('头', 'Q损失', 'ρ', '点炮率', '相对点炮'))
    res = {}
    for k in keys + ['ens_eq', 'ens_st']:
        dq, rl, dh, bh = ev(pv[k])
        res[k] = dq
        print('  %-14s %8.4f %+8.4f %8.5f %8.3f'
              % (k, dq.mean(), np.nanmean(rl), dh.mean(),
                 dh.mean() / np.nanmean(bh)))
    print('  stacking 权重 %s' % dict(zip(keys, np.round(Wm, 3))))
    os.makedirs(os.path.join(HERE, 'buffer', 'v7exp'), exist_ok=True)
    np.savez(os.path.join(HERE, 'buffer', 'v7exp', tag + '.npz'),
             ids=np.asarray(ids), seed=np.asarray([int(seed[i]) for i in ids]),
             turn=np.asarray([int(np.load(os.path.join(HERE, npz),
                                          allow_pickle=True)['turn'][i])
                              for i in ids]),
             **{k: pv[k] for k in keys + ['ens_eq', 'ens_st']},
             q=q, ptr=ptr, hz=hz)
    return res, pv, ids, seed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--npz', default='buffer/real_v6.npz')
    ap.add_argument('--pd', default='buffer/j1_oof_v6.npz')
    args = ap.parse_args()
    r_no, _, _, _ = run('v6noctx', False, args.npz, args.pd)
    r_ctx, _, _, _ = run('v6ctx', True, args.npz, args.pd)
    print('\n' + '=' * 70)
    print('ctx 的净效果（同一批决策，逐决策配对）：')
    for k in ('lin_pw', 'mlp_rank_avg', 'mlp_lw2', 'ens_eq', 'ens_st'):
        d = r_no[k] - r_ctx[k]
        t, p = paired_t(d)
        print('  %-14s ΔQ %+0.4f (t=%+0.2f p=%.4f)  %s'
              % (k, d.mean(), t, p, 'ctx 更好' if d.mean() > 0 else '无改进'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
