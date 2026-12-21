# -*- coding: utf-8 -*-
"""top全部 λ=2 到底过不过？—— 用局级聚类 + 自助法把「半区2 放铳 +0.029」钉死。

★★ 上一轮卡在哪 ★★
网格判据要求「两半区的放铳损失都不变差」。top全部 λ=2 只差这一条：
    半区2 Δ放铳 +0.0289
但同一行的 ΔQ 是 −0.037、Δ点炮概率是 −0.00091（都在改善）。
所以必须先回答：这 +0.0289 是真信号还是噪声？

★★ 三个方法学问题 ★★
1. **推断单位错了**：网格把每个决策当独立样本，但同一局内的决策高度相关
   （同一副牌、同一个对手、同一段运势）。正确做法是先按局求均值，
   再对「局」做配对检验 —— 这叫聚类稳健推断，会**放大**标准误，
   让假阳性变少。
2. **Δ放铳 是价值加权量，不是概率量**：
   dd = hz·hv[最优] − hz·hv[所选]，hv（放铳损失点数）逐候选不同。
   一个「点炮概率更低但点了就是满贯」的选择，dd 会变差而 hz 会变好。
   用户要的「不被放铳」更接近 hz，两个都报。
3. **重尾**：放铳是稀有事件，均值被极少数大牌主导。去掉最差的 1%
   看结论是否翻转 —— 若翻转，说明「变差」只是几笔运气，不是策略。

用法：
  python _diag_grid2.py
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd, design_d          # noqa: E402
from train_joint import value_matrix                       # noqa: E402
from train_danger import ridge_pred                        # noqa: E402
from policy_free import load_head, znorm                   # noqa: E402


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
    return float(t), float(math.erfc(abs(t) / np.sqrt(2.0)))


def boot_ci(d, n=4000, seed=11):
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
    feats = d['feats'].astype(np.float64)
    aux = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    turn = d['turn'].astype(np.int64) if 'turn' in d else np.zeros(len(ptr) - 1, np.int64)
    n_dec = len(ptr) - 1

    F = build_design_pd(feats, aux, ptr)
    D = design_d(F, ptr)

    def heads(vname, dname):
        vp = os.path.join(HERE, 'ckpt', vname)
        dp = os.path.join(HERE, 'ckpt', dname)
        mv, md = load_head(vp), load_head(dp)
        M, cols = value_matrix(F, ptr, vp, dp)
        return ridge_pred(mv, M[:, cols]), ridge_pred(md, D)

    ho = set(np.load(os.path.join(HERE, 'buffer', 'ab_off80.npz'),
                     allow_pickle=True)['seed'].astype(int).tolist())
    ho &= set(np.unique(seed).tolist())

    # 决策表
    recs = []
    for i in range(n_dec):
        if int(seed[i]) not in ho:
            continue
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2:
            continue
        if not (np.isfinite(hz[s:e]).all() and np.isfinite(hv[s:e]).all()):
            continue
        recs.append(dict(i=i, s=s, e=e, K=e - s, seed=int(seed[i]),
                         turn=int(turn[i]) if i < len(turn) else 0,
                         b=s + int(np.argmax(q[s:e]))))
    print('决策 %d 个，局 %d 个（留出集）' % (len(recs), len(ho)))

    games = sorted({r['seed'] for r in recs})
    rng = np.random.default_rng(7)
    rng.shuffle(games)
    h1 = set(games[:len(games) // 2])
    h2 = set(games[len(games) // 2:])
    print('半区1 %d 局 / 半区2 %d 局' % (len(h1), len(h2)))

    def evaluate(pv, pd, K, lam, base=None):
        """返回逐决策 (dq, dd, dhz)。base 给定时用 base 的选择做对照。"""
        ql = np.zeros(len(recs))
        dl = np.zeros(len(recs))
        hl = np.zeros(len(recs))
        pick = []
        for n, r in enumerate(recs):
            s = r['s']
            k = min(K, r['K'])
            cand = np.arange(k)
            sc = pv[s:s + k][cand] - lam * znorm(pd[s:s + k][cand])
            j = s + int(cand[int(np.argmax(sc))])
            pick.append(j)
            ql[n] = q[r['b']] - q[j]
            dl[n] = hz[r['b']] * hv[r['b']] - hz[j] * hv[j]
            hl[n] = hz[j]
        return ql, dl, hl, np.array(pick)

    # ---------- 基线 ----------
    pv_on, pd_on = heads('value_head.npz', 'danger_head.npz')   # 线上当前
    pv_j, pd_j = heads('j1_value.npz', 'j1_danger.npz')         # 联合头

    bq_on, bd_on, bh_on, _ = evaluate(pv_on, pd_on, 2, 0.0)
    bq_j, bd_j, bh_j, pick_top2 = evaluate(pv_j, pd_j, 2, 0.0)

    print('\n' + '=' * 88)
    print('第一步：只换头，不换策略（都是 top2 翻转 = 线上策略）')
    print('=' * 88)
    print('  %-22s %10s %10s %11s' % ('', 'Q损失', '放铳损失', '点炮概率'))
    print('  %-22s %10.4f %10.4f %11.5f' % ('线上头（36维）', bq_on.mean(),
                                            bd_on.mean(), bh_on.mean()))
    print('  %-22s %10.4f %10.4f %11.5f' % ('联合头（87维）', bq_j.mean(),
                                            bd_j.mean(), bh_j.mean()))
    for nm, x, y, z in (('ΔQ', bq_j - bq_on, bd_j - bd_on, bh_j - bh_on),):
        tq, pq = paired_t(x)
        td, pdd = paired_t(y)
        print('  只换头：ΔQ %+0.4f (p=%.3f)  Δ放铳 %+0.4f (p=%.3f)  Δ点炮率 %+0.5f'
              % (x.mean(), pq, y.mean(), pdd, z.mean()))

    # ---------- 第二步：统计检验 ----------
    print('\n' + '=' * 88)
    print('第二步：放开自由度，逐策略做局级聚类检验（基线 = 联合头 top2）')
    print('=' * 88)
    gid = np.array([r['seed'] for r in recs])
    half = np.array([1 if r['seed'] in h1 else 2 for r in recs])
    ug = np.array(sorted(set(gid.tolist())))

    def game_mean(v, g):
        """按局求均值（局内决策先平均，消除相关性）。"""
        m = np.array([v[gid == s].mean() for s in g])
        return m

    cands = [('top3   λ=2', 3, 2.0), ('top5   λ=2', 5, 2.0),
             ('top全部 λ=2', 99, 2.0), ('top全部 λ=3', 99, 3.0),
             ('top全部 λ=1', 99, 1.0), ('top全部 λ=0', 99, 0.0)]

    for tag, K, lam in cands:
        aq, ad, ah, _ = evaluate(pv_j, pd_j, K, lam)
        dq, dd, dh = aq - bq_j, ad - bd_j, ah - bh_j
        print('\n  %s  （Δ 相对 联合头 top2）' % tag)
        for h in (1, 2):
            m = half == h
            gsub = np.array([s for s in ug if ((gid == s) & m).any()])
            # 局级聚类
            xg = game_mean(dq, gsub)
            yg = game_mean(dd, gsub)
            zg = game_mean(dh, gsub)
            tq, pq = paired_t(xg)
            td, pdd = paired_t(yg)
            lo, hi = boot_ci(yg)
            # 重尾：去掉放铳最差的 1% 局
            cut = np.percentile(yg, 99)
            yt = yg[yg < cut]
            print('    半区%d (%d决策/%d局)  ΔQ %+0.4f (p=%.3f)  '
                  'Δ放铳 %+0.4f (p=%.3f, 95%%CI [%+.4f,%+.4f], 去最差1%% %+.4f)  '
                  'Δ点炮率 %+0.5f (p=%.3f)'
                  % (h, m.sum(), len(gsub), dq[m].mean(), pq, dd[m].mean(), pdd,
                     lo, hi, yt.mean(), dh[m].mean(), paired_t(zg)[1]))
        # 整体
        xg = game_mean(dq, ug)
        yg = game_mean(dd, ug)
        zg = game_mean(dh, ug)
        print('    全体         ΔQ %+0.4f (p=%.3f)  Δ放铳 %+0.4f (p=%.3f)  '
              'Δ点炮率 %+0.5f (p=%.3f)'
              % (dq.mean(), paired_t(xg)[1], dd.mean(), paired_t(yg)[1],
                 dh.mean(), paired_t(zg)[1]))

    # ---------- 第三步：放铳变差来自哪里 ----------
    print('\n' + '=' * 88)
    print('第三步：top全部 λ=2 的放铳「变差」是几笔大牌，还是普遍性偏移？')
    print('=' * 88)
    aq, ad, ah, _ = evaluate(pv_j, pd_j, 99, 2.0)
    dd = ad - bd_j
    m2 = half == 2
    x = dd[m2]
    n_bad = int((x > 1e-9).sum())
    print('  半区2 %d 个决策：放铳变差 %d 个（%.1f%%），不变 %d 个，变好 %d 个'
          % (m2.sum(), n_bad, 100 * n_bad / m2.sum(),
             int((np.abs(x) <= 1e-9).sum()), int((x < -1e-9).sum())))
    top = np.argsort(-x)[:5]
    idx2 = np.where(m2)[0]
    print('  最差的 5 笔贡献了总增量的 %.0f%%：'
          % (100 * x[top].sum() / max(x.sum(), 1e-12)))
    for t in top:
        n = idx2[t]
        r = recs[n]
        j_new = int(np.where(np.arange(len(recs)) == n)[0][0])
        print('    决策#%d 局%d 巡%d  Δ放铳 %+0.3f  ΔQ %+0.3f'
              % (r['i'], r['seed'], r['turn'], x[t], (aq - bq_j)[n]))
    print('  去掉这 5 笔后，半区2 Δ放铳 = %+0.4f'
          % (np.delete(x, top).mean()))

    return 0


if __name__ == '__main__':
    sys.exit(main())
