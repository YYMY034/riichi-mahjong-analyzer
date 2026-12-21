#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 v6 数据上全量重训并导出线上权重（值头 3 seed + listwise 头）。

为什么要单独一个脚本：`train_mlp_v4.main()` 里那套 5 折 × 多配置的诊断
（6~8 分钟）在换数据重导时全是浪费 —— 配置早就定死了（`ens_b`）。
这里只做「全量训练 + 落盘 + 逐位校验」三件事。

★ 落盘到 `--out-dir`（默认 ckpt_v6），**不碰 ckpt/**。
  线上 `neural_brain.py` 读的是 `ckpt/`，确认新权重更好之后再手工替换，
  这样中途任何一步出错都不会把正在跑的引擎带坏。

★ 必须校验 `np_forward(W, X)` 与 torch 前向逐位一致：
  引擎是纯 numpy 前向，训练是 torch，两者只要有一点不一致
  （比如权重转置、float32/64、ReLU 位置），线上表现就会和离线指标脱节。
"""
import argparse
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd                   # noqa: E402
from train_mlp_v4 import mlp_fit_predict, np_forward     # noqa: E402
from train_nn_v3 import make_rank_target                 # noqa: E402


def load(npz, pd_path):
    d = np.load(os.path.join(HERE, npz), allow_pickle=True)
    z = np.load(os.path.join(HERE, pd_path), allow_pickle=True)
    q = d['q'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    F = build_design_pd(d['feats'].astype(np.float64),
                        d['aux'].astype(np.float64), ptr)
    pd = np.nan_to_num(z['pd'].astype(np.float64), nan=0.0)
    cols = z['cols'].astype(np.int64)
    if len(pd) != len(q):
        raise SystemExit('pd 行数 %d ≠ 数据行数 %d（pd 必须同源重算）'
                         % (len(pd), len(q)))
    rel = np.zeros(len(q))
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        p = pd[s:e]
        mn, mx = p.min(), p.max()
        rel[s:e] = (p - mn) / (mx - mn) if mx - mn > 1e-6 else 0.0
    F2 = np.concatenate([F, pd.reshape(-1, 1), rel.reshape(-1, 1)], axis=1)
    return dict(q=q, ptr=ptr, seed=seed, X=F2[:, cols], cols=cols, rel=rel)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--npz', default='buffer/real_v6.npz')
    ap.add_argument('--pd', default='buffer/j1_oof_v6.npz')
    ap.add_argument('--out-dir', default='ckpt_v6')
    ap.add_argument('--tag', default='v6')
    args = ap.parse_args()

    D = load(args.npz, args.pd)
    q, ptr, seed, X = D['q'], D['ptr'], D['seed'], D['X']
    n_dec = len(ptr) - 1
    ids = [i for i in range(n_dec) if ptr[i + 1] - ptr[i] >= 2
           and np.isfinite(X[ptr[i]:ptr[i + 1]]).all()]
    rk = make_rank_target(q, ptr, ids)
    all_i = np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in ids])
    print('[%s] 局 %d / 决策 %d / 候选 %d / 维数 %d'
          % (args.tag, len({int(seed[i]) for i in ids}), len(ids),
             len(q), X.shape[1]))

    out = os.path.join(HERE, args.out_dir)
    os.makedirs(out, exist_ok=True)
    t0 = time.time()

    for s in range(3):
        _, W = mlp_fit_predict(X[all_i], rk[all_i], X[all_i][:5], ptr, ids, ids,
                               seed=s * 17 + 99, loss='mse')
        np.savez(os.path.join(out, 'rank_mlp_s%d.npz' % s), **W,
                 cols=D['cols'])
        print('  rank_mlp_s%d  %.0fs' % (s, time.time() - t0), flush=True)

    _, W = mlp_fit_predict(X[all_i], q[all_i], X[all_i][:5], ptr, ids, ids,
                           seed=199, loss='listwise', tau=2.0)
    np.savez(os.path.join(out, 'lw_mlp.npz'), **W, cols=D['cols'])
    print('  lw_mlp        %.0fs' % (time.time() - t0), flush=True)

    # 线性 pairwise（Bradley–Terry）—— 集成里的第三组，格式与 rank_mlp 不同：
    # 存 w/b/mu/sd 而不是 W1..W3，引擎走 `((F-mu)/sd)@w+b` 那一支。
    import train_pairwise as TP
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
    print('  pw_value      %.0fs' % (time.time() - t0), flush=True)

    # ---- 逐位校验：numpy 前向 vs torch 前向 ----
    print('\n校验 numpy 前向与 torch 逐位一致：')
    ok = True
    for nm in ['rank_mlp_s0', 'rank_mlp_s1', 'rank_mlp_s2', 'lw_mlp']:
        W = dict(np.load(os.path.join(out, nm + '.npz'), allow_pickle=True))
        sub = all_i[:2000]
        p_np = np_forward(W, X[sub])
        # 用同一份权重在 torch 里跑一遍（从 W 反建网络）
        import torch
        net = torch.nn.Sequential(
            torch.nn.Linear(W['W1'].shape[0], W['W1'].shape[1]),
            torch.nn.ReLU(),
            torch.nn.Linear(W['W2'].shape[0], W['W2'].shape[1]),
            torch.nn.ReLU(),
            torch.nn.Linear(W['W3'].shape[0], 1))
        with torch.no_grad():
            for i, m in enumerate(net):
                if isinstance(m, torch.nn.Linear):
                    k = i // 2
                    m.weight.copy_(torch.tensor(W['W%d' % (k + 1)].T.copy()))
                    m.bias.copy_(torch.tensor(W['b%d' % (k + 1)].copy()))
            p_t = net(torch.tensor(X[sub], dtype=torch.float32)
                      ).numpy().ravel()
        d = np.abs(p_np - p_t).max()
        rel_d = d / max(np.abs(p_t).max(), 1e-9)
        flag = 'OK' if rel_d < 2e-5 else '★不一致★'
        ok &= rel_d < 2e-5
        print('  %-12s max|Δ| %.3e  相对 %.2e  %s' % (nm, d, rel_d, flag))

    meta = dict(role='value_ens', src_npz=args.npz, src_pd=args.pd,
                n_dec=len(ids), n_games=len({int(seed[i]) for i in ids}),
                n_rows=len(q), n_cols=int(X.shape[1]), tag=args.tag)
    with open(os.path.join(out, 'meta.json'), 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print('\n→ %s（%s）' % (out, 'numpy 前向一致' if ok else '★前向不一致★'))
    return 0 if ok else 2


if __name__ == '__main__':
    sys.exit(main())
