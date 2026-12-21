# -*- coding: utf-8 -*-
"""换损失函数：ridge 回归 q 的绝对值 vs 决策内成对排序（pairwise logistic）。

★★ 为什么值得试 ★★
现在值头是 ridge 回归，最小化 `Σ (q_i − s_i)²`。但决策只关心一件事：
**同一决策内谁排第一**。这两件事不等价，而且 q 的分布极重尾
（实测 −90 ~ +30，一局里一次满贯级判断能顶几十个普通决策），
平方损失会被尾部样本主导 —— 模型花力气去拟合「差多少点」，
而不是「谁该赢」。

pairwise logistic 直接优化 `P(q_i > q_j) = σ(s_i − s_j)`：
  · 尺度无关（只看差），q 的整体平移/缩放不影响；
  · 尾部样本只贡献「一个正确的比较」，不会因 q 差 90 点就压过 90 个样本；
  · 与评测指标（argmax / ρ）直接对齐。

★★ 这个实验为什么是干净的 ★★
特征、折划分、危险列全部与 `train_joint_oof` 逐位相同，**只换损失函数**。
所以任何差异都只能归因于损失，不能归因于数据或特征。

★一个诚实的限制★
危险列用的是 `j1_oof.npz` 里现成的 oof 预测（由外层折的模型产出）。
对「留出折」来说它是干净的；对「训练折」来说它是别的折的模型算的，
不是本折模型的预测 —— 这与 train_joint 的做法一致，不额外引入乐观偏差。

用法：
  python train_pairwise.py
  python train_pairwise.py --iters 400 --lr 0.05
"""
import argparse
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd  # noqa: E402
from train_joint import pd_rel          # noqa: E402
from train_danger import ridge_fit, ridge_pred  # noqa: E402
from grid_oof import paired_t, spearman  # noqa: E402

L2 = 3.0


def build_X(F, pd, cols):
    """与 train_joint 同构：[F(86) | pd_raw(86) | pd_rel(87)] 再取 cols。"""
    pf = np.nan_to_num(pd, nan=0.0)
    F2 = np.concatenate([F, pf.reshape(-1, 1),
                         pd_rel(pf, ptr_global).reshape(-1, 1)], axis=1)
    return F2[:, cols]


