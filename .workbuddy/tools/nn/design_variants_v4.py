# -*- coding: utf-8 -*-
"""v4 特征活了，但排序被稀释 —— 换设计矩阵，而不是退回盲视。

★★ 诊断结论（diag_v4_regression.py）★★
· q 标签对齐干净：23164 个共同候选只有 4 个不一致 ⇒ 不是数据坏了
· 最强的那几列 v3/v4 几乎一样（block_quality -0.63、kana -0.60、gs_good +0.56）
· 单列剔除 read_guard 回升 +0.027、wait_hit +0.016、meld_read +0.008
  ⇒ 新增的活跃列互相共线，在岭回归里把排序稀释掉了

★★ 一个关键事实 ★★
决策内排序只取决于「同一决策内候选之间的差」。
一列如果在决策内几乎不变，它对排序毫无贡献，却会跟别的列共线、抢系数。
v3 的盲视反而"幸运"：那些列恒为 0，等于自动做了特征选择。

所以正确的做法不是退回盲视，而是**给排序专门设计矩阵**：
  · 只用组内相对量（rel）
  · 或先做组内标准化
  · 或按「决策内与 q 的相关」筛列

用法：
  python design_variants_v4.py
"""
import io
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from compare_v3_v4 import DS, within_rho, within_r2  # noqa: E402
from train_danger import auc, build_design, ridge_fit, ridge_pred, spearman  # noqa: E402

EPS = 1e-4
OUT = os.path.join(ROOT, 'logs', 'design_variants_v4.json')
L2 = 3.0


def dec_standardize(M, ptr):
    """按决策做 z-score：把"绝对水平"彻底去掉，只留组内差异。"""
    out = np.empty_like(M)
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        if e <= s:
            continue
        blk = M[s:e]
        mu = blk.mean(0)
        sd = blk.std(0)
        sd[sd < 1e-9] = 1.0
        out[s:e] = (blk - mu) / sd
    return out


