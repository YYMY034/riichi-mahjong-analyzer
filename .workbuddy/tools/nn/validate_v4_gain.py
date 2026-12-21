# -*- coding: utf-8 -*-
"""双半区验证：v4 的收益是不是真的？

★★ 为什么必须再做一次 ★★
上一轮「值头 + λ 危险闸门 Q损失 0.486→0.429（赢12%）」在双半区验证下反号：
A 半区赢 0.13、B 半区输 0.018 —— 那个"胜利"是噪声。
所以任何「比引擎好」的结论，都必须在测试集的两个半区上分别成立才算数。

★★ 验什么 ★★
牌效头：设计 G（raw18 + rel18，36 维）
    Δq = q[引擎所选] − q[模型所选]   >0 表示模型更好
    报告 mean / median / 胜率 / 两个半区各自的表现
危险头：设计 D（86 维 + 组内标准化 raw，80 维）
    报告 AUC 在两个半区的表现

用法：
  python validate_v4_gain.py
"""
import io
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from compare_v3_v4 import DS  # noqa: E402
from design_variants_v4 import dec_standardize  # noqa: E402
from train_danger import auc, auc_se, build_design, ridge_fit, ridge_pred, spearman  # noqa: E402

EPS = 1e-4
OUT = os.path.join(ROOT, 'logs', 'validate_v4_gain.json')
L2 = 3.0


