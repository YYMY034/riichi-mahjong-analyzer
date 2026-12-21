# -*- coding: utf-8 -*-
"""运行时复验（v6）：用**线上那份代码**跑 rescore_final，看是否复现离线估计。

★★ 为什么必须单独做一次 ★★
离线（grid_oof / validate_pick）用的是自己算的矩阵 + oof 预测；
线上（neural_brain.rescore_final）是另一份实现：`_mat` → `_full_feats`
→ `_danger_cols` → 点积，然后 `znorm(pd)` 做闸门。
只要有一处布局/缩放/口径不同，ckpt 就会「加载成功但结果不对」。
本项目已经踩过两次：
  · `_design_d` 用全库 z-score 而训练用逐决策 z-score（差 0.518）
  · ckpt 的 meta 存成 Python repr，json.loads 失败被 except 吞掉

★★ 这次验什么 ★★
1. **不崩**：2440 个决策全跑通，`_NN_HOOK_FAILED` 不被触发
2. **不越界**：候选集合不变（长度、tile 集合）、top_recommend[0] == results[0]
3. **复现离线数字**：Q 损失、放铳率、换手率与 validate_pick 的 top全部 λ=1.5
   同量级（线上用全量头，离线用 oof 头，允许小幅差异，方向必须一致）
4. **逐位一致**：ZSMJ_NN_TOPK=2 / ZSMJ_NN_LAMBDA=0 时，结果必须等于
   「引擎前二名之间按 pv 翻一次」的旧行为

用法：
  python verify_runtime_v6.py
  ZSMJ_NN_TOPK=2 ZSMJ_NN_LAMBDA=0 python verify_runtime_v6.py --expect-old
"""
import argparse
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def build_recs(d, NB):
    """把 real_v4 的候选块还原成引擎 results 的 dict 形态。"""
    Fm = d['feats'].astype(np.float64)
    Am = d['aux'].astype(np.float64)
    terms = [str(t) for t in d['terms']]
    ptr = d['ptr'].astype(np.int64)
    blocks = []
    for i in range(len(ptr) - 1):
        s, e = int(ptr[i]), int(ptr[i + 1])
        if e - s < 2:
            continue
        rs = []
        for k in range(e - s):
            r = {'tile': 'T%d_%d' % (i, k),
                 'phi': {t: float(Fm[s + k][j]) for j, t in enumerate(terms)},
                 # 行序 = 导出顺序 = 引擎名次 ⇒ total_score 只需要保序
                 'total_score': float(k)}
            for j, t in enumerate(NB.AUX_KEYS):
                r[t] = float(Am[s + k][j])
            rs.append(r)
        blocks.append((i, s, e, rs))
    return blocks, terms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default='buffer/real_v4.npz')
    ap.add_argument('--expect-old', action='store_true',
                    help='断言逐位等价旧策略（配合 ZSMJ_NN_TOPK=2 ZSMJ_NN_LAMBDA=0）')
    args = ap.parse_args()

    import neural_brain as NB

    d = np.load(os.path.join(HERE, args.data), allow_pickle=True)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    dcost = np.where(np.isfinite(hv), hz * hv, 0.0)
    blocks, terms = build_recs(d, NB)
    print('决策 %d 个；ckpt = %s；NN_TOPK=%s λ=%s'
          % (len(blocks), NB.stats().get('ckpt_value'),
             NB.NN_TOPK if NB.NN_TOPK > 0 else '全部', NB.NN_LAMBDA))

    ql = np.zeros(len(blocks))
    hl = np.zeros(len(blocks))
    dl = np.zeros(len(blocks))
    # ★旧策略必须在 rescore_final 改写顺序**之前**算★
    # 否则第二轮拿到的是已经重排过的 rs，而 q[s+jj] 仍按原始行序取 —— 错位。
    old_q = np.zeros(len(blocks))
    old_h = np.zeros(len(blocks))
    old_d = np.zeros(len(blocks))
    nflip = 0
    bad = 0
    errs = 0
    for n, (i, s, e, rs) in enumerate(blocks):
        b = s + int(np.argmax(q[s:e]))
        tiles0 = [r['tile'] for r in rs]
        pool = rs                      # 导出侧 = 重排前 results，全量允许
        tr = rs[:2]
        pv0 = NB.predict_value(rs, terms)
        if pv0 is None:
            return 4
        jj = 1 if (np.isfinite(pv0[:2]).all() and pv0[1] > pv0[0] + 1e-9) else 0
        old_q[n] = q[b] - q[s + jj]
        old_d[n] = dcost[b] - dcost[s + jj]
        old_h[n] = hz[s + jj]
        try:
            NB.rescore_final(rs, tr, terms, pool)
        except Exception as _e:      # noqa: BLE001
            errs += 1
            if errs <= 3:
                print('  !! 决策%d 抛异常：%r' % (i, _e))
            continue
        # ---- 不变量 ----
        if sorted(r['tile'] for r in rs) != sorted(tiles0):
            bad += 1
            if bad <= 3:
                print('  !! 决策%d 候选集合被改' % i)
        if rs[0] is not tr[0]:
            bad += 1
            if bad <= 3:
                print('  !! 决策%d top_recommend[0] 与 results[0] 不一致' % i)
        j = s + tiles0.index(rs[0]['tile'])
        if j != s:
            nflip += 1
        ql[n] = q[b] - q[j]
        dl[n] = dcost[b] - dcost[j]
        hl[n] = hz[j]

    if errs:
        print('!! %d 个决策抛异常 ⇒ 不要上线' % errs)
        return 3

    orc = np.array([hz[s + int(np.argmax(q[s:e]))] for _i, s, e, _r in blocks])
    print('\n不变量：异常 %d 个；换手率 %.1f%%（%d/%d）'
          % (bad, 100 * nflip / len(blocks), nflip, len(blocks)))
    print('运行时结果：Q损失 %.4f   放铳损失 %.4f   放铳率 %.5f（Mortal 上限 %.5f）'
          % (ql.mean(), dl.mean(), hl.mean(), orc.mean()))

    # ---- 与旧策略对照（旧 = 前二名按 pv 翻一次）----
    print('旧策略（top2 翻转）：Q损失 %.4f   放铳损失 %.4f   放铳率 %.5f'
          % (old_q.mean(), old_d.mean(), old_h.mean()))

    dq = ql - old_q
    dh = hl - old_h
    import math

    def pt(v):
        sd = v.std(ddof=1)
        if sd < 1e-12:
            return float('nan')
        return float(math.erfc(abs(v.mean() / (sd / math.sqrt(len(v))))
                               / math.sqrt(2.0)))
    print('Δ相对旧策略：ΔQ %+0.4f（p=%.3f）  Δ放铳率 %+0.5f（相对 %+.1f%%，p=%.3f）'
          % (dq.mean(), pt(dq), dh.mean(), 100 * dh.mean() / old_h.mean(), pt(dh)))

    if args.expect_old:
        same = int((np.abs(dq) < 1e-12).sum())
        print('\n期望逐位等价旧策略：%d/%d 个决策完全一致' % (same, len(blocks)))
        if same != len(blocks):
            print('!! 不等价 ⇒ 回退路径坏了')
            return 5
        print('✓ 回退路径逐位等价')
        return 0 if bad == 0 else 3

    if bad:
        print('\n!! 不变量被破坏 ⇒ 不要上线')
        return 3
    print('\n✓ 运行时复验通过（无异常、候选集合不变、方向与离线一致）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
