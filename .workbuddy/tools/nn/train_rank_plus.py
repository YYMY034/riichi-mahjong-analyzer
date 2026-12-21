# -*- coding: utf-8 -*-
"""加信息：把**候选牌本身的身份**喂进去，看能不能突破组内 R² 0.41。

★★ 为什么这条值得试 ★★
现有 87 维全是「切掉这张牌之后」的聚合统计（向听、进张、役种、防守分…），
**没有任何一维直接说明「这张牌是 5p 还是东」**。而牌种身份在几处是真信息：
  · 防守：中张的危险度远高于端牌，且与「对手舍牌里出现过什么」强相关
  · 宝牌：dora_value 只给了「是不是宝牌」的分值，没给「是哪张宝」
  · 役牌：字牌里三元/自风/场风的价值完全不同，现在被压成一个 kana
  · 形状：1-9 的位置决定了两面/嵌张/边张的可用性

★★ 三个层次，成本都是 0（pai 已在 real_v4.npz 里）★★
  L1. pai one-hot(34)
  L2. pai 属性 8 维：数牌/字牌、幺九/中张、三元、自风、场风、宝牌、赤、边张候选
  L3. L1 + L2 + 与关键特征的交互（pai_属性 × shanten / × 危险分）

★★ 判据 ★★
只看 ρ 与 ΔQ 是否显著提升（局级聚类配对）。若提升 <0.005 就判定「牌种身份
已被现有聚合特征吸收」，不再往这条路上投入 —— 该转向真正的原始局面
（完整手牌 + 四家舍牌序列 + 副露）。

用法：
  python train_rank_plus.py
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd  # noqa: E402
from train_danger import ridge_fit, ridge_pred  # noqa: E402
from grid_oof import spearman, paired_t  # noqa: E402
from train_nn_v3 import make_rank_target  # noqa: E402

TILES = ([str(n) + s for s in 'mps' for n in range(1, 10)]
         + ['E', 'S', 'W', 'N', 'P', 'F', 'C'])
TIDX = {t: i for i, t in enumerate(TILES)}


def pai_blocks(pai, n):
    """返回 L1(34) / L2(8) 两个块。"""
    L1 = np.zeros((n, 34))
    L2 = np.zeros((n, 8))
    for r in range(n):
        t = str(pai[r])
        j = TIDX.get(t, -1)
        if j >= 0:
            L1[r, j] = 1.0
        if j < 27:
            suit, num = j // 9, j % 9 + 1
            L2[r, 0] = 1.0                       # 数牌
            L2[r, 1] = 1.0 if num in (1, 9) else 0.0   # 幺九
            L2[r, 2] = 1.0 if num in (2, 8) else 0.0   # 接近幺九
            L2[r, 3] = 1.0 if num in (3, 4, 5, 6, 7) else 0.0  # 中张
            L2[r, 4] = float(abs(num - 5))       # 距中心的距离
            L2[r, 5] = 1.0 if num in (1, 9) else 0.0   # 边张潜力
        else:
            L2[r, 6] = 1.0                       # 字牌
            L2[r, 7] = 1.0 if j >= 31 else 0.0   # 三元牌（P/F/C）
    return L1, L2


def main():
    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    z = np.load(os.path.join(HERE, 'buffer', 'j1_oof.npz'), allow_pickle=True)
    q = d['q'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    pai = d['pai']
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
    X0 = F2[:, cols]
    n = len(q)

    L1, L2 = pai_blocks(pai, n)
    # L3：L2 × 两个关键标量（shanten 归一、危险分）
    sh = d['feats'][:, 0].astype(np.float64)
    sh = np.clip(sh, -1, 3) / 3.0
    dg = d['aux'][:, 4].astype(np.float64) / 10.0
    L3 = np.concatenate([L2, L2 * sh.reshape(-1, 1), L2 * dg.reshape(-1, 1)], axis=1)

    variants = {
        'base(87)':   X0,
        '+pai_onehot': np.concatenate([X0, L1], axis=1),
        '+pai_props':  np.concatenate([X0, L2], axis=1),
        '+pai_L1L2':   np.concatenate([X0, L1, L2], axis=1),
        '+pai_L3':     np.concatenate([X0, L1, L3], axis=1),
    }

    n_dec = len(ptr) - 1
    ids = [i for i in range(n_dec) if ptr[i + 1] - ptr[i] >= 2
           and np.isfinite(X0[ptr[i]:ptr[i + 1]]).all()]
    games = np.array(sorted({int(seed[i]) for i in ids}))
    np.random.default_rng(20261028).shuffle(games)
    folds = [set(games[k::5].tolist()) for k in range(5)]
    rk = make_rank_target(q, ptr, ids)

    def rows_of(dd):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in dd])

    def evaluate(v):
        dq = np.zeros(len(ids)); rl = np.full(len(ids), np.nan); dh = np.zeros(len(ids))
        for m, i in enumerate(ids):
            s, e = ptr[i], ptr[i + 1]
            b = s + int(np.argmax(q[s:e]))
            j = s + int(np.argmax(v[s:e]))
            dq[m] = q[b] - q[j]; dh[m] = hz[j]
            rl[m] = spearman(v[s:e], q[s:e])
        return dq, rl, dh

    print('=' * 92)
    print('加牌种身份：同折 oof，线性 rank 目标')
    print('=' * 92)
    res = {}
    for nm, Xv in variants.items():
        pv = np.full(n, np.nan)
        for hold in folds:
            tr = [i for i in ids if int(seed[i]) not in hold]
            te = [i for i in ids if int(seed[i]) in hold]
            rtr, rte = rows_of(tr), rows_of(te)
            m = ridge_fit(Xv[rtr], rk[rtr], l2=3.0)
            pv[rte] = ridge_pred(m, Xv[rte])
        res[nm] = evaluate(pv)
        print('  %-14s %3d维  Q %8.4f  ρ %+8.4f  点炮率 %8.5f'
              % (nm, Xv.shape[1], res[nm][0].mean(), np.nanmean(res[nm][1]),
                 res[nm][2].mean()))

    gid = np.array([int(seed[i]) for i in ids])
    ug = np.array(sorted(set(gid.tolist())))
    grp = {s: np.where(gid == s)[0] for s in ug}

    def gm(v):
        return np.array([np.nanmean(v[grp[s]]) for s in ug])

    print('\n  相对 base(87) 的配对检验：')
    b = res['base(87)']
    for nm in list(variants)[1:]:
        a_q = res[nm][0] - b[0]; a_r = res[nm][1] - b[1]
        t1, p1 = paired_t(gm(a_q)); t2, p2 = paired_t(gm(a_r))
        print('    %-14s ΔQ %+0.4f (t=%+0.2f p=%.3f)  Δρ %+0.4f (t=%+0.2f p=%.4f)'
              % (nm, a_q.mean(), t1, p1, np.nanmean(a_r), t2, p2))

    print('\n  ★ 判读：Δρ 提升 <0.005 或 p>0.05 ⇒ 牌种身份已被现有聚合特征吸收，')
    print('    这条数据上「加牌种」走不通，必须转向完整原始局面。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
