# -*- coding: utf-8 -*-
"""在 2440 个 oof 决策上重扫 top-k × λ，用局级聚类推断给置信区间。

★★ 为什么换到 oof 全库 ★★
留出集只有 64 局 / 293 决策，均值标准误 0.09，而效应量 0.03~0.18
⇒ 所有 p 值都在 0.1~0.9，全是「分不清」。这不是策略没用，是样本不够。
全库 oof 有 355 局 / 2440 决策，且每个决策的预测都来自没见过该局的模型。

★★ 三个指标，各有各的毛病 ★★
1. **ΔQ**（期望得点差）：经济含义最直接，但**重尾** —— 一局里一次满贯级
   判断失误能顶几十个普通决策。均值被极少数样本主导，功效低。
2. **Δρ**（决策内 pv 与 q 的秩相关）：每个决策内部归一化，分布有界、
   方差小一个量级。看「排序质量」，功效高，但不懂「这一名差多少点」。
   ★ 必须在**整个候选块**上算，不能只在 top-k 子集上算 ★
   否则基线（K=2）连秩相关的分辨率都没有（需要 ≥4 个点），
   而且 K 不同时 ρ 不可比 —— 这一条上一版踩过。
3. **Δ点炮率**（所选牌的 hz 均值）：用户真正要的「不被放铳」。
   注意它是**概率量**，与 Δ放铳（价值加权量 hz·hv）不是一回事：
   一个「点炮概率更低但点了就是满贯」的选择，hz 变好而 hz·hv 变差。
   两个都报，别混。

★★ 一个数据口径细节 ★★
`hv` 有 3.2% 缺失，实测**完全等价于 `hz == 0`**（853/853）。
此时点炮成本 hz·hv = 0，不是未知。按缺失丢掉会白扔 30% 的决策。

结论判据：Δρ 与 ΔQ 同向，且 Δ点炮率不升。只有一个显著时以 Δρ 为准。

用法：
  python grid_oof.py
"""
import argparse
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def paired_t(d):
    d = np.asarray(d, dtype=np.float64)
    d = d[np.isfinite(d)]
    if len(d) < 3:
        return float('nan'), float('nan')
    import math
    sd = d.std(ddof=1)
    if sd < 1e-12:
        return float('nan'), float('nan')
    t = d.mean() / (sd / math.sqrt(len(d)))
    return float(t), float(math.erfc(abs(t) / math.sqrt(2.0)))


def spearman(a, b):
    """决策内秩相关。少于 4 个点分辨率太低，返回 nan。"""
    if len(a) < 4:
        return np.nan
    ra = np.argsort(np.argsort(a, kind='stable'), kind='stable').astype(float)
    rb = np.argsort(np.argsort(b, kind='stable'), kind='stable').astype(float)
    ra -= ra.mean()
    rb -= rb.mean()
    den = np.sqrt((ra * ra).sum() * (rb * rb).sum())
    return float((ra * rb).sum() / den) if den > 1e-12 else np.nan


