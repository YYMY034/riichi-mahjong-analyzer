# -*- coding: utf-8 -*-
"""放开决策自由度：top-k 里挑，配危险闸门，能不能既提打点又不伤放铳？

★★ 问题出在哪 ★★
现在的接入策略是「只在引擎前二名之间翻一次」。这条策略几乎把容易的收益吃完了：
剩余损失 0.39 里，58% 的决策已经和 Mortal 完全一致（dq=0）。
但**打点高的牌天生进张少**，引擎按 Σφ 排会把它压到第 4~5 名 ——
模型根本看不见它。所以「打点提不上去」不是特征问题，是**自由度问题**。

★★ 为什么不能直接放开 ★★
离线已经看到：放开到全候选 argmax（`value`）Q 损失更低，但**放铳变差**
（ho2 头上 Δ放铳 −0.10）。所以必须配危险闸门：
    score = 值头 − λ · 危险头
问题是之前 λ 扫出来「半区2 变差」，所以线上默认关。

★★ 这个脚本要回答的 ★★
在 top-k × λ 的网格上，存不存在一个点，同时满足：
    Q 损失两半区都降
    放铳损失两半区都不变差
    点炮概率均值不升高
存在 ⇒ 放开自由度可行，缺的只是闸门强度。
不存在 ⇒ 得先换危险头，再谈放开。

用法：
  python policy_free.py --ckpt ho2 --seeds-from buffer/ab_off80.npz
"""
import argparse
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd, design_d  # noqa: E402
from train_joint import value_matrix  # noqa: E402
from train_danger import ridge_pred  # noqa: E402

DEC_PER_GAME = 6.2


def znorm(v):
    mx, mn = np.nanmax(v), np.nanmin(v)
    return np.zeros_like(v) if mx - mn < 1e-9 else (v - mn) / (mx - mn)


def load_head(p):
    z = np.load(p, allow_pickle=True)
    return {'w': z['w'], 'b': float(z['b'][0]), 'mu': z['mu'], 'sd': z['sd'],
            'cols': z['cols'].astype(np.int64)}


