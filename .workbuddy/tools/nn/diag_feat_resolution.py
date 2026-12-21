# -*- coding: utf-8 -*-
"""特征分辨率检验：有多少候选对是**特征完全相同、但 Mortal 认为价值不同**的？

★★ 这个检验为什么无可辩驳 ★★
它不依赖任何模型、任何损失函数、任何折划分。它只问一件事：
在同一个决策里，两个候选的 86 维特征**逐位相同**（浮点精确相等），
Mortal 却给了不同的 q —— 那么任何以这 86 维为输入的模型，
**在原理上**都不可能把这两个候选分开。这部分损失是特征表示的硬上限。

★★ 两层 ★★
1. **86 维全同**：现有部署头的硬上限。
2. **86 维全同 + 候选牌相同**：连牌种都没差别，纯上限（应当很少）。
   若第 2 层很少而第 1 层很多，说明「缺的正是牌种/手牌结构」这类
   现有启发式分数没编码的信息。

★★ 附带：残差能解释度 ★★
把「特征全同组」内部的 q 方差算出来，就是**特征无法触及的那部分**。

用法：
  python diag_feat_resolution.py
"""
import os
import sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd  # noqa: E402


def main():
    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    z = np.load(os.path.join(HERE, 'buffer', 'j1_oof.npz'), allow_pickle=True)
    q = d['q'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    pai = d['pai']
    Fm = d['feats'].astype(np.float64)
    Am = d['aux'].astype(np.float64)
    F = build_design_pd(Fm, Am, ptr)
    pd = np.nan_to_num(z['pd'].astype(np.float64), nan=0.0)
    cols = z['cols'].astype(np.int64)
    F2 = np.concatenate([F, pd.reshape(-1, 1), pd.reshape(-1, 1)], axis=1)
    F2[:, 86] = pd
    # pd_rel
    rel = np.zeros(len(q))
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        p = pd[s:e]
        mn, mx = p.min(), p.max()
        rel[s:e] = (p - mn) / (mx - mn) if mx - mn > 1e-6 else 0.0
    F2[:, 87] = rel
    X = F2[:, cols]

    n_dec = len(ptr) - 1
    ids = [i for i in range(n_dec) if ptr[i + 1] - ptr[i] >= 2]

    print('=' * 84)
    print('特征分辨率检验（%d 个决策）' % len(ids))
    print('=' * 84)

    tot_pairs = 0          # q 有明显差异的候选对
    same86 = 0             # 其中 86 维特征逐位相同
    same86_gap = []        # 这些对的 q 差
    same_all = 0           # 86 维相同且牌种相同
    same_all_gap = []
    groups = []            # 每个「特征全同组」的 (组大小, q 列表)

    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        n = e - s
        if n < 2:
            continue
        Xi = X[s:e]
        qi = q[s:e]
        pi = pai[s:e]
        # 用 hash 把逐位相同的行归组
        key = defaultdict(list)
        for a in range(n):
            # 四舍五入到 1e-9 再转 bytes，避免 -0.0/+0.0 问题
            kb = np.round(Xi[a], 9).tobytes()
            key[kb].append(a)
        for kb, idxs in key.items():
            if len(idxs) < 2:
                continue
            groups.append((len(idxs), [float(qi[t]) for t in idxs]))
            # 组内两两
            for u in range(len(idxs)):
                for v in range(u + 1, len(idxs)):
                    a, b = idxs[u], idxs[v]
                    dq = abs(qi[a] - qi[b])
                    if dq <= 1e-9:
                        continue
                    same86 += 1
                    same86_gap.append(dq)
                    if pi[a] == pi[b]:
                        same_all += 1
                        same_all_gap.append(dq)
        # 分母：本决策内所有 q 有差异的对
        for a in range(n):
            for b in range(a + 1, n):
                if abs(qi[a] - qi[b]) > 1e-9:
                    tot_pairs += 1

    print('\n1) 候选对层面')
    print('   q 有差异的候选对总数：%d' % tot_pairs)
    print('   其中 86 维特征**逐位相同**：%d  (%.2f%%)'
          % (same86, 100 * same86 / max(tot_pairs, 1)))
    if same86_gap:
        g = np.array(same86_gap)
        print('   → 这些对 q 差的分布：中位 %.3f  均值 %.3f  p90 %.3f  max %.3f'
              % (np.median(g), g.mean(), np.percentile(g, 90), g.max()))
        print('   → 其中 q 差 > 1 点：%d 对 (%.1f%%)'
              % ((g > 1).sum(), 100 * (g > 1).mean()))
    print('   其中 86 维相同**且牌种也相同**：%d  (%.2f%%)'
          % (same_all, 100 * same_all / max(tot_pairs, 1)))
    if same_all_gap:
        g2 = np.array(same_all_gap)
        print('   → 这些对 q 差：中位 %.3f  均值 %.3f  max %.3f'
              % (np.median(g2), g2.mean(), g2.max()))
    print('   解读：若「86 维相同」占比高、而「牌种也相同」占比低，')
    print('         说明缺的正是**牌种/手牌结构**这类没被启发式分数编码的信息。')

    print('\n2) 特征全同组层面')
    if groups:
        sz = np.array([g[0] for g in groups])
        print('   存在 %d 个「特征全同组」，覆盖 %d 个候选（占全部 %.1f%%）'
              % (len(groups), sz.sum(),
                 100 * sz.sum() / sum(ptr[i + 1] - ptr[i] for i in ids)))
        print('   组大小：中位 %d  max %d' % (int(np.median(sz)), sz.max()))
        # 组内 q 方差
        var_in, var_all = [], []
        for n_g, qs in groups:
            if n_g >= 2:
                var_in.append(np.var(qs, ddof=1) * n_g)
                var_all.append(n_g)
        print('   这些组的组内 q 方差贡献：SS = %.1f' % sum(var_in))
        # 参照：全部组内 SS
        ss_tot = 0.0
        for i in ids:
            s, e = ptr[i], ptr[i + 1]
            ss_tot += ((q[s:e] - q[s:e].mean()) ** 2).sum()
        print('   全部组内 SS = %.1f' % ss_tot)
        print('   → 特征无法区分的部分占总组内方差的 %.1f%%'
              % (100 * sum(var_in) / ss_tot))
        print('   ★ 这个百分比就是**当前特征表示的硬上限损失**。')

    print('\n3) 结论')
    print('   · 「86 维相同」占比 = 特征分辨率缺口')
    print('   · 「86 维+牌种相同」占比 = 纯噪声（连牌都一样，q 却不同）')
    print('   · 缺口 ≫ 噪声 → 必须换表示（喂原始局面），换损失/加容量都没用')
    return 0


if __name__ == '__main__':
    sys.exit(main())
