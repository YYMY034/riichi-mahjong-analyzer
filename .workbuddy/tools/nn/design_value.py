# -*- coding: utf-8 -*-
"""打点特征是不是被选列漏掉了？—— 设计矩阵消融

★★ 动机 ★★
剩余 Q 损失 0.39 里有 75% 在「打点通道」（见 analyze_value.py），
而且模型在「进张更多但打点更低」的 47 个决策上平均损失 +1.06。
但引擎其实**有**打点项：`_estimate_han_potential`（番数潜力）与
`_evaluate_big_yaku_strength`（大番路线）合成 `big_yaku`。

问题出在 `train_heads.py` 的选列：43 个原始特征里按「决策内 |Spearman|」
选 18 个，结果打点组只进了 `big_yaku`、`float_value`，
**`dora_value`、`type_value`、`dora_route` 全被漏掉**。

★★ 为什么选列会漏掉宝牌 ★★
选列标准是「这一列在决策内的排序相关」。宝牌价值高的牌往往是**该留的牌**，
而「留」这个动作在「打哪张」的候选集里表现为「这张牌的分数低」——
方向和牌效项混在一起，单列相关容易被更强壮的牌效列盖过。
但漏掉它的代价是：模型看不见「这手牌值多少点」。

★★ 测什么 ★★
全部在**留出集**上测（排除 ab_off80 的 64 局，与端到端 A/B 同一批）：
    决策内 ρ          排序相关（越高越好）
    Q 损失            模型 argmax 相对 Mortal 最优的期望得点差（越低越好）
    打点通道占比      剩余损失里有多少是「打点做小了」

用法：
  python design_value.py
  python design_value.py --holdout buffer/ab_off80.npz
"""
import argparse
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd, within_abs_corr, within_rho  # noqa: E402
from train_danger import ridge_fit, ridge_pred  # noqa: E402

L2 = 3.0
TOPK_COLS = 18
seed_g = None          # eval_design 里要按局分组做双半区，全局传一下

# 打点组：引擎里所有直接描述「和了能拿多少点」的项
VALUE_TERMS = ['big_yaku', 'type_value', 'dora_value', 'dora_route',
               'yaku_impact', 'improvement', 'craft']
# 牌效组：描述「多快能听/和」
SPEED_TERMS = ['shanten', 'ukeire_rate', 'ukeire_abs', 'block_eff',
               'block_quality', 'good_shape', 'kana', 'compound',
               'five_block', 'shuntsu_break', 'pair', 'bloat_bonus']


def eval_design(name, Xtr, ytr, Xte, te_i, ptr, te_ids, q, dcost):
    """★Xte 是压缩数组，必须按 te_i 映射回全局下标再切片★

    踩过的坑：直接 `pred[s:e]` 用全局下标切压缩数组，切到的是别人的决策，
    分数完全错位 —— 上一版据此报出的「补打点组 −13.7%」是假的。
    """
    m = ridge_fit(Xtr, ytr, l2=L2)
    pred = np.full(len(q), np.nan)
    pred[te_i] = ridge_pred(m, Xte)
    rho = within_rho(pred, q, ptr, te_ids)
    ql, dv, dd, sd = [], [], [], []
    for i in te_ids:
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2:
            continue
        blk = pred[s:e]
        if not np.isfinite(blk).all():
            continue
        j = s + int(np.argmax(blk))
        b = s + int(np.argmax(q[s:e]))
        ql.append(q[b] - q[j])
        sd.append(int(seed_g[i]))
        # 放铳通道要 hz/hv 齐全，否则跳过（hv 有 3.7% 的 NaN）
        if np.isfinite(dcost[b]) and np.isfinite(dcost[j]):
            dv.append((q[b] - dcost[b]) - (q[j] - dcost[j]))
            dd.append(dcost[b] - dcost[j])
        else:
            dv.append(np.nan)
            dd.append(np.nan)
    ql, dv, dd = np.array(ql), np.array(dv), np.array(dd)
    ok = np.isfinite(dv) & np.isfinite(dd)
    print('  %-34s ρ %+.4f   Q损失 %.4f   （打点 %+.4f / 放铳 %+.4f，n=%d）'
          % (name, rho, ql.mean(),
             dv[ok].mean() if ok.sum() else float('nan'),
             dd[ok].mean() if ok.sum() else float('nan'), ok.sum()))
    return rho, ql.mean(), ql, np.array(sd)


