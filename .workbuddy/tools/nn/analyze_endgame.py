# -*- coding: utf-8 -*-
"""用**真正的巡目**（活牌山剩余）重做分层：晚盘到底有没有改善空间？

★★ 为什么必须重做 ★★
之前所有「巡目」分层用的都是 `real_v4.npz` 的 `turn` 列。实测它
∈ [0, 72]、中位 18 —— 它是**全局打牌序号**（四家合计），不是巡目。
所以「turn ≥ 12 占 68%、88% 损失」这条结论的字面意思是
「第 12 张牌之后」，也就是**自己第 3~4 巡**，恰恰是**开局**。

真正的巡目用 `tiles_left`（活牌山剩余 / 70，见 build_ctx.py）：
    开局  ≥ 45 张   中盘  25~45   终盘  < 25

★★ 要回答的三个问题 ★★
1. 剩余 Q 损失到底集中在哪个阶段？（决策数 × 平均损失，两个都要看）
2. 新策略（top全部 λ=1.5）在各阶段的 ΔQ 分别是多少？终盘是不是真的零改善？
3. 最优 λ 是否随阶段变化？如果终盘该更保守 / 更激进，闸门强度就不该是常数。

用法：
  python analyze_endgame.py
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from grid_oof import paired_t, spearman, znorm  # noqa: E402

LAM = 1.5


def main():
    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    turn = d['turn'].astype(np.int64)
    dcost = np.where(np.isfinite(hv), hz * hv, 0.0)

    c = np.load(os.path.join(HERE, 'buffer', 'ctx_v4.npz'), allow_pickle=True)
    ck = [str(x) for x in c['ctx_keys']]
    ctx = c['ctx'].astype(np.float64)
    j_tl = ck.index('tiles_left')
    j_dl = ck.index('is_dealer')
    j_rp = ck.index('round_prog')

    z = np.load(os.path.join(HERE, 'buffer', 'j1_oof.npz'), allow_pickle=True)
    pv = z['pv'].astype(np.float64)
    pd = z['pd'].astype(np.float64)

    recs = []
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2 or not np.isfinite(pv[s:e]).all():
            continue
        recs.append(dict(i=i, s=s, e=e, K=e - s, seed=int(seed[i]),
                         turn=int(turn[i]), b=s + int(np.argmax(q[s:e])),
                         tl=float(ctx[i, j_tl]) * 70.0,
                         dealer=bool(ctx[i, j_dl] > 0.5),
                         rp=float(ctx[i, j_rp])))
    n = len(recs)
    gid = np.array([r['seed'] for r in recs])
    tl = np.array([r['tl'] for r in recs])
    print('决策 %d / 局 %d；活牌山剩余 中位 %.0f 张（%.0f~%.0f）'
          % (n, len(set(gid.tolist())), np.median(tl), tl.min(), tl.max()))

    def pick(K, lam):
        j = np.zeros(n, np.int64)
        rho = np.full(n, np.nan)
        for m, r in enumerate(recs):
            s, e = r['s'], r['e']
            k = min(K, r['K'])
            sc = pv[s:s + k] - lam * znorm(pd[s:s + k])
            j[m] = s + int(np.argmax(sc))
            rho[m] = spearman(pv[s:e] - lam * znorm(pd[s:e]), q[s:e])
        return j, rho

    def stats(j):
        dq = np.array([q[r['b']] - q[jj] for r, jj in zip(recs, j)])
        dd = np.array([dcost[r['b']] - dcost[jj] for r, jj in zip(recs, j)])
        dh = np.array([hz[jj] for jj in j])
        return dq, dd, dh

    jb, rb = pick(2, 0.0)
    bq, bd, bh = stats(jb)
    jn, rn = pick(99, LAM)
    aq, ad, ah = stats(jn)
    dq, dd, dh, dr = aq - bq, ad - bd, ah - bh, rn - rb

    # ---------- 分层 ----------
    BUCKETS = [('开局  ≥45张', tl >= 45), ('中盘  25~45张', (tl >= 25) & (tl < 45)),
               ('终盘  <25张', tl < 25)]
    print('\n' + '=' * 96)
    print('按**活牌山剩余**分层（这才是真巡目）')
    print('=' * 96)
    print('  %-14s %6s %8s %9s %9s %10s %9s %8s'
          % ('阶段', '决策', '基线Q', '新策略Q', 'ΔQ', 'Δ放铳率', 'Δρ', '放铳率'))
    for nm, m in BUCKETS:
        if m.sum() < 20:
            continue
        print('  %-14s %6d %8.4f %9.4f %+9.4f %+10.5f %+9.4f %8.5f'
              % (nm, m.sum(), bq[m].mean(), aq[m].mean(), dq[m].mean(),
                 dh[m].mean(), np.nanmean(dr[m]), bh[m].mean()))
    print('\n  说明：基线Q = 旧策略（top2）在该阶段的剩余 Q 损失；')
    print('        新策略Q = top全部 λ=1.5 之后仍剩的；ΔQ = 新−旧（负=改善）')

    # ---------- 各阶段的最优 λ ----------
    print('\n' + '=' * 96)
    print('最优 λ 是否随阶段变化？（各阶段单独扫 λ，看 ΔQ 最小值落在哪）')
    print('=' * 96)
    print('  %-14s %s' % ('阶段', ''.join('%9s' % ('λ=%g' % L)
                                         for L in (0, 0.5, 1, 1.5, 2, 3, 5))))
    for nm, m in BUCKETS:
        if m.sum() < 20:
            continue
        cells = []
        for L in (0, 0.5, 1, 1.5, 2, 3, 5):
            jj, _r = pick(99, L)
            qq, _d, _h = stats(jj)
            cells.append('%+9.4f' % (qq - bq)[m].mean())
        print('  %-14s %s' % (nm, ''.join(cells)))

    # ---------- 是否该按阶段换 λ ----------
    print('\n' + '=' * 96)
    print('按阶段换 λ（终盘用更小/更大的闸门）比全局 λ=1.5 更好吗？')
    print('=' * 96)
    best_global = dq.mean()
    print('  全局 λ=1.5：ΔQ %+0.4f' % best_global)
    for name, mk in (('终盘 λ=0.5', tl < 25), ('终盘 λ=1', tl < 25),
                     ('终盘 λ=2', tl < 25), ('终盘 λ=3', tl < 25)):
        L = float(name.split('=')[1])
        jj, _r = pick(99, L)
        qq, _d, _h = stats(jj)
        mix = qq - bq
        mix = np.where(mk, mix, dq)        # 终盘换成 L，其余保持 1.5
        print('  %-14s ΔQ %+0.4f（差 %+0.4f，p=%.3f）'
              % (name, mix.mean(), mix.mean() - best_global,
                 paired_t(mix - dq)[1]))

    # ---------- 终盘的损失结构 ----------
    print('\n' + '=' * 96)
    print('终盘（<25 张）的剩余损失结构')
    print('=' * 96)
    m = tl < 25
    print('  终盘 %d 个决策（%.0f%%），剩余 Q 损失 %.4f，占总损失 %.0f%%'
          % (m.sum(), 100 * m.sum() / n, aq[m].mean(),
             100 * m.sum() * aq[m].mean() / (n * aq.mean())))
    dv = aq - ad
    print('    其中打点通道 %+0.4f / 放铳通道 %+0.4f' % (dv[m].mean(), ad[m].mean()))
    print('  终盘放铳率 %.5f vs 全局 %.5f（%.1f 倍）'
          % (bh[m].mean(), bh.mean(), bh[m].mean() / bh.mean()))
    print('  终盘「已与 Mortal 一致」的决策占比 %.0f%%（全局 %.0f%%）'
          % (100 * (dq[m] == 0).mean(), 100 * (dq == 0).mean()))
    # 终盘的最差决策长什么样
    idx = np.where(m)[0]
    worst = idx[np.argsort(-aq[m])[:8]]
    print('\n  终盘最差的 8 个决策（新策略仍损失最多）：')
    print('    %-6s %-5s %-6s %-7s %-7s %s' % ('局', '牌序', '余牌', 'Q损失',
                                              '放铳率', '庄'))
    for k in worst:
        r = recs[k]
        print('    %-6d %-5d %-6.0f %-7.3f %-7.4f %s'
              % (r['seed'], r['turn'], r['tl'], aq[k], bh[k],
                 '庄' if r['dealer'] else '闲'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
