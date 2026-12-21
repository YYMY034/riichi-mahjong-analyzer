# -*- coding: utf-8 -*-
"""贝叶斯 v2：形状槽模型 —— 离线评估（AUC 口径，不受并列假象影响）。

为什么要重写 v1：v1 有 3 个建模错误，实测都留下了痕迹。
  E1 筋折减乘在**整个**先验上 ⇒ 连嵌张/双碰/单骑一起折了。
     但筋的数学来源是"他不会拆一个完整顺子" ⇒ 只该折**两面**。
  E2 可用张数用 n/4 全局乘 ⇒ 把顺子等待也折了。
     顺子等待**不需要他持有 X**，X 剩几张只影响双碰/单骑。
  E3 没有按形状分解 ⇒ 两面(2 种接法)/嵌张(1)/边张(1)/双碰/单骑混成一个数。

v2 的公式（每个候选待牌 X，花色 s、数值 v）：
    P(wait X) ∝ Σ_shape  w_shape
      w_ry_left  = a(v-2)·a(v-1) × suji(v-3)     # 形状 (v-2,v-1) 等 v-3 / v
      w_ry_right = a(v+1)·a(v+2) × suji(v+3)     # 形状 (v+1,v+2) 等 v / v+3
      w_kanchan  = a(v-1)·a(v+1)                 # 形状 (v-1,v+1) 等 v
      w_shanpon  = C(a(v),2)                     # 他持 2 张 X
      w_tanki    = a(v)                          # 他持 1 张 X 作雀头
    a(k) = 该牌剩余张数 / 4（顺子形状要求两侧都还有牌可拿）
    suji(d) = 0.30 if 他牌河里有 d else 1.0      # 只作用于两面
字牌只剩 w_shanpon / w_tanki（顺子接不上）；三麻 2~8 万 a=0 自动消失。
"""

import collections
import glob
import importlib.util
import math
import os
import random
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

import replay_danger_calibration as H  # noqa: E402

MOD, GUI, MahjongTile = H.MOD, H.GUI, H.MahjongTile
SUITS = ('man', 'pin', 'sou')
ALL = [(s, v) for s in SUITS for v in range(1, 10)] + \
      [('honor', v) for v in range(1, 8)]

# 形状权重：真实立直手里两面最常见，嵌张次之，双碰/单骑较少
W_RY = 1.00
W_KANCHAN = 0.45
W_PENCHAN = 0.55      # 边张其实比嵌张差，但成形状不算罕见
W_SHANPON = 0.55
W_TANKI = 0.22
SUJI_DISCOUNT = 0.30


def remaining_counts(g, my_pos):
    rem = {k: 4 for k in ALL}
    if getattr(g, 'is_sanma', False):
        for v in range(2, 9):
            rem[('man', v)] = 0
    seen = collections.Counter()
    for pos, ds in (g.public_discards or {}).items():
        for t in ds:
            seen[(t.suit, t.value if t.value else 5)] += 1
    for pos, ms in (g.player_melds or {}).items():
        for m in ms:
            for t in m.get('tiles', []):
                seen[(t.suit, t.value if t.value else 5)] += 1
    for t in (getattr(g, 'current_dora_indicators', None) or []):
        seen[(t.suit, t.value if t.value else 5)] += 1
    for t in (g.player_hands.get(my_pos, []) or []):
        seen[(t.suit, t.value if t.value else 5)] += 1
    for k, c in seen.items():
        if k in rem:
            rem[k] = max(0, rem[k] - c)
    return rem


def _a(rem, s, v):
    """a(k) = 剩余/4；越界返回 0。"""
    if v < 1 or v > 9:
        return 0.0
    return rem.get((s, v), 0) / 4.0


def bayes_v2(g, prof, my_pos, return_rem=False):
    """返回 {kind: P(wait)}（已归一化）。纯静态、34 次算术，无采样。"""
    rem = remaining_counts(g, my_pos)
    disc = prof.get('discards', []) or []
    pond = collections.defaultdict(set)
    for t in disc:
        pond[t.suit].add(t.value if t.value else 5)

    def suji(s, d):
        return SUJI_DISCOUNT if d in pond.get(s, ()) else 1.0

    raw = {}
    for k in ALL:
        s, v = k
        if rem.get(k, 0) <= 0:
            raw[k] = 0.0
            continue
        if s == 'honor':
            n = rem[k]
            raw[k] = W_SHANPON * (n * (n - 1) / 2.0 / 6.0) + W_TANKI * (n / 4.0)
            continue
        w = 0.0
        # 两面：形状 (v-2,v-1) 与 (v+1,v+2)
        av2, av1 = _a(rem, s, v - 2), _a(rem, s, v - 1)
        if av2 > 0 and av1 > 0:
            w += W_RY * av2 * av1 * suji(s, v - 3)
        avp1, avp2 = _a(rem, s, v + 1), _a(rem, s, v + 2)
        if avp1 > 0 and avp2 > 0:
            w += W_RY * avp1 * avp2 * suji(s, v + 3)
        # 边张：123 等 3 / 789 等 7（形状 (1,2) 与 (8,9) 只有一种接法）
        if v == 3:
            a1, a2 = _a(rem, s, 1), _a(rem, s, 2)
            if a1 > 0 and a2 > 0:
                w += W_PENCHAN * a1 * a2 * suji(s, 4) * 0.5
        if v == 7:
            a8, a9 = _a(rem, s, 8), _a(rem, s, 9)
            if a8 > 0 and a9 > 0:
                w += W_PENCHAN * a8 * a9 * suji(s, 4) * 0.5
        # 嵌张：形状 (v-1,v+1)
        am1, ap1 = _a(rem, s, v - 1), _a(rem, s, v + 1)
        if am1 > 0 and ap1 > 0:
            w += W_KANCHAN * am1 * ap1
        # 双碰 / 单骑：需要他**持有** X
        n = rem[k]
        w += W_SHANPON * (n * (n - 1) / 2.0 / 6.0)
        w += W_TANKI * (n / 4.0)
        raw[k] = w
    tot = sum(raw.values())
    post = ({k: v / tot for k, v in raw.items()} if tot > 0
            else {k: 0.0 for k in ALL})
    return (post, rem) if return_rem else post


