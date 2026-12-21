# -*- coding: utf-8 -*-
"""「多跑」到底能不能提高？—— 学习曲线实验。

★★ 用户的问题 ★★
「这样多跑能让模型提高牌效和和率不放铳率吗」

这个问题只有一个诚实的回答方式：**测学习曲线**。
如果加数据后指标还在涨 → 多跑有用；走平 → 多跑白费，得改特征/改目标。

★★ 设计 ★★
同一套 86 维特征 + 岭回归，训两个头：

  danger 头   目标 logit(放铳概率)     → 对应「不放铳率」
  value  头   目标 Mortal Q            → 对应「牌效」（Q 含和牌收益 + 放铳损失）

固定 20% 的局当测试集（按 seed 分组，绝不泄漏），
从剩余 80% 里抽不同比例的训练集，重复 3 次取均值±标准差。

指标统一用**决策内 Spearman**（同一局面内排序对不对 —— 这才是真正决定选牌的），
不用全局相关（全局相关会被局面难度差异虚高）。

★★ 为什么这个实验决定一切 ★★
「多跑 1000 局自博弈」的真实成本：
    跑对局        1000 × 19s  ≈ 5.5 小时
    喂 Mortal 打分 1000 × 2min ≈ 33 小时
    合计                        ≈ 40 小时
如果曲线在现有 2071 决策处已经走平，这 40 小时换不来任何提升。

用法：
  python learning_curve.py
  python learning_curve.py --reps 5
"""
import argparse
import io
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from train_danger import (build_design, ridge_fit, ridge_pred,  # noqa: E402
                          spearman)

EPS = 1e-4
OUT = os.path.join(ROOT, 'logs', 'learning_curve.json')


def expand_dec_mask(dec_mask, ptr, n_cand):
    """把「决策级」mask 展开成「候选级」mask。

    ★为什么需要这个★
    seed / test_dec 都是长度 2071 的决策级数组，
    而 feats / hz / ok_hz 是长度 23985 的候选级数组。
    直接 `&` 会报 broadcast 错误（(2071,) vs (23985,)），
    就算长度碰巧相等，语义也是错的 —— 会把第 i 个决策和第 i 个候选错配。
    """
    out = np.zeros(n_cand, dtype=bool)
    for i in np.where(dec_mask)[0]:
        out[ptr[i]:ptr[i + 1]] = True
    return out


