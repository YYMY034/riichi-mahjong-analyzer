# -*- coding: utf-8 -*-
"""对候选点 top全部 λ=1.5 / 2.0 做落地前的深挖验证。

★★ 为什么还要再验一遍 ★★
grid_oof 已经给出「三项指标两半区同号」的结果，但均值显著不等于可用：
  · 是不是只有极少数决策被改动？（换手率低 ⇒ 结论由几笔决定）
  · 改动的那些决策是不是集中在某个巡目 / 某个危险档位？
  · 去掉最极端的 1% 局，ΔQ 会不会翻转？（重尾）
  · 两条通道各贡献多少？（用户要的是「不被放铳」，得知道它不是拿打点换来的）
  · 提前和了的局不会被记录 —— 这套数据只在「打到某个打牌决策」的局上可见，
    有没有选择偏差？（用巡目分布间接看）

用法：
  python validate_pick.py
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from grid_oof import paired_t, spearman, znorm  # noqa: E402


def boot_ci(d, n=6000, seed=13):
    d = np.asarray(d, dtype=np.float64)
    d = d[np.isfinite(d)]
    if len(d) < 5:
        return float('nan'), float('nan')
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), size=(n, len(d)))
    m = d[idx].mean(axis=1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def main():
    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    turn = d['turn'].astype(np.int64) if 'turn' in d else None
    n_dec = len(ptr) - 1
    dcost = np.where(np.isfinite(hv), hz * hv, 0.0)

    z = np.load(os.path.join(HERE, 'buffer', 'j1_oof.npz'), allow_pickle=True)
    pv_all = z['pv'].astype(np.float64)
    pd_all = z['pd'].astype(np.float64)

    recs = []
    for i in range(n_dec):
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2 or not np.isfinite(pv_all[s:e]).all():
            continue
        recs.append(dict(i=i, s=s, e=e, K=e - s, seed=int(seed[i]),
                         turn=int(turn[i]) if turn is not None else 0,
                         b=s + int(np.argmax(q[s:e]))))
    n = len(recs)
    gid = np.array([r['seed'] for r in recs])
    ug = np.array(sorted(set(gid.tolist())))
    grp = {s: np.where(gid == s)[0] for s in ug}

    def gmean(v):
        out = []
        for ix in grp.values():
            sub = v[ix][np.isfinite(v[ix])]
            out.append(sub.mean() if len(sub) else np.nan)
        return np.array(out)

    def pick(K, lam):
        j = np.zeros(n, np.int64)
        rho = np.full(n, np.nan)
        for m, r in enumerate(recs):
            s, e = r['s'], r['e']
            k = min(K, r['K'])
            sl = slice(s, s + k)
            sc = pv_all[sl] - lam * znorm(pd_all[sl])
            j[m] = s + int(np.argmax(sc))
            rho[m] = spearman(pv_all[s:e] - lam * znorm(pd_all[s:e]), q[s:e])
        return j, rho

    def stats(j):
        dq = np.array([q[r['b']] - q[jj] for r, jj in zip(recs, j)])
        dd = np.array([dcost[r['b']] - dcost[jj] for r, jj in zip(recs, j)])
        dh = np.array([hz[jj] for jj in j])
        dv = dq - dd                      # 打点通道（恒等式）
        return dq, dd, dh, dv

    jb, rb = pick(2, 0.0)                 # 基线 = 线上策略口径
    bq, bd, bh, bv = stats(jb)
    print('基线（oof top2 λ=0）：Q损失 %.4f  放铳 %.4f  点炮率 %.5f  ρ %+.4f'
          % (bq.mean(), bd.mean(), bh.mean(), np.nanmean(rb)))
    print('  → 打点通道 %.4f / 放铳通道 %.4f（两者相加 = Q损失，校验 %.1e）'
          % (bv.mean(), bd.mean(), np.abs(bq - bv - bd).max()))

    for lam in (1.0, 1.5, 2.0, 3.0):
        j, r = pick(99, lam)
        aq, ad, ah, av = stats(j)
        dq, dd, dh, dv, dr = aq - bq, ad - bd, ah - bh, av - bv, r - rb
        chg = int((j != jb).sum())
        print('\n' + '=' * 82)
        print('top全部 λ=%g' % lam)
        print('=' * 82)
        print('  换手率 %.1f%%（%d/%d 个决策选了不同的牌）'
              % (100 * chg / n, chg, n))
        lo, hi = boot_ci(gmean(dq))
        print('  ΔQ        %+0.4f   95%%CI(局级自助) [%+.4f, %+.4f]  p=%.3f'
              % (dq.mean(), lo, hi, paired_t(gmean(dq))[1]))
        print('    打点通道 %+0.4f （占改善 %.0f%%）'
              % (dv.mean(), 100 * dv.mean() / dq.mean()))
        print('    放铳通道 %+0.4f （占改善 %.0f%%）'
              % (dd.mean(), 100 * dd.mean() / dq.mean()))
        print('  Δ放铳价值 %+0.4f（p=%.3f）  Δ点炮率 %+0.5f（相对 %+.1f%%，p=%.3f）'
              % (dd.mean(), paired_t(gmean(dd))[1], dh.mean(),
                 100 * dh.mean() / bh.mean(), paired_t(gmean(dh))[1]))
        print('  Δρ        %+0.4f（p=%.3f）' % (np.nanmean(dr), paired_t(gmean(dr))[1]))
        # 重尾：局级去最差/最好 1%
        g = gmean(dq)
        g = g[np.isfinite(g)]
        cut_hi, cut_lo = np.percentile(g, 99), np.percentile(g, 1)
        print('  重尾检验：去掉 ΔQ 最差的 1%% 局 → %+0.4f；去掉最好的 1%% 局 → %+0.4f'
              % (g[g < cut_hi].mean(), g[g > cut_lo].mean()))
        # 只看改动的决策
        ch = j != jb
        if ch.sum() > 5:
            print('  只看 %d 个改动的决策：ΔQ %+0.4f  Δ放铳 %+0.4f  Δ点炮率 %+0.5f'
                  % (ch.sum(), dq[ch].mean(), dd[ch].mean(), dh[ch].mean()))
        # 巡目
        tv = np.array([r['turn'] for r in recs])
        print('  按巡目：', end='')
        for nm, mk in (('1-6', tv <= 6), ('7-11', (tv >= 7) & (tv <= 11)),
                       ('12+', tv >= 12)):
            if mk.sum() > 20:
                print(' %s ΔQ %+0.3f(n=%d)' % (nm, dq[mk].mean(), mk.sum()), end='')
        print()
        # 点炮率的绝对水平
        print('  放铳率：%.5f → %.5f（Mortal 上限 %.5f）'
              % (bh.mean(), ah.mean(),
                 np.array([hz[r['b']] for r in recs]).mean()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