def znorm(v):
    mx, mn = v.max(), v.min()
    return np.zeros_like(v) if mx - mn < 1e-9 else (v - mn) / (mx - mn)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--oof', default='buffer/j1_oof.npz')
    ap.add_argument('--baseline-k', type=int, default=2)
    ap.add_argument('--lam-sweep', default='0,0.5,1,1.5,2,3,4,5,7,10')
    args = ap.parse_args()

    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    n_dec = len(ptr) - 1
    # hv 缺失 ⟺ hz==0 ⇒ 成本为 0，不是未知
    dcost = np.where(np.isfinite(hv), hz * hv, 0.0)

    z = np.load(os.path.join(HERE, args.oof), allow_pickle=True)
    pv_all = z['pv'].astype(np.float64)
    pd_all = z['pd'].astype(np.float64)

    recs = []
    for i in range(n_dec):
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2 or not np.isfinite(pv_all[s:e]).all():
            continue
        recs.append(dict(i=i, s=s, e=e, K=e - s, seed=int(seed[i]),
                         b=s + int(np.argmax(q[s:e]))))
    n = len(recs)
    print('可评估决策 %d / 局 %d' % (n, len({r['seed'] for r in recs})))

    gid = np.array([r['seed'] for r in recs])
    ug = np.array(sorted(set(gid.tolist())))
    grp = {s: np.where(gid == s)[0] for s in ug}

    def gmean(v):
        """按局求均值；ρ 有 15 个决策算不出（K<4），必须 nan 感知。"""
        out = []
        for ix in grp.values():
            sub = v[ix]
            sub = sub[np.isfinite(sub)]
            out.append(sub.mean() if len(sub) else np.nan)
        return np.array(out)

    def evaluate(K, lam):
        ql = np.zeros(n); dl = np.zeros(n); hl = np.zeros(n); rl = np.full(n, np.nan)
        for m, r in enumerate(recs):
            s, e = r['s'], r['e']
            # 选择：只在 top-k 里挑
            k = min(K, r['K'])
            sl = slice(s, s + k)
            sc = pv_all[sl] - lam * znorm(pd_all[sl])
            j = s + int(np.argmax(sc))
            ql[m] = q[r['b']] - q[j]
            dl[m] = dcost[r['b']] - dcost[j]
            hl[m] = hz[j]
            # 排序质量：在整个候选块上算（与 K 无关，λ 有关）
            full = slice(s, e)
            sfull = pv_all[full] - lam * znorm(pd_all[full])
            rl[m] = spearman(sfull, q[full])
        return ql, dl, hl, rl

    # ---------- 参照系 ----------
    bq, bd, bh, br = evaluate(args.baseline_k, 0.0)
    orc_h = np.array([hz[r['b']] for r in recs])
    print('\n参照系（放铳率 = 所选牌 hz 的均值，单位=每次打牌）')
    print('  Mortal 最优（不可达上限）  %.5f' % orc_h.mean())
    print('  oof top%d λ=0（=线上口径）  %.5f' % (args.baseline_k, bh.mean()))
    print('  oof 全候选 argmax           %.5f' % evaluate(99, 0.0)[2].mean())
    print('\n基线：Q损失 %.4f  放铳损失 %.4f  ρ %+.4f（%d 个决策可算）'
          % (bq.mean(), bd.mean(), np.nanmean(br), int(np.isfinite(br).sum())))

    print('\n' + '=' * 100)
    print('%-14s %17s %17s %17s %14s' % ('策略', 'ΔQ', 'Δ放铳(价值)', 'Δ点炮率', 'Δρ'))
    print('=' * 100)
    rows = []
    lams = [float(x) for x in args.lam_sweep.split(',')]
    for K in (3, 5, 8, 99):
        for lam in lams:
            aq, ad, ah, ar = evaluate(K, lam)
            dq, dd, dh, dr = aq - bq, ad - bd, ah - bh, ar - br
            pq = paired_t(gmean(dq))[1]
            pdd = paired_t(gmean(dd))[1]
            ph = paired_t(gmean(dh))[1]
            pr = paired_t(gmean(dr))[1]
            tag = 'top%-4s λ=%-4g' % (('全部' if K > 90 else K), lam)
            print('%-14s %+8.4f(p%.2f) %+8.4f(p%.2f) %+9.5f(p%.2f) %+7.4f(p%.2f)'
                  % (tag, dq.mean(), pq, dd.mean(), pdd, dh.mean(), ph,
                     np.nanmean(dr), pr))
            rows.append(dict(K=K, lam=lam, dq=dq.mean(), dd=dd.mean(),
                             dh=dh.mean(), dr=np.nanmean(dr),
                             pq=pq, pdd=pdd, ph=ph, pr=pr,
                             dqm=dq, dhm=dh, drm=dr))
        print('-' * 100)
    print('（括号 = 局级聚类配对 t 检验 p 值，单位=局，n=%d）' % len(ug))

    # ---------- 两半区 ----------
    games = ug.copy()
    np.random.default_rng(7).shuffle(games)
    h1 = set(games[:len(games) // 2].tolist())
    m1 = np.array([r['seed'] in h1 for r in recs])
    print('\n' + '=' * 100)
    print('两半区稳健性（两半区同号才算稳）')
    print('=' * 100)
    print('%-14s %21s %21s %19s' % ('策略', 'ΔQ 半区1/半区2', 'Δ点炮率 半区1/2', 'Δρ 半区1/2'))
    for r in rows:
        print('%-14s %+9.4f / %+9.4f   %+9.5f / %+9.5f   %+7.4f / %+7.4f'
              % ('top%-4s λ=%-4g' % (('全部' if r['K'] > 90 else r['K']), r['lam']),
                 r['dqm'][m1].mean(), r['dqm'][~m1].mean(),
                 r['dhm'][m1].mean(), r['dhm'][~m1].mean(),
                 r['drm'][m1].mean(), r['drm'][~m1].mean()))

    # ---------- 结论 ----------
    print('\n' + '=' * 100)
    print('结论')
    print('=' * 100)
    ok = [r for r in rows
          if r['dq'] < 0 and r['dr'] > 0 and r['pq'] < 0.05 and r['pr'] < 0.05
          and r['dh'] <= 1e-9]
    if ok:
        ok.sort(key=lambda r: r['dq'])
        r = ok[0]
        print('  ✅ 打点与放铳同时改善：top%s λ=%g'
              % (('全部' if r['K'] > 90 else r['K']), r['lam']))
        print('     ΔQ %+0.4f（p=%.3f）  Δρ %+0.4f（p=%.3f）  '
              'Δ点炮率 %+0.5f（p=%.3f）'
              % (r['dq'], r['pq'], r['dr'], r['pr'], r['dh'], r['ph']))
    else:
        print('  ❌ 不存在「ΔQ 与 Δρ 都显著改善且放铳不升」的点')
        b = min(rows, key=lambda r: r['dq'])
        print('     ΔQ 最低：top%s λ=%g  ΔQ %+0.4f（p=%.3f）Δρ %+0.4f（p=%.3f）'
              % (('全部' if b['K'] > 90 else b['K']), b['lam'],
                 b['dq'], b['pq'], b['dr'], b['pr']))

    print('\n  【只看放铳】Δ点炮率显著为负（p<0.05）的点，按 Q 代价排序：')
    safe = [r for r in rows if r['dh'] < 0 and r['ph'] < 0.05]
    if not safe:
        print('     无')
    for r in sorted(safe, key=lambda r: r['dq'])[:6]:
        print('     top%-5s λ=%-4g  Δ点炮率 %+0.5f（相对 %+.1f%%）  '
              '每局约 %+.1f 个百分点  代价 ΔQ %+0.4f（p=%.2f）  Δρ %+0.4f'
              % (('全部' if r['K'] > 90 else r['K']), r['lam'], r['dh'],
                 100 * r['dh'] / bh.mean(), 100 * r['dh'] * 17, r['dq'],
                 r['pq'], r['dr']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
