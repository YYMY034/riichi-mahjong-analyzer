#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v8：8 seed 主力头 + 学出来的集成权重（替代等权），OOF 评估 + 可选导出。

★这一版改了什么（以及为什么只有这两条）★
1. 主力头 3 seed → 8 seed
   扫描证明加大网络/训练更久全部更差（8 个配置里现行 (96,48)/80ep 最优，
   最好的备选也差 0.028），说明模型是**方差受限**。seed 曲线：
   k=1 0.4426 → k=3 0.4012 → k=8 0.3755，k=8 还在降。
2. 等权 → 学权重
   v6 的等权给 `mlp_lw2` 1/3，但它是最弱的成员（Q 0.4577 vs rank_avg 0.3842）。
   在 OOF 上拟合的权重明显偏向 rank_avg。为避免「同批 oof 拟合+评估」的乐观，
   每折只用**其余折**的 oof 拟合权重，再预测本折。

★没有采纳的★
· 场况 ctx（6 维）：`lin_pw` 一分不差，`mlp_rank_avg` −0.0022、
  `mlp_lw2` −0.0489（p=0.018）。原因是 ctx 在决策内是常数，
  而模型只做决策内排序 —— 常数对所有候选加同一个量，梯度里没有区分信息。
  押し引き 需要另一层策略模型，塞进排序头是错的。

用法：
  python train_v8_final.py                 # 只评估
  python train_v8_final.py --export        # 评估 + 全量训练导出到 ckpt_v8/
