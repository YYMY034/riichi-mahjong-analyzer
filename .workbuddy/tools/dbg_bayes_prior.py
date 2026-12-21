# -*- coding: utf-8 -*-
"""贝叶斯先验诊断：我的 shape_prior 到底错在哪。

只跑诊断，不改源码。要回答三件事：
  D1 立直家实际和的牌，经验分布长什么样（花色/数值分桶）—— 我猜它偏字牌/端牌
  D2 纯先验 / 先验×筋 / 先验×筋×壁 各自的名次（逐层拆开看是谁在拖后腿）
  D3 旧启发的名次（这是贝叶斯要打败的真正对手：无 MC 缓存时的降级路径）
"""

import collections
import importlib.util
import math
import os
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

import replay_danger_calibration as H  # noqa: E402
import proto_bayes_riichi as P  # noqa: E402

MOD, GUI, MahjongTile = P.MOD, P.GUI, P.MahjongTile
ALL = P.ALL


def collect():
    """返回 [(snap, wpos, my_pos, winner_abs, win_kind), ...]"""
    import glob
    out = []
    files = sorted(glob.glob(os.path.join(ROOT, 'logs', 'replay_202610*.json')))
    for f in files:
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
                out.append((snap, rd.pos_of(wa), wa, o['tile']))
    return out


def rank_of(scores, kind):
    s = scores.get(kind, 0.0)
    return 1 + sum(1 for v in scores.values() if v > s)


def main():
    ev = collect()
    print('立直家荣和事件 %d' % len(ev))

    # ---------------- D1 经验分布 ----------------
    bucket = collections.Counter()
    honor_cn = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}
    detail = collections.Counter()
    for snap, wpos, wa, wt in ev:
        k = (wt.suit, wt.value if wt.value else 5)
        if wt.suit == 'honor':
            bucket['字牌'] += 1
            detail[honor_cn.get(k[1], '?')] += 1
        elif k[1] in (1, 9):
            bucket['幺九'] += 1
            detail['%d%s' % (k[1], {'man': '万', 'pin': '筒', 'sou': '条'}[wt.suit])] += 1
        elif k[1] in (2, 8):
            bucket['2/8'] += 1
            detail['%d%s' % (k[1], {'man': '万', 'pin': '筒', 'sou': '条'}[wt.suit])] += 1
        else:
            bucket['中张3-7'] += 1
            detail['%d%s' % (k[1], {'man': '万', 'pin': '筒', 'sou': '条'}[wt.suit])] += 1
    n = len(ev)
    print('\n[D1] 立直家实际和的牌 经验分布')
    for b in ('中张3-7', '2/8', '幺九', '字牌'):
        # 基线：该桶占 34 种里的比例（且不考虑只剩张数）
        base = {'中张3-7': 15, '2/8': 6, '幺九': 6, '字牌': 7}[b] / 34.0
        print('   %-8s %2d 张 = %5.1f%%   (牌种占比 %4.1f%% ⇒ 相对 %4.1f×)'
              % (b, bucket[b], 100.0 * bucket[b] / n, 100 * base,
                 (bucket[b] / n) / base if base else 0))
    print('   明细:', ' '.join('%s×%d' % (k, v) for k, v in detail.most_common()))

    # ---------------- D2 逐层拆解 ----------------
    layers = {
        '纯先验': lambda k, rem, prof: P.shape_prior(k, rem),
        '先验×筋': lambda k, rem, prof: P.shape_prior(k, rem) * P.suji_factor(k, prof),
        '先验×壁': lambda k, rem, prof: P.shape_prior(k, rem) * P.wall_factor(k, rem),
        '全式': lambda k, rem, prof: (P.shape_prior(k, rem) * P.suji_factor(k, prof)
                                    * P.wall_factor(k, rem)),
    }
    print('\n[D2] 逐层拆解（34 种归一化后的名次）')
    res = {name: [] for name in layers}
    res['旧启发'] = []
    for snap, wpos, wa, wt in ev:
        try:
            g = H.build_engine(snap)
            my_pos = g.turn_manager.get_my_position()
            prof = g._read_opponent_profile(wpos)
            rem = P.remaining_counts(g, my_pos)
        except Exception:
            continue
        wk = (wt.suit, wt.value if wt.value else 5)
        for name, fn in layers.items():
            raw = {k: max(0.0, fn(k, rem, prof)) for k in ALL}
            tot = sum(raw.values())
            if tot <= 0:
                continue
            sc = {k: v / tot for k, v in raw.items()}
            res[name].append(rank_of(sc, wk))
        # 旧启发（无 MC）
        try:
            g2 = H.build_engine(snap)
            kc = g2._get_known_used_counter(my_pos)
            prof2 = g2._read_opponent_profile(wpos)
            heu = {}
            for t in H._all_kinds(g2):
                heu[(t.suit, t.value if t.value else 5)] = g2._danger_against(
                    t, prof2, kc, use_mc=False)
            res['旧启发'].append(rank_of(heu, wk))
        except Exception:
            pass

    for name in list(layers) + ['旧启发']:
        rs = res[name]
        if not rs:
            print('   %-8s 无样本' % name)
            continue
        m = len(rs)
        line = '   %-8s n=%d  平均名次 %5.2f' % (name, m, sum(rs) / m)
        for k in (1, 3, 5):
            line += '  Top%d %5.1f%%' % (k, 100.0 * sum(1 for r in rs if r <= k) / m)
        print(line)
    print('   (随机基线: 平均 17.5, Top1 2.9%, Top3 8.8%, Top5 14.7%)')


if __name__ == '__main__':
    main()