def fit_pairwise(X, q, ptr, ids, l2=L2, iters=300, lr=0.05, seed=3):
    """决策内成对 logistic（Bradley–Terry），Adam 优化。

    对每个决策内的每一对 (i, j) 满足 q_i > q_j，最小化
        −log σ(s_i − s_j) = softplus(−(s_i − s_j))
    q 相等（并列）的对直接跳过 —— 强行要求分先后只会注入噪声。
    """
    # 预生成配对（只做一次，训练循环里复用）
    ii, jj = [], []
    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2:
            continue
        qq = q[s:e]
        for a in range(e - s):
            for b in range(a + 1, e - s):
                if qq[a] > qq[b] + 1e-9:
                    ii.append(s + a); jj.append(s + b)
                elif qq[b] > qq[a] + 1e-9:
                    ii.append(s + b); jj.append(s + a)
    ii = np.asarray(ii, dtype=np.int64)
    jj = np.asarray(jj, dtype=np.int64)
    n, d = X.shape
    mu = X.mean(axis=0)
    sd = X.std(axis=0) + 1e-9
    Z = (X - mu) / sd
    w = np.zeros(d)
    b = 0.0
    mw = np.zeros(d); vw = np.zeros(d); mb = 0.0; vb = 0.0
    b1, b2, eps = 0.9, 0.999, 1e-8
    rng = np.random.default_rng(seed)
    for t in range(1, iters + 1):
        # 每轮抽 1/4 的配对，够快且噪声有正则效果
        sel = rng.choice(len(ii), size=max(len(ii) // 4, 1024), replace=False)
        a, c = ii[sel], jj[sel]
        z = Z[a] - Z[c]
        m = z @ w
        # d/ds of softplus(-m) = -σ(-m)
        g = -1.0 / (1.0 + np.exp(m))
        gw = z.T @ g / len(sel) + l2 * w / len(X)
        gb = g.mean()
        mw = b1 * mw + (1 - b1) * gw
        vw = b2 * vw + (1 - b2) * gw * gw
        mb = b1 * mb + (1 - b1) * gb
        vb = b2 * vb + (1 - b2) * gb * gb
        w -= lr * (mw / (1 - b1 ** t)) / (np.sqrt(vw / (1 - b2 ** t)) + eps)
        b -= lr * (mb / (1 - b1 ** t)) / (np.sqrt(vb / (1 - b2 ** t)) + eps)
    return {'w': w, 'b': b, 'mu': mu, 'sd': sd}


def pred(m, X):
    return ((X - m['mu']) / m['sd']) @ m['w'] + m['b']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--folds', type=int, default=5)
    ap.add_argument('--iters', type=int, default=300)
    ap.add_argument('--lr', type=float, default=0.05)
    ap.add_argument('--save', default='', help='给了就产出 ckpt/<prefix>_value.npz')
    args = ap.parse_args()

    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    global ptr_global
    Fm = d['feats'].astype(np.float64)
    Am = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    ptr_global = ptr
    dcost = np.where(np.isfinite(hv), hz * hv, 0.0)
    n_dec = len(ptr) - 1

    F = build_design_pd(Fm, Am, ptr)
    z = np.load(os.path.join(HERE, 'buffer', 'j1_oof.npz'), allow_pickle=True)
    pd = z['pd'].astype(np.float64)
    cols = z['cols'].astype(np.int64)
    X = build_X(F, pd, cols)
    print('特征 %d 维（cols 来自 j1）' % X.shape[1])

    ids = [i for i in range(n_dec) if ptr[i + 1] - ptr[i] >= 2
           and np.isfinite(X[ptr[i]:ptr[i + 1]]).all()]
    games = np.array(sorted({int(seed[i]) for i in ids}))
    rng = np.random.default_rng(20261028)
    rng.shuffle(games)
    folds = [set(games[k::args.folds].tolist()) for k in range(args.folds)]
    print('决策 %d / 局 %d / %d 折' % (len(ids), len(games), args.folds))

    def rows_of(dd):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in dd])

    res = {'ridge': np.full(len(q), np.nan), 'pair': np.full(len(q), np.nan)}
    for k, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        tr_i, te_i = rows_of(tr), rows_of(te)
        mr = ridge_fit(X[tr_i], q[tr_i], l2=L2)
        res['ridge'][te_i] = ridge_pred(mr, X[te_i])
        mp = fit_pairwise(X, q, ptr, tr, iters=args.iters, lr=args.lr)
        res['pair'][te_i] = pred(mp, X[te_i])
        print('  折%d 完成（训 %d / 测 %d）' % (k, len(tr), len(te)), flush=True)

    def evaluate(pv, K, lam=0.0, pdv=None):
        ql, hl, dl, rl = [], [], [], []
        for i in ids:
            s, e = ptr[i], ptr[i + 1]
            b = s + int(np.argmax(q[s:e]))
            k = min(K, e - s)
            if lam > 0 and pdv is not None:
                p = pdv[s:s + k]
                mn, mx = p.min(), p.max()
                rel = (p - mn) / (mx - mn) if mx - mn > 1e-6 else np.zeros_like(p)
                sc = pv[s:s + k] - lam * rel
            else:
                sc = pv[s:s + k]
            j = s + int(np.argmax(sc))
            ql.append(q[b] - q[j])
            hl.append(hz[j])
            dl.append(dcost[b] - dcost[j])
            rl.append(spearman(pv[s:e], q[s:e]))
        return np.array(ql), np.array(dl), np.array(hl), np.array(rl)

    print('\n' + '=' * 84)
    print('同特征、同折，只换损失函数（top全部 候选）')
    print('=' * 84)
    print('  %-10s %10s %10s %10s %10s' %
          ('损失', 'Q损失', '放铳损失', '放铳率', 'ρ'))
    out = {}
    for nm in ('ridge', 'pair'):
        ql, dl, hl, rl = evaluate(res[nm], 999)
        out[nm] = (ql, dl, hl, rl)
        print('  %-10s %10.4f %10.4f %10.5f %+10.4f'
              % (nm, ql.mean(), dl.mean(), hl.mean(), np.nanmean(rl)))

    # 局级聚类配对检验
    gid = np.array([int(seed[i]) for i in ids])
    ug = sorted(set(gid.tolist()))

    def gm(v):
        return np.array([v[gid == s].mean() for s in ug])

    print('\n  配对比较（pair − ridge，负=更好）：')
    for j, nm in enumerate(('ΔQ', 'Δ放铳', 'Δ放铳率', 'Δρ')):
        a = out['pair'][j] - out['ridge'][j]
        t, p = paired_t(gm(a))
        print('    %-8s %+0.4f  t=%+0.2f  p=%.3f' % (nm, np.nanmean(a), t, p))

    # ---------- 危险闸门要重新标定 ----------
    # ★为什么必须重扫★ pairwise 的分数是 logit 尺度（差 O(1)），
    # ridge 的分数是「点」尺度（差 O(10)）。同一个 λ=1.5 在两者身上
    # 完全不是一回事 —— 直接沿用会把闸门放大或缩小一个量级。
    print('\n' + '=' * 84)
    print('危险闸门 λ 重新标定（pairwise 的分数尺度与 ridge 不同）')
    print('=' * 84)
    print('  %-6s %22s %22s' % ('λ', 'pair: Q损失 / 放铳率', 'ridge: Q损失 / 放铳率'))
    best = {}
    for lam in (0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 5.0, 8.0):
        cells = []
        for nm in ('pair', 'ridge'):
            ql, dl, hl, rl = evaluate(res[nm], 999, lam, pd)
            cells.append((ql.mean(), hl.mean(), np.nanmean(rl)))
            if lam > 0:
                key = nm
                if key not in best or ql.mean() < best[key][1]:
                    best[key] = (lam, ql.mean(), hl.mean(), np.nanmean(rl))
        print('  %-6g %10.4f / %10.5f   %10.4f / %10.5f'
              % (lam, cells[0][0], cells[0][1], cells[1][0], cells[1][1]))
    for nm in ('pair', 'ridge'):
        if nm in best:
            print('  → %s 最优 λ=%g：Q损失 %.4f  放铳率 %.5f  ρ %+.4f'
                  % (nm, best[nm][0], best[nm][1], best[nm][2], best[nm][3]))

    # ---------- 产出线上头 ----------
    if args.save:
        all_i = rows_of(ids)
        mp = fit_pairwise(X, q, ptr, ids, iters=args.iters, lr=args.lr)
        path = os.path.join(HERE, 'ckpt', '%s_value.npz' % args.save)
        import json
        np.savez(path, w=mp['w'], b=np.asarray([mp['b']]),
                 mu=mp['mu'], sd=mp['sd'],
                 cols=np.asarray(cols, dtype=np.int64),
                 meta=np.asarray([json.dumps(dict(
                     role='value', layout='G+danger', use_danger=1,
                     danger_col='pd_rel', n_cols=int(len(cols)),
                     loss='pairwise_logistic', iters=args.iters,
                     lr=args.lr, trained_on='all',
                     oof_rho=float(np.nanmean(out['pair'][3])),
                     oof_q=float(out['pair'][0].mean())))]) )
        print('\n→ %s（pairwise，%d 维，全量 %d 决策）'
              % (path, len(cols), len(ids)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