def within_dec_spearman(pred, truth, did):
    """每个决策内部算 Spearman，再取均值。这是选牌排序的真实指标。"""
    vals = []
    for i in np.unique(did):
        m = did == i
        if m.sum() < 3:
            continue
        r = spearman(pred[m], truth[m])
        if r == r:
            vals.append(r)
    return float(np.mean(vals)) if vals else float('nan')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--npz', default=os.path.join(HERE, 'buffer', 'real_v3.npz'))
    ap.add_argument('--reps', type=int, default=3)
    ap.add_argument('--l2', type=float, default=3.0)
    ap.add_argument('--fracs', default='0.1,0.25,0.5,0.75,1.0')
    args = ap.parse_args()
    fracs = [float(x) for x in args.fracs.split(',') if x.strip()]

    d = np.load(args.npz, allow_pickle=True)
    feats = d['feats'].astype(np.float64)
    aux = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)

    n_dec = len(ptr) - 1
    ok_hz = np.isfinite(hz)
    hzc = np.clip(hz, EPS, 1 - EPS)
    y_hz = np.log(hzc / (1 - hzc))

    # 展平成「决策级」记录
    dec_seed, dec_q, dec_hz = [], [], []
    for i in range(n_dec):
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2:
            continue
        dec_seed.append(seed[i])
        dec_q.append(float(q[s:e].max()))
        dec_hz.append(float(hz[s:e].mean()) if ok_hz[s:e].all() else float('nan'))
    dec_seed = np.array(dec_seed)
    dec_q = np.array(dec_q)

    # 按 seed 划分 train / test
    seeds = np.unique(dec_seed)
    rng = np.random.default_rng(20261028)
    rng.shuffle(seeds)
    n_test = max(8, int(round(len(seeds) * 0.2)))
    test_seeds = set(seeds[:n_test].tolist())
    pool_seeds = seeds[n_test:]

    print('数据：%d 决策 / %d 局' % (n_dec, len(seeds)))
    print('  测试集 %d 局（固定），训练池 %d 局' % (n_test, len(pool_seeds)))
    print('  总候选 %d，hz 覆盖 %.1f%%' % (len(hz), 100 * ok_hz.mean()))

    # 每个决策的 did（用于决策内 Spearman）
    did = np.zeros(len(feats), dtype=np.int64)
    for i in range(n_dec):
        did[ptr[i]:ptr[i + 1]] = i

    test_dec = np.isin(seed, list(test_seeds))     # 长度 = 决策数
    # 测试集的候选（要求 hz 齐全，两个头共用同一批，保证可比）
    keep = np.zeros(len(feats), dtype=bool)
    for i in range(n_dec):
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2 or not test_dec[i]:
            continue
        if ok_hz[s:e].all():
            keep[s:e] = True
    print('  测试候选 %d 个（hz 齐全）' % keep.sum())

    Xall = build_design(feats, aux)

    results = {'danger': [], 'value': []}
    for target in ('danger', 'value'):
        y = y_hz if target == 'danger' else q
        truth = hz if target == 'danger' else q
        print('\n' + '=' * 60)
        print('目标：%s' % ('logit(放铳概率)  → 对应不放铳率' if target == 'danger'
                            else 'Mortal Q        → 对应牌效'))
        print('=' * 60)
        print('  %-8s %8s %10s %12s' % ('训练比例', '训练局', '决策内ρ', '±std'))

        for frac in fracs:
            scores = []
            nseed = max(5, int(round(len(pool_seeds) * frac)))
            for rep in range(args.reps):
                r2 = np.random.default_rng(1000 + rep)
                pick = r2.choice(pool_seeds, size=nseed, replace=False)
                # 决策级 → 候选级（两个头的维度在这里对齐）
                dec_tr = np.isin(seed, pick) & ~test_dec
                tr = expand_dec_mask(dec_tr, ptr, len(feats))
                if target == 'danger':
                    tr &= ok_hz          # 放铳标签缺失的候选不能进训练
                if tr.sum() < 50:
                    continue
                m = ridge_fit(Xall[tr], y[tr], l2=args.l2)
                pr = ridge_pred(m, Xall[keep])
                sc = within_dec_spearman(pr, truth[keep], did[keep])
                scores.append(sc)
            if not scores:
                continue
            mu, sd = float(np.mean(scores)), float(np.std(scores, ddof=1)) \
                if len(scores) > 1 else 0.0
            print('  %-8.2f %8d %10.4f %12.4f'
                  % (frac, nseed, mu, sd))
            results[target].append({'frac': frac, 'n_seeds': nseed,
                                    'rho': mu, 'sd': sd,
                                    'n_train_cand': int(tr.sum())})

    # ---------------- 判断走平没有 ----------------
    print('\n' + '=' * 60)
    print('判断：加数据还有没有用')
    print('=' * 60)
    for target, label in (('danger', '不放铳率'), ('value', '牌效')):
        arr = results[target]
        if len(arr) < 3:
            continue
        first, mid, last = arr[0], arr[len(arr) // 2], arr[-1]
        gain_total = last['rho'] - first['rho']
        gain_late = last['rho'] - mid['rho']
        print('\n  %s（%s）' % (label, target))
        print('    最小样本 %.0f%%: ρ=%.4f   →   全量: ρ=%.4f'
              % (100 * first['frac'], first['rho'], last['rho']))
        print('    全量 vs 一半: 只提升 %+.4f' % gain_late)
        if gain_late < 0.01:
            print('    ⇒ ★已走平★ 再堆 2 倍数据换不来提升，必须改特征/改目标')
        elif gain_late < 0.03:
            print('    ⇒ 接近走平，加数据收益微弱（<0.03）')
        else:
            print('    ⇒ 还有空间，加数据有效')
        results[target + '_verdict'] = {
            'total_gain': gain_total, 'late_gain': gain_late,
            'plateau': bool(gain_late < 0.01)}

    json.dump(results, io.open(OUT, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