def main():
    global seed_g
    ap = argparse.ArgumentParser()
    ap.add_argument('--holdout', default='buffer/ab_off80.npz')
    args = ap.parse_args()

    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    feats = d['feats'].astype(np.float64)
    aux = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    terms = [str(t) for t in d['terms']]
    aux_keys = [str(t) for t in d['aux_keys']]
    n_dec = len(ptr) - 1
    n_t, n_a = len(terms), len(aux_keys)

    F = build_design_pd(feats, aux, ptr)
    dcost = hz * hv

    ho = set(np.load(os.path.join(HERE, args.holdout),
                     allow_pickle=True)['seed'].astype(int).tolist())
    ho &= set(np.unique(seed).tolist())
    tr_ids = [i for i in range(n_dec) if int(seed[i]) not in ho]
    te_ids = [i for i in range(n_dec) if int(seed[i]) in ho]

    def rows(ids):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in ids])

    tr_i, te_i = rows(tr_ids), rows(te_ids)
    seed_g = seed
    print('训练 %d 决策 / 留出 %d 决策（%d 局）'
          % (len(tr_ids), len(te_ids), len(ho)))

    # ---------- 1. 单列信号：打点组 vs 牌效组 ----------
    print('\n' + '=' * 74)
    print('单列信号（训练集决策内 |Spearman|，即选列标准）')
    print('=' * 74)
    sig = {}
    for j in range(n_t + n_a):
        sig[j] = within_abs_corr(F[:, j], q, ptr, tr_ids)
    nm_of = lambda j: (terms[j] if j < n_t
                       else 'aux.' + aux_keys[j - n_t])
    for grp, names in (('打点组', VALUE_TERMS), ('牌效组', SPEED_TERMS)):
        print('  【%s】' % grp)
        for nm in names:
            if nm in terms:
                j = terms.index(nm)
                print('    %-14s %+.3f' % (nm, sig[j]))
    for nm in aux_keys:
        j = n_t + aux_keys.index(nm)
        print('    aux.%-10s %+.3f' % (nm, sig[j]))

    # ---------- 2. 设计矩阵对照 ----------
    print('\n' + '=' * 74)
    print('设计矩阵对照（全部在留出集上，标签 = Mortal Q 值）')
    print('=' * 74)

    # 基准：现有选列规则（43 维里选 18，带上 rel 伙伴）
    corr = np.array([sig[j] for j in range(n_t + n_a)])
    top = list(np.argsort(-corr)[:TOPK_COLS])
    rel_of = {}
    for j in range(n_t):
        rel_of[j] = n_t + n_a + j
    for j in range(n_a):
        rel_of[n_t + j] = 2 * n_t + n_a + j
    base_cols = sorted(set(top) | {rel_of[j] for j in top if j in rel_of})
    print('  基准选中的打点项：%s'
          % ', '.join(nm_of(c) for c in base_cols
                      if c < n_t + n_a and nm_of(c) in VALUE_TERMS))

    def cols_for(names):
        """给定原始列名，带上它们的 rel/arel 伙伴。"""
        out = set()
        for nm in names:
            if nm in terms:
                j = terms.index(nm)
            elif nm.startswith('aux.') and nm[4:] in aux_keys:
                j = n_t + aux_keys.index(nm[4:])
            else:
                continue
            out.add(j)
            out.add(rel_of[j])
        return sorted(out)

    res = {}
    res['base'] = eval_design('① 基准（选列 18 项，36 维）',
                              F[tr_i][:, base_cols], q[tr_i],
                              F[te_i][:, base_cols], te_i, ptr, te_ids, q, dcost)

    # ② 基准 + 打点组补全
    extra = [nm for nm in VALUE_TERMS if nm in terms]
    cols2 = sorted(set(base_cols) | set(cols_for(extra)))
    res['value'] = eval_design('② 基准 + 打点组补全（%d 维）' % len(cols2),
                               F[tr_i][:, cols2], q[tr_i],
                               F[te_i][:, cols2], te_i, ptr, te_ids, q, dcost)

    # ③ 打点组 + 牌效组全给（不选列）
    cols3 = cols_for(VALUE_TERMS + SPEED_TERMS)
    res['both'] = eval_design('③ 打点组+牌效组全给（%d 维）' % len(cols3),
                              F[tr_i][:, cols3], q[tr_i],
                              F[te_i][:, cols3], te_i, ptr, te_ids, q, dcost)

    # ④ 只给打点组（看它单独有多少信息）
    cols4 = cols_for(VALUE_TERMS)
    res['value_only'] = eval_design('④ 只给打点组（%d 维）' % len(cols4),
                                    F[tr_i][:, cols4], q[tr_i],
                                    F[te_i][:, cols4], te_i, ptr, te_ids, q, dcost)

    # ⑤ 只给牌效组
    cols5 = cols_for(SPEED_TERMS)
    res['speed_only'] = eval_design('⑤ 只给牌效组（%d 维）' % len(cols5),
                                    F[tr_i][:, cols5], q[tr_i],
                                    F[te_i][:, cols5], te_i, ptr, te_ids, q, dcost)

    # ⑥ 基准 + 显式交互（进张 × 打点）
    ju = terms.index('ukeire_rate')
    jv = terms.index('big_yaku')
    jd = terms.index('dora_value')
    inter = np.concatenate([
        F[:, base_cols],
        (F[:, ju] * F[:, jv]).reshape(-1, 1),      # 进张 × 大番潜力
        (F[:, ju] * F[:, jd]).reshape(-1, 1),      # 进张 × 宝牌
        np.abs(F[:, jv]).reshape(-1, 1),           # 大番潜力的绝对值
    ], axis=1)
    res['inter'] = eval_design('⑥ 基准 + 交互(进张×打点)（%d 维）' % inter.shape[1],
                               inter[tr_i], q[tr_i], inter[te_i], te_i, ptr, te_ids,
                               q, dcost)

    # ---------- 3. 结论 ----------
    print('\n' + '=' * 74)
    print('结论')
    print('=' * 74)
    b = res['base'][1]
    for k, nm in (('value', '② 补全打点组'), ('both', '③ 全给'),
                  ('inter', '⑥ 交互项')):
        dq = res[k][1] - b
        flag = '  ← 更好' if dq < -1e-4 else ('' if abs(dq) < 1e-4 else '  ← 更差')
        print('  %-16s Q损失 %+0.4f  ρ %+0.4f%s'
              % (nm, dq, res[k][0] - res['base'][0], flag))

    # 双半区复核最好的那个
    best_k = min(('value', 'both', 'inter'), key=lambda k: res[k][1])
    print('\n  双半区复核「%s」（按局劈两半，只有两半同向才算数）：' % best_k)
    sd = res[best_k][3]
    base_ql = res['base'][2]
    new_ql = res[best_k][2]
    games = sorted(set(sd.tolist()))
    half = len(games) // 2
    h1, h2 = set(games[:half]), set(games[half:])
    for nm, hs in (('半区1', h1), ('半区2', h2)):
        m = np.array([g in hs for g in sd])
        if m.sum() < 5:
            continue
        d = (new_ql - base_ql)[m].mean()
        print('    %-6s n=%3d  ΔQ %+0.4f（%s）'
              % (nm, m.sum(), d, '变好' if d < 0 else '变差/持平'))
    print('\n  只给打点组 Q损失 %.4f / 只给牌效组 %.4f / 基准 %.4f'
          % (res['value_only'][1], res['speed_only'][1], b))
    print('  ⇒ 打点组单独的信息量%s牌效组'
          % ('不如' if res['value_only'][1] > res['speed_only'][1] else '不弱于'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