def main():
    A = DS(os.path.join(HERE, 'buffer', 'real_v3.npz'), 'v3')
    B = DS(os.path.join(HERE, 'buffer', 'real_v4.npz'), 'v4')
    common = sorted(set(A.key) & set(B.key))
    seeds = sorted(set(k[0] for k in common))
    rng = np.random.default_rng(20261028)
    arr = np.array(seeds)
    rng.shuffle(arr)
    n_test = max(8, int(round(len(arr) * 0.2)))
    test_seeds = set(arr[:n_test].tolist())
    tr_k = [k for k in common if k[0] not in test_seeds]
    te_k = [k for k in common if k[0] in test_seeds]

    # 测试集再按局劈两半
    te_seeds = np.array(sorted(test_seeds))
    np.random.default_rng(7).shuffle(te_seeds)
    h1 = set(te_seeds[:len(te_seeds) // 2].tolist())
    h2 = set(te_seeds[len(te_seeds) // 2:].tolist())

    n_t, n_a = len(B.terms), len(B.aux_keys)
    X86 = build_design(B.feats, B.aux)
    D_std = dec_standardize(np.concatenate([B.feats, B.aux], axis=1), B.ptr)

    def sl(keys):
        return [(int(B.ptr[B.key[k]]), int(B.ptr[B.key[k] + 1])) for k in keys]

    tr_sl = sl(tr_k)
    tr_i = np.concatenate([np.arange(s, e) for s, e in tr_sl])

    # ---- 选列：只用训练决策的「决策内 |Spearman(列,q)|」 ----
    def within_abs(col):
        v = []
        for s, e in tr_sl:
            if e - s < 3:
                continue
            r = spearman(col[s:e], B.q[s:e])
            if r == r:
                v.append(abs(r))
        return float(np.mean(v)) if v else 0.0

    corr = np.array([within_abs(B.feats[:, j]) for j in range(n_t)]
                    + [within_abs(B.aux[:, j]) for j in range(n_a)])
    top = list(np.argsort(-corr)[:18])
    rel_base = n_t + n_a
    cols_G = sorted(set(top) | {rel_base + j for j in top if j < n_t})
    XG = X86[:, cols_G]
    XD = np.concatenate([D_std, X86[:, rel_base:rel_base + n_t]], axis=1)
    print('设计 G：%d 维   设计 D：%d 维' % (XG.shape[1], XD.shape[1]))

    # ================= 牌效头 =================
    mv = ridge_fit(XG[tr_i], B.q[tr_i], l2=L2)
    rows = []
    for k in te_k:
        di = B.key[k]
        s, e = int(B.ptr[di]), int(B.ptr[di + 1])
        if e - s < 2:
            continue
        b, ac = int(B.best[di]), int(B.actual[di])
        if not (s <= ac < e and s <= b < e):
            continue
        p = ridge_pred(mv, XG[s:e])
        pk = s + int(np.argmax(p))
        rows.append({'seed': k[0], 'turn': k[1],
                     # ★符号约定：Δq = q[模型] − q[引擎]，>0 = 模型更好★
                     # 上一版写成 q[引擎] − q[模型]，把"更好/更差"的标签全标反了。
                     'dq': float(B.q[pk] - B.q[ac]),
                     'gap_engine': float(B.q[b] - B.q[ac]),
                     'gap_model': float(B.q[b] - B.q[pk]),
                     'same': bool(pk == ac)})

    dq = np.array([r['dq'] for r in rows])
    print('\n' + '=' * 70)
    print('牌效：模型所选 vs 引擎所选（Δq>0 = 模型更好）')
    print('=' * 70)
    print('  测试决策 %d 个' % len(dq))
    print('  Δq 均值   %+0.4f    中位 %+0.4f' % (dq.mean(), np.median(dq)))
    print('  模型更好 %.1f%% / 打平 %.1f%% / 更差 %.1f%%'
          % (100 * (dq > 1e-9).mean(), 100 * (np.abs(dq) <= 1e-9).mean(),
             100 * (dq < -1e-9).mean()))
    print('  同选率   %.1f%%' % (100 * np.mean([r['same'] for r in rows])))
    ge = np.mean([r['gap_engine'] for r in rows])
    gm = np.mean([r['gap_model'] for r in rows])
    print('  Q损失    引擎 %.4f  →  模型 %.4f   （%+.1f%%）'
          % (ge, gm, 100 * (gm - ge) / ge))

    print('\n  双半区复核：')
    halves = {}
    for nm, hs in (('半区1', h1), ('半区2', h2)):
        m = [r for r in rows if r['seed'] in hs]
        if len(m) < 10:
            continue
        d = np.array([r['dq'] for r in m])
        g_e = np.mean([r['gap_engine'] for r in m])
        g_m = np.mean([r['gap_model'] for r in m])
        ok = g_m < g_e
        print('    %-6s n=%3d  Δq=%+0.4f  Q损失 %.4f→%.4f  %s'
              % (nm, len(m), d.mean(), g_e, g_m,
                 '✅ 模型更好' if ok else '❌ 模型更差'))
        halves[nm] = {'n': len(m), 'dq': float(d.mean()),
                      'q_engine': float(g_e), 'q_model': float(g_m),
                      'better': bool(ok)}

    # ================= 危险头 =================
    hzc = np.clip(B.hz, EPS, 1 - EPS)
    yh = np.log(hzc / (1 - hzc))
    ok = np.isfinite(B.hz)
    tr_d = tr_i[ok[tr_i]]
    md = ridge_fit(XD[tr_d], yh[tr_d], l2=L2)

    print('\n' + '=' * 70)
    print('不放铳：危险头 AUC（危险 = Mortal 估放铳概率 > 0.02）')
    print('=' * 70)
    res_auc = {}
    for nm, hs in (('全部', test_seeds), ('半区1', h1), ('半区2', h2)):
        ks = [k for k in te_k if k[0] in hs]
        sls = sl(ks)
        ii = np.concatenate([np.arange(s, e) for s, e in sls])
        p = ridge_pred(md, XD[ii])
        lab = B.hz[ii] > 0.02
        a, npos, nneg = auc(p, lab)
        se = auc_se(a, npos, nneg)
        print('  %-6s n=%5d  pos=%4d  AUC=%.4f  se=%.4f  z=%+.2f'
              % (nm, len(ii), npos, a, se, (a - 0.5) / se if se else float('nan')))
        res_auc[nm] = {'n': int(len(ii)), 'pos': int(npos),
                       'auc': float(a), 'se': float(se)}

    # 对照：现有 aux.danger_score
    print('\n  对照：现有 aux.danger_score 的 AUC')
    for nm, hs in (('全部', test_seeds), ('半区1', h1), ('半区2', h2)):
        ks = [k for k in te_k if k[0] in hs]
        sls = sl(ks)
        ii = np.concatenate([np.arange(s, e) for s, e in sls])
        j = B.aux_keys.index('danger_score')
        a, npos, nneg = auc(B.aux[ii, j], B.hz[ii] > 0.02)
        print('  %-6s AUC=%.4f' % (nm, a))

    json.dump({'value': {'n': len(dq), 'mean_dq': float(dq.mean()),
                         'median_dq': float(np.median(dq)),
                         'win_rate': float((dq > 1e-9).mean()),
                         'lose_rate': float((dq < -1e-9).mean()),
                         'q_engine': float(ge), 'q_model': float(gm),
                         'halves': halves},
               'danger': res_auc,
               'cols_G': [int(c) for c in cols_G]},
              io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
