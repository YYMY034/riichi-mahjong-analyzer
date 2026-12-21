# -*- coding: utf-8 -*-
"""v4 特征变强了，为什么排序反而变差？—— 三路诊断。

★★ 现象 ★★
同一批 386 测试决策，值头决策内 ρ：v3 盲视 0.6709 → v4 修正 0.6117。
特征严格变多（5 个空壳复活、defense/danger_score 量级翻倍），排序却退步。
l2 从 0.3 扫到 300 几乎没影响 ⇒ 不是正则问题。

★★ 三个必须排除的可能 ★★
A. 标签对齐错了 —— v4 的 q 和 v3 的 q 对同一张牌应该**逐位相同**。
   用 (seed, turn, pai) 三元组对齐，比 q。差一点都说明 review 查表出问题。
B. 新特征在**决策内**是反向的 —— 有些特征跨决策看着有用（Simpson），
   决策内却是噪声甚至反向，ridge 用它们排序就会退化。
   逐个算「决策内 Spearman(特征, q)」，v3 vs v4 对比。
C. 候选集被 topk 截断了 —— 引擎排序变了，top14 里装进来的牌也不同，
   决策内 ρ 的分母就变了。用「两边候选完全一致」的子集再比一次。

用法：
  python diag_v4_regression.py
"""
import io
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from compare_v3_v4 import DS, within_rho  # noqa: E402
from train_danger import build_design, ridge_fit, ridge_pred, spearman  # noqa: E402

OUT = os.path.join(ROOT, 'logs', 'diag_v4_regression.json')
L2 = 3.0


