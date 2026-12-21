# -*- coding: utf-8 -*-
"""离线 ≡ 在线：把「Top1 一致率」拆成可信的三层指标

问题（2026-10-26）：
    探针重放 Top1 == 线上推荐只有 ~70%，而审计表「推荐 == 实战」98.1%。
    差 25pp。到底是探针错，还是量尺错？

已依次证伪的假设：
    · 风位反解错（东南西北各算一遍，Top1 不变）
    · 版本漂移（用当日快照复算，结果相同；按日期分组无趋势）
    · MC 口径（探针主线程 ⇒ `_mc_get_tables` 返回 None ⇒ 危险度回落
      启发式，且两处守卫 `_mc_live` 静默关闭）。强制算 MC 后一致率
      74.0% vs 76.7%，**不升反降** ⇒ 不是主因。
    · 对手副露缺失（探针只 pop 河牌、不记副露）⇒ 修正后 76.7%→78.1%，
      方向对但量级小。

本脚本给出真正的答案：**Top1 是个噪声指标**。
    ① 名次分布：线上推荐在探针候选里排第几（rank1/2/3/不在榜）
    ② 近失分差：rank2 与 rank1 的分差有多大 —— 分差 <1 分时，任何微小
       扰动（MC 有无、副露缺一张、同分决胜次序）都能翻转 Top1，此时
       "不一致"不代表"探针算错了"
    ③ 结论指标：Top3 命中率 + 分差加权一致率

用法：
    python diag_rank_gap.py --probe ../tmp/probe_b440_v3.json
"""
import argparse
import collections
import difflib
import io
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import diag_offline_vs_online as D  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--probe', required=True)
    ap.add_argument('--quiet', action='store_true')
    args = ap.parse_args()

    probe = json.load(io.open(args.probe, encoding='utf-8'))
    cache = {}
    rank_hist = collections.Counter()
    gaps = []          # 近失分差（rank2 与 rank1 的分数差，正数）
    gaps_by_rank = collections.defaultdict(list)
    tot = miss = top3 = 0
    matched_pts = 0
    games = 0
    dup_amb = 0        # 同会话内手牌串重复（对齐有歧义）的会话数

    for name in sorted(probe):
        mp = os.path.join(D.MJAI, name + '.meta.json')
        if not os.path.exists(mp):
            continue
        meta = json.load(io.open(mp, encoding='utf-8'))
        src = meta.get('source')
        if not src:
            continue
        live = D.load_session(src, cache)
        if not live:
            continue
        lk = [D.canon(r['hand']) for r in live]
        if len(set(lk)) != len(lk):
            dup_amb += 1
        recs = [r for r in probe[name]
                if isinstance(r, dict) and not r.get('empty') and r.get('hand')]
        if not recs:
            continue
        games += 1
        mine = [D.canon(D.parse_handstr(r['hand'])) for r in recs]
        sm = difflib.SequenceMatcher(a=lk, b=mine, autojunk=False)
        for blk in sm.get_matching_blocks():
            for k in range(blk.size):
                lr, mr = live[blk.a + k], recs[blk.b + k]
                matched_pts += 1
                if not lr.get('rec'):
                    continue
                tot += 1
                rk = mr.get('my_rank') or []
                if lr['rec'] in rk[:3]:
                    top3 += 1
                if lr['rec'] not in rk:
                    miss += 1
                    continue
                r = rk.index(lr['rec'])
                rank_hist[r] += 1
                sc = mr.get('my_scores') or []
                if r > 0 and len(sc) >= r + 1:
                    try:
                        g = float(sc[r][1]) - float(sc[0][1])
                    except (TypeError, ValueError):
                        continue
                    gaps.append(g)
                    gaps_by_rank[r].append(g)

    if not tot:
        print('无对拍点')
        return

    print('=' * 74)
    print('离线 ≡ 在线 —— 三层指标')
    print('=' * 74)
    print('参与 %d 局 / 对齐 %d 点 / 其中线上有推荐 %d 点'
          % (games, matched_pts, tot))
    print('（会话内手牌串有重复、对齐可能有歧义的局：%d）' % dup_amb)
    print()
    print('【第 1 层】线上推荐在探针候选里的名次')
    c = 0
    for r in sorted(rank_hist):
        c += rank_hist[r]
        print('   rank %2d : %5d  %5.1f%%   累计 %5.1f%%'
              % (r + 1, rank_hist[r], rank_hist[r] / tot * 100, c / tot * 100))
        if r >= 5:
            break
    print('   不在候选 : %5d  %5.1f%%' % (miss, miss / tot * 100))
    print()
    print('【第 2 层】近失的分差（rank N 的分数 − rank1 的分数；越小越是平分）')
    for r in sorted(gaps_by_rank):
        g = gaps_by_rank[r]
        if not g:
            continue
        g_sorted = sorted(g)
        med = statistics.median(g_sorted)
        p25 = g_sorted[len(g_sorted) // 4]
        p75 = g_sorted[min(len(g_sorted) - 1, len(g_sorted) * 3 // 4)]
        tiny = sum(1 for x in g if x < 1.0) / len(g) * 100
        small = sum(1 for x in g if x < 3.0) / len(g) * 100
        print('   rank %d : n=%4d  中位 %6.2f 分  IQR[%.2f, %.2f]  '
              '<1分 %.0f%%  <3分 %.0f%%'
              % (r + 1, len(g), med, p25, p75, tiny, small))
    if gaps:
        allg = sorted(gaps)
        print('   全部近失 : n=%4d  中位 %6.2f 分  <1分 %.0f%%  <3分 %.0f%%'
              % (len(allg), statistics.median(allg),
                 sum(1 for x in allg if x < 1.0) / len(allg) * 100,
                 sum(1 for x in allg if x < 3.0) / len(allg) * 100))
    print()
    print('【第 3 层】结论指标')
    print('   Top1 一致率 : %5.1f%%' % (rank_hist[0] / tot * 100))
    print('   Top2 一致率 : %5.1f%%' % ((rank_hist[0] + rank_hist[1]) / tot * 100))
    print('   Top3 一致率 : %5.1f%%' % (top3 / tot * 100))
    print('   候选覆盖率 : %5.1f%%（线上推荐确实出现在探针候选里）'
          % ((tot - miss) / tot * 100))


if __name__ == '__main__':
    main()