def main():
    B = DS(os.path.join(HERE, 'buffer', 'real_v4.npz'), 'v4')
    A = DS(os.path.join(HERE, 'buffer', 'real_v3.npz'), 'v3')
    common = sorted(set(A.key) & set(B.key))
    seeds = sorted(set(k[0] for k in common))
    rng = np.random.default_rng(20261028)
    arr = np.array(seeds)
    rng.shuffle(arr)
    n_test = max(8, int(round(len(arr) * 0.2)))
    test_seeds = set(arr[:n_test].tolist())
    tr_k = [k for k in common if k[0] not in test_seeds]
    te_k = [k for k in common if k[0] in test_seeds]

    def sl(ds, keys):
        return [(int(ds.ptr[ds.key[k]]), int(ds.ptr[ds.key[k] + 1])) for k in keys]

    tr_sl, te_sl = sl(B, tr_k), sl(B, te_k)
    tr_i = np.concatenate([np.arange(s, e) for s, e in tr_sl])
    te_i = np.concatenate([np.arange(s, e) for s, e in te_sl])
    off, o = [], 0
    for s, e in te_sl:
        off.append((o, o + (e - s)))
        o += e - s

    n_t, n_a = len(B.terms), len(B.aux_keys)
    X86 = build_design(B.feats, B.aux)
    rel_cols = list(range(n_t + n_a, 2 * n_t + n_a))
    raw_cols = list(range(0, n_t + n_a))

    # 噪声列（单列剔除能回升的那些）
    noisy = ['read_guard', 'wait_hit', 'block_eff', 'big_yaku', 'float_value']
    noisy_pos = set()
    for nm in noisy:
        if nm in B.terms:
            j = B.terms.index(nm)
            noisy_pos |= {j, n_t + n_a + j}
    for nm in ('meld_read',):
        if nm in B.aux_keys:
            j = B.aux_keys.index(nm)
            noisy_pos |= {n_t + j, 2 * n_t + n_a + j}

    # 按「决策内 |Spearman(列, q)|」筛列（只用训练决策，避免泄漏）
    def within_abs_corr(col):
        v = []
        for s, e in tr_sl:
            if e - s < 3:
                continue
            r = spearman(col[s:e], B.q[s:e])
            if r == r:
                v.append(abs(r))
        return float(np.mean(v)) if v else 0.0

    corr_raw = np.array([within_abs_corr(B.feats[:, j]) for j in range(n_t)]
                        + [within_abs_corr(B.aux[:, j]) for j in range(n_a)])
    topk_cols = list(np.argsort(-corr_raw)[:18])
    topk_rel = [n_t + n_a + j for j in topk_cols]
    print('决策内相关最强的 18 列：%s'
          % ', '.join((B.terms + B.aux_keys)[j] for j in topk_cols))

    D_std = dec_standardize(np.concatenate([B.feats, B.aux], axis=1), B.ptr)

    variants = [
        ('A 全 86 维（现状）', X86),
        ('B 只 raw 43 维', X86[:, raw_cols]),
        ('C 只 rel 43 维', X86[:, rel_cols]),
        ('D 86 维 + 组内标准化 raw',
         np.concatenate([D_std, X86[:, rel_cols]], axis=1)),
        ('E 86 维 − 噪声 6 列',
         X86[:, [c for c in range(86) if c not in noisy_pos]]),
        ('F rel + 相关最强 18 列',
         X86[:, sorted(set(rel_cols) & set(topk_rel))]),
        ('G raw18 + rel18（最强 18 列）',
         X86[:, sorted(set(topk_cols) | set(topk_rel))]),
    ]

    hzc = np.clip(B.hz, EPS, 1 - EPS)
    yh = np.log(hzc / (1 - hzc))
    ok = np.isfinite(B.hz)
    tr_d = tr_i[ok[tr_i]]

    res = {}
    print('\n' + '=' * 78)
    print('v4 上的设计矩阵对照（%d 训练决策 / %d 测试决策）'
          % (len(tr_k), len(te_k)))
    print('=' * 78)
    print('  %-26s %6s %9s %9s %10s %9s %9s'
          % ('设计', '维数', '值头ρ', '值头R²', 'Q损失', '危险ρ', '危险AUC'))
    for name, X in variants:
        mv = ridge_fit(X[tr_i], B.q[tr_i], l2=L2)
        pv = ridge_pred(mv, X[te_i])
        rv = within_rho(pv, B.q[te_i], off)
        r2v = within_r2(pv, B.q[te_i], off)

        md = ridge_fit(X[tr_d], yh[tr_d], l2=L2)
        pd = ridge_pred(md, X[te_i])
        rd = within_rho(pd, B.hz[te_i], off)
        lab = B.hz[te_i] > 0.02
        av, _, _ = auc(pd, lab)

        # Q 损失
        le = lm = 0.0
        n = 0
        for s, e in te_sl:
            if e - s < 2:
                continue
            di = B.start2dec[s]
            b, ac = int(B.best[di]), int(B.actual[di])
            if not (s <= ac < e and s <= b < e):
                continue
            oo = dict(off)[(s, e)] if False else None
            # 用 off 的顺序索引
            k = te_sl.index((s, e))
            o0 = off[k][0]
            pk = s + int(np.argmax(pv[o0:o0 + (e - s)]))
            le += B.q[b] - B.q[ac]
            lm += B.q[b] - B.q[pk]
            n += 1
        le /= max(1, n)
        lm /= max(1, n)
        print('  %-26s %6d %9.4f %9.4f %10.4f %9.4f %9.4f'
              % (name, X.shape[1], rv, r2v, lm, rd, av))
        res[name] = {'dim': int(X.shape[1]), 'value_rho': rv, 'value_r2': r2v,
                     'q_loss_engine': le, 'q_loss_model': lm,
                     'danger_rho': rd, 'danger_auc': av}

    json.dump(res, io.open(OUT, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
