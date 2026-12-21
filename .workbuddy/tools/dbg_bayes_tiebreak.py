# -*- coding: utf-8 -*-
"""用贝叶斯给 MC 的"并列 10 分"做次级排序 —— 这是**量纲安全**的接入方式。

为什么这是对的位置：
  MC 对立直者实测 34 张里平均 **10.2 张打 10 分**（==10 占 30.1%）。
  而 `_opponent_wait_ranking_text` 是
      ranked.sort(key=lambda x: -x[0])
      top = [t for d, t in ranked[:max_tile] if d >= _thr]
  Python 排序稳定 ⇒ 并列时按 `_all_tile_kinds()` 的**枚举顺序**决胜：
  万1..万9, 筒1..筒9, 条1..条9, 东..中。
  于是"他最可能要的三张"在 MC 撞顶时就退化成"万子数值最小的三张" ——
  这不是概率，是枚举顺序。这是 MC 饱和曲线的直接后果。

  贝叶斯的接入方式：**只做同分内的次级排序**，一分都不改。
  ⇒ 所有既有阈值（3/6/8/9）、所有回归断言都不受影响；
  ⇒ 但读牌区/重罚信号的顺序变得有意义。

本脚本就是要证明"有意义"不是自我感觉：
  H1 MC 撞顶并列有多严重（每个快照 10 分张数、以及被并列遮蔽的真张）
  H2 并列内按贝叶斯重排后，Top-K 命中是否真的提高
  H3 若把贝叶斯当**主排序**（危险度原样，只用贝叶斯排同名次）——
     也就是 tie-break 的另一种实现，结果是否等价
"""

import collections
import glob
import os
import random
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

import replay_danger_calibration as H  # noqa: E402
import proto_bayes_v3 as B3  # noqa: E402

MOD, GUI, MahjongTile = H.MOD, H.GUI, H.MahjongTile
ALL = B3.ALL


def collect():
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, 'logs', 'replay_202610*.json'))):
        try:
            rounds = H.parse_rounds(f, want=('warn', 'mine', 'ron'))
        except Exception:
            continue
        for rd in rounds:
            for o in rd.obs:
                if o.get('kind') != 'ron' or o.get('is_tsumo'):
                    continue
                wa = o.get('winner')
                if wa is None or wa == rd.my_seat:
                    continue
                snap = o['snap']
                if wa not in (snap.get('riichi') or set()):
                    continue
                out.append((snap, rd.pos_of(wa),
                            (o['tile'].suit,
                             o['tile'].value if o['tile'].value else 5)))
    return out


def rank_in(key_sorted, kind):
    """kind 在已排序列表里的 1-based 名次（找不到返回 None）。"""
    for i, k in enumerate(key_sorted):
        if k == kind:
            return i + 1
    return None


def main():
    ev = collect()
    print('立直家荣和事件 %d' % len(ev))
    if not ev:
        return

    tie_sizes = []
    arms = collections.defaultdict(list)     # name -> [rank,...]
    pairs = []

    for snap, wpos, wk in ev:
        try:
            g = H.build_engine(snap)
            my_pos = g.turn_manager.get_my_position()
            prof = g._read_opponent_profile(wpos)
            kc = g._get_known_used_counter(my_pos)
        except Exception:
            continue
        # MC 危险度（现状主排序）
        try:
            g2 = H.build_engine(snap)
            g2._mc_get_tables(force=True)
            prof2 = g2._read_opponent_profile(wpos)
            kc2 = g2._get_known_used_counter(my_pos)
            danger = {}
            for t in H._all_kinds(g2):
                danger[(t.suit, t.value if t.value else 5)] = \
                    g2._danger_against(t, prof2, kc2)
        except Exception:
            continue
        if wk not in danger:
            continue
        # 贝叶斯待牌概率
        try:
            post = B3.bayes_v3(g, prof, my_pos)
        except Exception:
            post = {}

        # ---- 现状：纯按 danger，并列按枚举顺序（模拟 Python 稳定排序）----
        enum_order = {k: i for i, k in enumerate(ALL)}
        now = sorted(danger, key=lambda k: (-danger[k], enum_order[k]))
        r_now = rank_in(now, wk)
        # ---- 方案：danger 主序 + 贝叶斯次序 ----
        hyb = sorted(danger, key=lambda k: (-danger[k], -post.get(k, 0.0),
                                            enum_order[k]))
        r_hyb = rank_in(hyb, wk)
        if r_now is None or r_hyb is None:
            continue
        arms['现状(并列按枚举)'].append(r_now)
        arms['danger+贝叶斯次级'].append(r_hyb)
        pairs.append((r_now, r_hyb))

        # 并列规模
        mx = max(danger.values()) if danger else 0
        top_tie = [k for k, v in danger.items() if v == mx]
        tie_sizes.append((len(top_tie), wk in top_tie))

        # 量纲安全性：两方案的危险度序列必须完全一致
        if [danger[k] for k in now] != [danger[k] for k in hyb]:
            print('  !! 危险度序列被改动（不应发生）')

    print('\n[H1] MC 最高分并列规模')
    if tie_sizes:
        szs = [n for n, _ in tie_sizes]
        print('   最高分并列张数: 均值 %.1f  中位 %d  最大 %d'
              % (sum(szs) / len(szs), sorted(szs)[len(szs) // 2], max(szs)))
        cnt = sum(1 for _, inside in tie_sizes if inside)
        print('   实际和的那张**就在最高分并列里**的比例: %d/%d = %.1f%%'
              % (cnt, len(tie_sizes), 100.0 * cnt / len(tie_sizes)))
        print('   ⇒ 这些事件上，差别纯粹来自"并列里谁排前面"')

    print('\n[H2] Top-K 命中（同一危险度序列，只差并列次序）')
    print('   %-22s %5s %8s %8s %8s %9s'
          % ('排序口径', 'n', 'Top1', 'Top3', 'Top5', '平均名次'))
    for name in ('现状(并列按枚举)', 'danger+贝叶斯次级'):
        rs = arms[name]
        n = len(rs)
        print('   %-22s %5d %7.1f%% %7.1f%% %7.1f%% %9.2f'
              % (name, n,
                 100.0 * sum(1 for x in rs if x <= 1) / n,
                 100.0 * sum(1 for x in rs if x <= 3) / n,
                 100.0 * sum(1 for x in rs if x <= 5) / n,
                 sum(rs) / n))
    print('   (随机: Top1 2.9%  Top3 8.8%  Top5 14.7%  平均 17.5)')

    # 配对检验
    if pairs:
        better = sum(1 for a, b in pairs if b < a)
        worse = sum(1 for a, b in pairs if b > a)
        same = sum(1 for a, b in pairs if b == a)
        from math import comb
        n = better + worse
        p = 1.0
        if n:
            k = min(better, worse)
            p = min(1.0, 2.0 * sum(comb(n, i) for i in range(k + 1)) / 2.0 ** n)
        print('\n[H3] 配对符号检验: 更好 %d / 更差 %d / 相同 %d  p=%.3f %s'
              % (better, worse, same, p,
                 '（显著）' if p < 0.05 else '（不显著，样本不足或等效）'))


if __name__ == '__main__':
    main()