def auc_of(scores, kind):
    """单事件 AUC：这张牌比多少比例的其它牌更危险（并列算半）。"""
    if kind not in scores:
        return None
    s = scores[kind]
    lo = tie = 0
    for k2, v in scores.items():
        if k2 == kind:
            continue
        if v > s:
            pass
        elif v < s:
            lo += 1
        else:
            tie += 1
    n = lo + tie + (0 if kind in scores else 0)
    other = len(scores) - 1
    if other <= 0:
        return None
    return (lo + 0.5 * tie) / float(other)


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
                out.append((snap, rd.pos_of(wa), o['tile']))
    return out


def main():
    ev = collect()
    print('立直家荣和事件 %d' % len(ev))
    if not ev:
        return

    arms = collections.defaultdict(list)
    for snap, wpos, wt in ev:
        wk = (wt.suit, wt.value if wt.value else 5)
        try:
            g = H.build_engine(snap)
            my_pos = g.turn_manager.get_my_position()
            prof = g._read_opponent_profile(wpos)
        except Exception:
            continue
        # 1) 旧启发（降级路径现状）
        try:
            kc = g._get_known_used_counter(my_pos)
            heu = {(t.suit, t.value if t.value else 5):
                   g._danger_against(t, prof, kc, use_mc=False)
                   for t in H._all_kinds(g)}
            a = auc_of(heu, wk)
            if a is not None:
                arms['旧启发(降级现状)'].append(a)
        except Exception:
            pass
        # 2) MC
        try:
            g2 = H.build_engine(snap)
            g2._mc_get_tables(force=True)
            kc2 = g2._get_known_used_counter(my_pos)
            prof2 = g2._read_opponent_profile(wpos)
            mc = {(t.suit, t.value if t.value else 5):
                  g2._danger_against(t, prof2, kc2)
                  for t in H._all_kinds(g2)}
            a = auc_of(mc, wk)
            if a is not None:
                arms['MC(现状主力)'].append(a)
        except Exception:
            pass
        # 3) 贝叶斯 v2
        try:
            post = bayes_v2(g, prof, my_pos)
            a = auc_of(post, wk)
            if a is not None:
                arms['贝叶斯v2'].append(a)
        except Exception:
            pass
        # 4) 混合：MC 先验 × 贝叶斯(只取筋/壁似然) —— 用秩次近似混合
        try:
            g3 = H.build_engine(snap)
            g3._mc_get_tables(force=True)
            tab = (g3._mc_cache.get('tables') or {}).get(wpos) or {}
            pron = tab.get('p_ron') or {}
            if pron:
                post2 = bayes_v2(g3, g3._read_opponent_profile(wpos), my_pos)
                hyb = {}
                for k in ALL:
                    pm = pron.get(k, 0.0)
                    pb = post2.get(k, 0.0)
                    hyb[k] = (pm ** 0.5) * (pb ** 0.5) if pm > 0 else 0.0
                a = auc_of(hyb, wk)
                if a is not None:
                    arms['MC×贝叶斯(几何)'].append(a)
        except Exception:
            pass

    print()
    print('%-20s %5s %8s %s' % ('口径', 'n', 'AUC', '95%CI(自举)'))
    for name in ('旧启发(降级现状)', '贝叶斯v2', 'MC(现状主力)', 'MC×贝叶斯(几何)'):
        xs = arms.get(name) or []
        if not xs:
            print('%-20s 无样本' % name)
            continue
        m = sum(xs) / len(xs)
        rnd = random.Random(42)
        bs = []
        for _ in range(2000):
            s = [xs[rnd.randrange(len(xs))] for _ in xs]
            bs.append(sum(s) / len(s))
        bs.sort()
        lo, hi = bs[int(0.025 * len(bs))], bs[int(0.975 * len(bs))]
        print('%-20s %5d %8.3f  %.3f ~ %.3f'
              % (name, len(xs), m, lo, hi))
    print('\n(AUC 0.5 = 随机猜；1.0 = 完美)')


if __name__ == '__main__':
    main()
