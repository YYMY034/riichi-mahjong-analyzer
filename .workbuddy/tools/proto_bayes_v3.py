# -*- coding: utf-8 -*-
"""贝叶斯 v3：按**形状类**分解的混合模型（正确版）。

v2 的三个建模错误，全部修掉：
  E1 【双重计数】v=3 时形状 (1,2) 被当成"两面"再用 suji(v-3)=suji(0) 算一次，
     同时又在"边张"分支加一次 ⇒ 3 的权重虚高。v=7 同理（(8,9) 等 7）。
  E2 【筋折错了对象】筋的数学来源是"他不可能拆一个**完整两面**"（因为若持有
     该形状，那个待牌他早该自摸）。嵌张/双碰/单骑**不受筋影响** —— v2 把
     折减乘在整个先验上，等于替他把嵌张也排除了，过度自信。
  E3 【尺度不可比】把 a(·)·a(·)（两面，量级 ~0.25）、C(n,2)/6（双碰，量级
     可到 1.0）、n/4（单骑）直接相加 —— 三类尺度不同，谁量纲大谁赢，
     不是谁概率大谁赢。

v3 改成**两层混合模型**，数学上干净、量纲天然一致：

      P(待牌 = v)  =  Σ_cls  P(cls) · P(v | cls)

  · P(cls)  = 立直手的听牌形先验（两面/嵌张/边张/双碰/单骑的经验占比）
  · P(v|cls) = 该形状类下"待牌恰好是 v"的相对权重，**类内归一化**
  这样每一类先自己成为一个 34 点上的概率分布，再按 P(cls) 混合 ——
  不存在尺度打架，也不会跨类重复计数。

各形状类的枚举（这里正是 v2 漏掉的地方）：
  两面：形状 (x,x+1)，x=2..7，待牌 = x-1 与 x+2，两边都合法才算两面
  边张：形状 (1,2) 只等 3；形状 (8,9) 只等 7        ← x=1 与 x=8
  嵌张：形状 (y,y+2)，y=1..7，待牌 = y+1
  双碰：他持 v 两张，等第 3 张
  单骑：他持 v 一张作雀头，等第 2 张

筋（suji）的正确作用点：**只杀两面/边张形状**。
  若他牌河里出现过该形状的任一待牌 ⇒ 他不可能持有该形状
  （否则那张牌他可以自摸，不会打出）—— 这是硬约束，不是折减。
"""

import collections
import glob
import math
import os
import random
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

import replay_danger_calibration as H  # noqa: E402
import proto_bayes_v2 as V2  # noqa: E402  (复用 remaining_counts)

MOD, GUI, MahjongTile = H.MOD, H.GUI, H.MahjongTile
SUITS = ('man', 'pin', 'sou')
ALL = [(s, v) for s in SUITS for v in range(1, 10)] + \
      [('honor', v) for v in range(1, 8)]

# 立直手听牌形经验占比（日麻统计量级；两面压倒性多数）
SHAPE_PRIOR = {
    'ryanmen': 0.55,
    'kanchan': 0.20,
    'penchan': 0.05,
    'shanpon': 0.15,
    'tanki': 0.05,
}


def _avail(rem, s, v):
    if v < 1 or v > 9:
        return 0.0
    return rem.get((s, v), 0) / 4.0


def _suit_dist(s, rem, pond_vals):
    """单花色内，5 种形状类各自的 {v: 权重}（未归一）。"""
    out = {c: collections.defaultdict(float) for c in SHAPE_PRIOR}
    a = lambda v: _avail(rem, s, v)
    has = lambda v: (v in pond_vals)

    # ---- 顺子系：形状必须两侧都有余牌，且待牌不在他牌河（硬约束）----
    for x in range(1, 9):                     # 形状 (x, x+1)
        av = a(x) * a(x + 1)
        if av <= 0:
            continue
        waits = []
        if x - 1 >= 1:
            waits.append(x - 1)
        if x + 2 <= 9:
            waits.append(x + 2)
        if any(has(w) for w in waits):
            continue                          # 他能自摸却打了 ⇒ 不持有该形状
        cls = 'ryanmen' if (x >= 2 and x <= 7) else 'penchan'
        for w in waits:
            out[cls][w] += av

    # ---- 嵌张：(y, y+2) 等 y+1。**不受筋影响**（筋的论证前提是两面）----
    for y in range(1, 8):
        av = a(y) * a(y + 2)
        if av <= 0:
            continue
        w = y + 1
        if has(w):
            continue
        out['kanchan'][w] += av

    # ---- 双碰/单骑：不涉及顺子，只看剩余张数够不够他持有 ----
    for v in range(1, 10):
        n = rem.get((s, v), 0)
        if n >= 2:                            # 他要持 2 张，场上至少得剩 2 张
            out['shanpon'][v] += n * (n - 1) / 2.0
        if n >= 2:                            # 持 1 等 1，场上也至少要剩 2 张
            out['tanki'][v] += float(n)
    return out


def _honor_dist(rem, pond_vals):
    """字牌：只能双碰/单骑。"""
    out = {c: collections.defaultdict(float) for c in SHAPE_PRIOR}
    for v in range(1, 8):
        n = rem.get(('honor', v), 0)
        k = ('honor', v)
        if k in pond_vals:
            continue
        if n >= 2:
            out['shanpon'][v] += n * (n - 1) / 2.0
            out['tanki'][v] += float(n)
    return out