"""
import argparse
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from grid_oof import spearman, paired_t        # noqa: E402
from train_danger import ridge_fit, ridge_pred  # noqa: E402
from train_heads import build_design_pd         # noqa: E402
from train_mlp_v4 import mlp_fit_predict        # noqa: E402
from train_nn_v3 import make_rank_target        # noqa: E402
import train_pairwise as TP                     # noqa: E402

N_FOLD = 5
FOLD_SEED = 20261028
N_SEED = 8


def load(npz, pd_path):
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
    F2 = np.concatenate([F, pd.reshape(-1, 1), rel.reshape(-1, 1)], axis=1)
    return dict(q=q, ptr=ptr, seed=seed, hz=hz,
                dcost=np.where(np.isfinite(hv), hz * hv, 0.0),
                X=F2[:, cols], cols=cols)


def z_in(v, ptr, ids):
    o = v.copy()
    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        seg = o[s:e]
        sd = seg.std()
        o[s:e] = (seg - seg.mean()) / (sd if sd > 1e-9 else 1.0)
    return o


def evaluate(v, ids, q, ptr, hz):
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--npz', default='buffer/real_v6.npz')
    ap.add_argument('--pd', default='buffer/j1_oof_v6.npz')
    ap.add_argument('--n-seed', type=int, default=N_SEED)
    ap.add_argument('--out-dir', default='ckpt_v8')
    ap.add_argument('--export', action='store_true')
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

    keys = ['lin_pw', 'mlp_rank_avg', 'mlp_lw2']
    pv = {k: np.full(len(q), np.nan) for k in keys}
    t0 = time.time()
    for fi, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        rtr, rte = rows_of(tr), rows_of(te)
        TP.ptr_global = ptr
        mp = TP.fit_pairwise(X, q, ptr, tr, iters=400, lr=0.05)
        pv['lin_pw'][rte] = TP.pred(mp, X[rte])
        acc = None
        for s in range(args.n_seed):
            p, _ = mlp_fit_predict(X[rtr], rk[rtr], X[rte], ptr, tr, te,
                                   seed=s * 31 + fi, loss='mse')
            acc = p if acc is None else acc + p
        pv['mlp_rank_avg'][rte] = acc / args.n_seed
        p, _ = mlp_fit_predict(X[rtr], q[rtr], X[rte], ptr, tr, te,
                               seed=5 + fi, loss='listwise', tau=2.0)
        pv['mlp_lw2'][rte] = p
        print('  折%d（%.0fs）' % (fi, time.time() - t0), flush=True)

    z = {k: z_in(pv[k], ptr, ids) for k in keys}
    pv['ens_eq'] = (z['mlp_rank_avg'] + z['mlp_lw2'] + z['lin_pw']) / 3.0

    # 嵌套 stacking：每折用其余折的 oof 拟合权重
    F = np.stack([z[k] for k in keys], axis=1)
    stack = np.full(len(q), np.nan)
    W = []
    for fi, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        w = ridge_fit(F[rows_of(tr)], rk[rows_of(tr)], l2=1.0)
        stack[rows_of(te)] = ridge_pred(w, F[rows_of(te)])
        W.append(np.asarray(w['w'], dtype=float))
    pv['ens_st'] = stack
    Wm = np.mean(W, axis=0)

    print('\n[%s] 决策 %d / 维数 %d / %d seed'
          % (os.path.basename(args.npz), len(ids), X.shape[1], args.n_seed))
    print('  %-14s %8s %8s %8s %8s' % ('头', 'Q损失', 'ρ', '点炮率', '相对点炮'))
    res = {}
    for k in keys + ['ens_eq', 'ens_st']:
        dq, rl, dh, bh = evaluate(pv[k], ids, q, ptr, hz)
        res[k] = dq
        print('  %-14s %8.4f %+8.4f %8.5f %8.3f'
              % (k, dq.mean(), np.nanmean(rl), dh.mean(),
                 dh.mean() / np.nanmean(bh)))
    print('  stacking 权重 %s（归一化后 %s）'
          % (dict(zip(keys, np.round(Wm, 3))),
             dict(zip(keys, np.round(Wm / np.abs(Wm).sum(), 3)))))
    d = res['ens_eq'] - res['ens_st']
    t, p = paired_t(d)
    print('  stacking vs 等权：ΔQ %+0.4f（t=%+0.2f, p=%.4f）' % (d.mean(), t, p))

    os.makedirs(os.path.join(HERE, 'buffer', 'v8'), exist_ok=True)
    np.savez(os.path.join(HERE, 'buffer', 'v8', 'oof.npz'),
             ids=np.asarray(ids), seed=np.asarray([int(seed[i]) for i in ids]),
             **{k: pv[k] for k in keys + ['ens_eq', 'ens_st']},
             q=q, ptr=ptr, hz=hz, W=Wm)

    if not args.export:
        return 0

    # ---------------- 全量训练导出 ----------------
    print('\n全量训练导出（%d seed）…' % args.n_seed)
    all_i = rows_of(ids)
    out = os.path.join(HERE, args.out_dir)
    os.makedirs(out, exist_ok=True)
    t1 = time.time()
    for s in range(args.n_seed):
        _, Wt = mlp_fit_predict(X[all_i], rk[all_i], X[all_i][:5], ptr, ids, ids,
                                seed=s * 31 + 99, loss='mse')
        np.savez(os.path.join(out, 'rank_mlp_s%d.npz' % s), **Wt, cols=D['cols'])
        print('  rank_mlp_s%d  %.0fs' % (s, time.time() - t1), flush=True)
    _, Wt = mlp_fit_predict(X[all_i], q[all_i], X[all_i][:5], ptr, ids, ids,
                            seed=199, loss='listwise', tau=2.0)
    np.savez(os.path.join(out, 'lw_mlp.npz'), **Wt, cols=D['cols'])
    TP.ptr_global = ptr
    mp = TP.fit_pairwise(X[all_i], q[all_i], ptr, ids, iters=400, lr=0.05)
    np.savez(os.path.join(out, 'pw_value.npz'),
             w=mp['w'], b=np.asarray([mp['b']]), mu=mp['mu'], sd=mp['sd'],
             cols=D['cols'],
             meta=np.asarray([json.dumps(dict(
                 role='value', layout='G+danger', use_danger=1,
                 danger_col='pd_rel', n_cols=int(len(D['cols'])),
                 loss='pairwise_logistic', iters=400, lr=0.05,
                 trained_on='all', src_npz=args.npz))]))

    # 集成权重：按「组成员签名」存，不依赖顺序
    grp_rank = '+'.join('rank_mlp_s%d' % s for s in range(args.n_seed))
    sigs = [grp_rank, 'lw_mlp', 'pw_value']
    ww = Wm / np.abs(Wm).sum()
    np.savez(os.path.join(out, 'ens_meta.npz'),
             keys=np.asarray(sigs), w=ww.astype(np.float64),
             meta=np.asarray([json.dumps(dict(
                 role='ens_weights', n_seed=args.n_seed,
                 fitted_on='nested oof', src_npz=args.npz))]))
    with open(os.path.join(out, 'meta.json'), 'w', encoding='utf-8') as f:
        json.dump(dict(n_seed=args.n_seed, src_npz=args.npz,
                       n_dec=len(ids), n_cols=int(X.shape[1]),
                       weights=dict(zip(keys, ww.tolist())),
                       ens_eq_q=float(res['ens_eq'].mean()),
                       ens_st_q=float(res['ens_st'].mean())),
                  f, ensure_ascii=False, indent=2)
    print('→ %s' % out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