def main():
    A = DS(os.path.join(HERE, 'buffer', 'real_v3.npz'), 'v3')
    B = DS(os.path.join(HERE, 'buffer', 'real_v4.npz'), 'v4')
    pai_a = np.load(os.path.join(HERE, 'buffer', 'real_v3.npz'),
                    allow_pickle=True)['pai']
    pai_b = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'),
                    allow_pickle=True)['pai']

    common = sorted(set(A.key) & set(B.key))
    seeds = sorted(set(k[0] for k in common))
    rng = np.random.default_rng(20261028)
    arr = np.array(seeds)
    rng.shuffle(arr)
    n_test = max(8, int(round(len(arr) * 0.2)))
    test_seeds = set(arr[:n_test].tolist())
    tr_k = [k for k in common if k[0] not in test_seeds]
    te_k = [k for k in common if k[0] in test_seeds]

    res = {}

    # ================= A. 标签对齐完整性 =================
    print('=' * 70)
    print('A. 同一张牌的 q 标签是否逐位一致（对齐 (seed,turn,pai)）')
    print('=' * 70)
    matched = 0
    diff = []
    only_a = only_b = 0
    for k in common:
        ia, ib = A.key[k], B.key[k]
        sa, ea = int(A.ptr[ia]), int(A.ptr[ia + 1])
        sb, eb = int(B.ptr[ib]), int(B.ptr[ib + 1])
        ma = {str(pai_a[j]): A.q[j] for j in range(sa, ea)}
        mb = {str(pai_b[j]): B.q[j] for j in range(sb, eb)}
        for code in set(ma) & set(mb):
            matched += 1
            d = abs(ma[code] - mb[code])
            if d > 1e-4:
                diff.append(d)
        only_a += len(set(ma) - set(mb))
        only_b += len(set(mb) - set(ma))
    print('  对齐上的候选 %d 个；q 不一致 %d 个（最大差 %.6f）'
          % (matched, len(diff), max(diff) if diff else 0.0))
    print('  只在 v3 出现的候选 %d 个 / 只在 v4 出现 %d 个（topk 截断差异）'
          % (only_a, only_b))
    res['integrity'] = {'matched': matched, 'q_mismatch': len(diff),
                        'only_v3': only_a, 'only_v4': only_b}

    # ================= B. 决策内 特征↔q 相关 =================
    print('\n' + '=' * 70)
    print('B. 决策内 Spearman(特征, q)   ← 排序真正用得上的方向')
    print('=' * 70)

    def within_corr(ds, col):
        vals = []
        for k in te_k:
            i = ds.key[k]
            s, e = int(ds.ptr[i]), int(ds.ptr[i + 1])
            if e - s < 3:
                continue
            r = spearman(col[s:e], ds.q[s:e])
            if r == r:
                vals.append(r)
        return float(np.mean(vals)) if vals else float('nan')

    rows = []
    for j, nm in enumerate(A.terms):
        rows.append(('phi.' + nm, within_corr(A, A.feats[:, j]),
                     within_corr(B, B.feats[:, j])))
    for j, nm in enumerate(A.aux_keys):
        rows.append(('aux.' + nm, within_corr(A, A.aux[:, j]),
                     within_corr(B, B.aux[:, j])))
    rows.sort(key=lambda t: -abs(t[2]) if t[2] == t[2] else 0)
    print('  %-20s %10s %10s %8s' % ('特征', 'v3 决策内', 'v4 决策内', '变化'))
    for nm, a, b in rows:
        flag = ''
        if a == a and b == b and abs(b) < abs(a) - 0.02:
            flag = '  ← 变弱'
        if a == a and b == b and (a * b < 0) and min(abs(a), abs(b)) > 0.03:
            flag = '  ← 反向！'
        print('  %-20s %+10.4f %+10.4f %+8.4f%s'
              % (nm, a, b, (b - a) if (a == a and b == b) else float('nan'),
                 flag))
    res['within_corr_q'] = [{'name': n, 'v3': a, 'v4': b} for n, a, b in rows]

    # ================= C. 特征子集消融 =================
    print('\n' + '=' * 70)
    print('C. 值头决策内 ρ：把 v4 的新特征逐个请出去')
    print('=' * 70)

    alive_a = [j for j in range(len(A.terms)) if A.feats[:, j].std() > 1e-9]
    alive_aux_a = [j for j in range(len(A.aux_keys)) if A.aux[:, j].std() > 1e-9]
    # 86 维布局 = [phi37, aux6, rel37, arel6]
    base_cols = (alive_a + [len(A.terms) + j for j in alive_aux_a]
                 + [len(A.terms) + len(A.aux_keys) + j for j in alive_a]
                 + [2 * len(A.terms) + len(A.aux_keys) + j
                    for j in alive_aux_a])
    new_names = [A.terms[j] for j in range(len(A.terms))
                 if A.feats[:, j].std() <= 1e-9]

    def slices(ds, keys):
        return [(int(ds.ptr[ds.key[k]]), int(ds.ptr[ds.key[k] + 1]))
                for k in keys]

    def fit_eval(ds, cols):
        X = build_design(ds.feats, ds.aux)[:, cols]
        tr_sl, te_sl = slices(ds, tr_k), slices(ds, te_k)
        tr_i = np.concatenate([np.arange(s, e) for s, e in tr_sl])
        te_i = np.concatenate([np.arange(s, e) for s, e in te_sl])
        off, o = [], 0
        for s, e in te_sl:
            off.append((o, o + (e - s)))
            o += e - s
        m = ridge_fit(X[tr_i], ds.q[tr_i], l2=L2)
        p = ridge_pred(m, X[te_i])
        return within_rho(p, ds.q[te_i], off), within_rho(p, ds.q[te_i], off)

    all_cols = list(range(86))
    r_all_a, _ = fit_eval(A, all_cols)
    r_all_b, _ = fit_eval(B, all_cols)
    r_base_b, _ = fit_eval(B, base_cols)
    print('  v3 全 86 维                ρ = %.4f' % r_all_a)
    print('  v4 全 86 维                ρ = %.4f' % r_all_b)
    print('  v4 只用「v3 里活着的列」      ρ = %.4f  （%d 列）'
          % (r_base_b, len(base_cols)))
    print('  ⇒ 差异 %.4f 来自新增/变化的列：%s'
          % (r_base_b - r_all_b, ', '.join(new_names) or '无'))

    # 逐列请出：删掉某一列后 ρ 回升多少
    print('\n  单列剔除（v4，删掉该列的原始+组内相对两份）：')
    gains = []
    n_terms = len(A.terms)
    for j in range(n_terms):
        cols = [c for c in all_cols
                if c != j and c != n_terms + len(A.aux_keys) + j]
        r, _ = fit_eval(B, cols)
        gains.append((A.terms[j], r, r - r_all_b))
    for j in range(len(A.aux_keys)):
        c0 = n_terms + j
        c1 = 2 * n_terms + len(A.aux_keys) + j
        cols = [c for c in all_cols if c not in (c0, c1)]
        r, _ = fit_eval(B, cols)
        gains.append(('aux.' + A.aux_keys[j], r, r - r_all_b))
    gains.sort(key=lambda t: -t[2])
    print('    %-20s %10s %10s' % ('删掉的特征', 'ρ', '回升'))
    for nm, r, g in gains[:10]:
        print('    %-20s %10.4f %+10.4f' % (nm, r, g))
    res['ablation'] = {
        'v3_all': r_all_a, 'v4_all': r_all_b, 'v4_v3cols': r_base_b,
        'drop_one': [{'name': n, 'rho': r, 'gain': g} for n, r, g in gains]}

    json.dump(res, io.open(OUT, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