def bayes_v3(g, prof, my_pos, detail=False):
    """返回 {kind: P(他听这张)}，Σ=1。纯静态、无采样。

    detail=True 时额外返回各类形状的归一化混合权重与每类分布，
    供 UI 显示"他大概率是两面还是双碰"。
    """
    rem = V2.remaining_counts(g, my_pos)
    disc = prof.get('discards', []) or []
    pond_vals = set()
    for t in disc:
        pond_vals.add((t.suit, t.value if t.value else 5))

    per_cls = {c: collections.defaultdict(float) for c in SHAPE_PRIOR}
    for s in SUITS:
        pv = {v for (ss, v) in pond_vals if ss == s}
        d = _suit_dist(s, rem, pv)
        for c in SHAPE_PRIOR:
            for v, w in d[c].items():
                per_cls[c][(s, v)] += w
    hd = _honor_dist(rem, pond_vals)
    for c in SHAPE_PRIOR:
        for v, w in hd[c].items():
            per_cls[c][('honor', v)] += w

    post = collections.defaultdict(float)
    cls_mass = {}
    for c, wts in per_cls.items():
        tot = sum(wts.values())
        if tot <= 0:
            cls_mass[c] = 0.0
            continue
        cls_mass[c] = SHAPE_PRIOR[c]
        for k, w in wts.items():
            post[k] += SHAPE_PRIOR[c] * w / tot
    # 若某类全空（极端牌谱），按剩余类的权重重新归一 P(cls)
    used = sum(cls_mass.values())
    if used <= 0:
        return ({k: 0.0 for k in ALL}, {}) if detail else {k: 0.0 for k in ALL}
    scale = 1.0 / used
    post = {k: v * scale for k, v in post.items()}
    full = {k: post.get(k, 0.0) for k in ALL}
    tot = sum(full.values())
    if tot > 0:
        full = {k: v / tot for k, v in full.items()}
    if detail:
        return full, {c: (m / used if used else 0.0)
                      for c, m in cls_mass.items()}
    return full


# ---------------------------------------------------------------- 评估
def auc_of(scores, kind):
    if kind not in scores:
        return None
    s = scores[kind]
    lo = tie = 0
    for k2, v in scores.items():
        if k2 == kind:
            continue
        if v < s:
            lo += 1
        elif abs(v - s) < 1e-15:
            tie += 1
    other = len(scores) - 1
    return (lo + 0.5 * tie) / float(other) if other > 0 else None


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


def ci(xs, seed=42, n=2000):
    rnd = random.Random(seed)
    bs = []
    for _ in range(n):
        s = [xs[rnd.randrange(len(xs))] for _ in xs]
        bs.append(sum(s) / len(s))
    bs.sort()
    return bs[int(0.025 * len(bs))], bs[int(0.975 * len(bs))]


def main():
    ev = collect()
    print('立直家荣和事件 %d' % len(ev))
    if not ev:
        return
    arms = collections.defaultdict(list)
    cls_acc = collections.Counter()
    for snap, wpos, wt in ev:
        wk = (wt.suit, wt.value if wt.value else 5)
        try:
            g = H.build_engine(snap)
            my_pos = g.turn_manager.get_my_position()
            prof = g._read_opponent_profile(wpos)
        except Exception:
            continue
        try:
            post, cm = bayes_v3(g, prof, my_pos, detail=True)
            a = auc_of(post, wk)
            if a is not None:
                arms['贝叶斯v3'].append(a)
            for c, m in cm.items():
                cls_acc[c] += m
        except Exception as e:
            print('  bayes err', e)
        # 旧启发
        try:
            kc = g._get_known_used_counter(my_pos)
            heu = {(t.suit, t.value if t.value else 5):
                   g._danger_against(t, prof, kc, use_mc=False)
                   for t in H._all_tiles_kinds(g)} if hasattr(H, '_all_tiles_kinds') \
                else {(t.suit, t.value if t.value else 5):
                      g._danger_against(t, prof, kc, use_mc=False)
                      for t in H._all_kinds(g)}
            a = auc_of(heu, wk)
            if a is not None:
                arms['旧启发(降级现状)'].append(a)
        except Exception:
            pass
        # MC
        try:
            g2 = H.build_engine(snap)
            g2._mc_get_tables(force=True)
            kc2 = g2._get_known_used_counter(my_pos)
            prof2 = g2._read_opponent_profile(wpos)
            mc = {(t.suit, t.value if t.value else 5):
                  g2._danger_against(t, prof2, kc2) for t in H._all_kinds(g2)}
            a = auc_of(mc, wk)
            if a is not None:
                arms['MC(现状主力)'].append(a)
        except Exception:
            pass

    print()
    print('%-20s %5s %8s %s' % ('口径', 'n', 'AUC', '95%CI'))
    for name in ('旧启发(降级现状)', '贝叶斯v3', 'MC(现状主力)'):
        xs = arms.get(name) or []
        if not xs:
            print('%-20s 无样本' % name)
            continue
        lo, hi = ci(xs)
        print('%-20s %5d %8.3f  %.3f ~ %.3f'
              % (name, len(xs), sum(xs) / len(xs), lo, hi))
    tot = sum(cls_acc.values())
    if tot:
        print('\n形状类混合权重（实测平均，理论先验对比）:')
        for c in ('ryanmen', 'kanchan', 'penchan', 'shanpon', 'tanki'):
            print('   %-8s 实测 %5.1f%%   先验 %5.1f%%'
                  % (c, 100 * cls_acc[c] / tot, 100 * SHAPE_PRIOR[c]))


if __name__ == '__main__':
    main()