def paired_t(d):
    d = np.asarray(d, dtype=np.float64)
    d = d[np.isfinite(d)]
    if len(d) < 3:
        return float('nan'), float('nan')
    import math
    m, sd = d.mean(), d.std(ddof=1)
    if sd < 1e-12:
        return float('nan'), float('nan')
    t = m / (sd / math.sqrt(len(d)))
    return float(t), float(math.erfc(abs(t) / math.sqrt(2.0)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ckpt', default='ho2')
    ap.add_argument('--seeds-from', default='buffer/ab_off80.npz')
    args = ap.parse_args()

    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    feats = d['feats'].astype(np.float64)
    aux = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    n_dec = len(ptr) - 1

    F = build_design_pd(feats, aux, ptr)
    D = design_d(F, ptr)
    vp = os.path.join(HERE, 'ckpt', '%s_value.npz' % args.ckpt)
    dp = os.path.join(HERE, 'ckpt', '%s_danger.npz' % args.ckpt)
    mv = load_head(vp)
    md = load_head(dp)
    # ★必须走 value_matrix★：联合头的第 86/87 列是危险头预测，
    # 直接拿 F[:, mv['cols']] 会漏掉这两列（cols 里有 87 ⇒ 越界或错位）。
    M, cols = value_matrix(F, ptr, vp, dp)
    pv_all = ridge_pred(mv, M[:, cols])
    pd_all = ridge_pred(md, D)

    hp = args.seeds_from if os.path.isabs(args.seeds_from) \
        else os.path.join(HERE, args.seeds_from)
    ho = set(np.load(hp, allow_pickle=True)['seed'].astype(int).tolist())
    ho &= set(np.unique(seed).tolist())

    # 收集决策
    recs = []
    for i in range(n_dec):
        if int(seed[i]) not in ho:
            continue
        s, e = ptr[i], ptr[i + 1]
        K = e - s
        if K < 2:
            continue
        qq, hzb, hvb = q[s:e], hz[s:e], hv[s:e]
        b = s + int(np.argmax(qq))
        if not np.isfinite(hzb).all() or not np.isfinite(hvb).all():
            continue
        recs.append(dict(i=i, s=s, e=e, K=K, seed=int(seed[i]),
                         qq=qq, dc=hzb * hvb, hz=hzb,
                         pv=pv_all[s:e], pd=pd_all[s:e], b=b))
    print('评估 %d 个决策（%d 局，hz/hv 齐全）' % (len(recs), len(ho)))

    games = sorted({r['seed'] for r in recs})
    np.random.default_rng(7).shuffle(games)
    h1 = set(games[:len(games) // 2])
    h2 = set(games[len(games) // 2:])

    def run(K, lam):
        """top-K（按引擎行序）里选 argmax(pv − λ·znorm(pd))。"""
        ql, dl, hzl = [], [], []
        for r in recs:
            k = min(K, r['K'])
            cand = np.arange(k)                    # 行序 = 引擎名次
            sc = r['pv'][cand] - lam * znorm(r['pd'][cand])
            j = r['s'] + int(cand[int(np.argmax(sc))])
            ql.append(float(q[r['b']] - q[j]))
            dl.append(float(r['dc'][r['b'] - r['s']] - r['dc'][j - r['s']]))
            hzl.append(float(r['hz'][j - r['s']]))
        return (np.array(ql), np.array(dl), np.array(hzl))

    # 基线：引擎前二名翻转（当前线上策略），用同一套头
    def base_top2():
        ql, dl, hzl = [], [], []
        for r in recs:
            j = r['s'] + (1 if r['pv'][1] > r['pv'][0] + 1e-9 else 0)
            ql.append(float(q[r['b']] - q[j]))
            dl.append(float(r['dc'][r['b'] - r['s']] - r['dc'][j - r['s']]))
            hzl.append(float(r['hz'][j - r['s']]))
        return np.array(ql), np.array(dl), np.array(hzl)

    bq, bd, bh = base_top2()
    print('\n基线（当前线上策略：前二名翻转）  Q损失 %.4f  放铳 %.4f  点炮概率 %.4f'
          % (bq.mean(), bd.mean(), bh.mean()))
    print('  折算每局 %+0.2f 点' % (0.0,))

    print('\n' + '=' * 84)
    print('top-k × 危险闸门 λ 网格（Δ 相对「前二名翻转」基线）')
    print('=' * 84)
    print('  %-10s %9s %9s %9s %9s %9s' %
          ('策略', 'ΔQ', 'Δ放铳', 'Δ点炮率', '半区1 ΔQ', '半区2 ΔQ'))
    rows = []
    for K in (2, 3, 5, 99):
        for lam in (0.0, 0.25, 0.5, 1.0, 2.0):
            if K == 2 and lam == 0.0:
                continue                       # 就是基线
            ql, dl, hzl = run(K, lam)
            dq = ql - bq
            dd = dl - bd
            dh = hzl - bh
            m1 = np.array([r['seed'] in h1 for r in recs])
            m2 = np.array([r['seed'] in h2 for r in recs])
            ok = (dq.mean() < -1e-4 and dd.mean() >= -1e-9 and dh.mean() <= 1e-9
                  and dq[m1].mean() < 0 and dq[m2].mean() < 0
                  and dd[m1].mean() >= -1e-9 and dd[m2].mean() >= -1e-9)
            tag = 'top%-3s λ=%-4.2f' % (('全部' if K > 90 else K), lam)
            print('  %-10s %+9.4f %+9.4f %+9.5f %+9.4f %+9.4f %s'
                  % (tag, dq.mean(), dd.mean(), dh.mean(),
                     dq[m1].mean(), dq[m2].mean(), '  ✅' if ok else ''))
            rows.append((K, lam, dq.mean(), dd.mean(), dh.mean(), ok))

    good = [r for r in rows if r[5]]
    print('\n' + '=' * 84)
    if good:
        good.sort(key=lambda r: r[2])
        K, lam, dq, dd, dh, _ = good[0]
        print('✅ 存在可行点：top%s × λ=%.2f' % (('全部' if K > 90 else K), lam))
        print('   ΔQ %+0.4f（每局 %+0.2f 点）  Δ放铳 %+0.4f  Δ点炮率 %+0.5f'
              % (dq, -dq * DEC_PER_GAME, dd, dh))
        print('   ⇒ 放开自由度可行，缺的只是闸门强度')
    else:
        print('❌ 网格里没有可行点')
        print('   ⇒ 放开自由度必须先换更准的危险头；在当前危险头下')
        print('     「提打点」和「不放铳」是同一个自由度的两端，不可兼得。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
