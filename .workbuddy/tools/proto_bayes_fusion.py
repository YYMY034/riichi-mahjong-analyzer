# -*- coding: utf-8 -*-
"""贝叶斯 × MC 的正确融合：重要性重加权（不是拍脑袋的几何平均）。

数学依据 —— MC 采样的 proposal 是**错的**：
  `_mc_construct_tenpai_hand` 的做法是"随机凑一个完整和牌形，再随机拆掉
  一张"。这等于假设**所有听牌形等概率**。但真实立直手的听牌形是
  两面 55% / 嵌张 20% / 边张 5% / 双碰 15% / 单骑 5%。
  ⇒ MC 的 p_ron 是对"均匀形状先验下的后验"的估计，不是真实后验。

重要性采样（importance sampling）的标准修正：
      P_true(X)  ∝  P_MC(X) · w(X)
      w(X) = P_true_shape(X) / P_uniform_shape(X)

其中两个因子都能用同一个贝叶斯引擎算出来，只是换 P(cls)：
  · P_true_shape(X)    = bayes(SHAPE_PRIOR)
  · P_uniform_shape(X) = bayes(所有 cls 权重相等)

这样 w(X) 只校正"形状偏好"，不动 MC 已经学到的"牌河/枚数约束"。
验证脚本同时测：
  A 纯 MC（现状）
  B 纯贝叶斯真先验
  C MC × 重要性权重  ← 本文的主角
  D MC × 贝叶斯 几何平均（v2 里那个拍脑袋版，做对照）
  E 纯贝叶斯但形状均匀（= 理论上的 MC 极限，用来看 MC 采样噪声有多大）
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


def bayes_with(g, prof, my_pos, prior):
    """用指定形状先验跑同一条公式（只改 P(cls)，公式本体不变）。"""
    old = dict(B3.SHAPE_PRIOR)
    try:
        B3.SHAPE_PRIOR.clear()
        B3.SHAPE_PRIOR.update(prior)
        return B3.bayes_v3(g, prof, my_pos)
    finally:
        B3.SHAPE_PRIOR.clear()
        B3.SHAPE_PRIOR.update(old)


UNIFORM = {c: 1.0 for c in B3.SHAPE_PRIOR}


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


def topk(sc, kind, k):
    s = sc.get(kind)
    if s is None:
        return None
    return 1 + sum(1 for v in sc.values() if v > s)


def auc(sc, kind):
    s = sc.get(kind)
    if s is None:
        return None
    lo = tie = 0
    for k2, v in sc.items():
        if k2 == kind:
            continue
        if v < s:
            lo += 1
        elif abs(v - s) < 1e-15:
            tie += 1
    o = len(sc) - 1
    return (lo + 0.5 * tie) / float(o) if o > 0 else None


def ci(xs, seed=7, n=3000):
    if not xs:
        return (0.0, 0.0)
    rnd = random.Random(seed)
    b = []
    for _ in range(n):
        s = [xs[rnd.randrange(len(xs))] for _ in xs]
        b.append(sum(s) / len(s))
    b.sort()
    return b[int(0.025 * len(b))], b[int(0.975 * len(b))]


def main():
    ev = collect()
    print('立直家荣和事件 %d' % len(ev))
    arms = collections.defaultdict(lambda: {'rank': [], 'auc': []})
    pair = []       # (rank_mc, rank_hyb) 供配对符号检验

    for snap, wpos, wk in ev:
        try:
            g = H.build_engine(snap)
            my_pos = g.turn_manager.get_my_position()
            kc = g._get_known_used_counter(my_pos)
            prof = g._read_opponent_profile(wpos)
        except Exception:
            continue
        # MC（现状）
        try:
            g2 = H.build_engine(snap)
            g2._mc_get_tables(force=True)
            tab = (g2._mc_cache or {}).get('tables') or {}
            t0 = tab.get(wpos) or {}
            pron = t0.get('p_ron') or {}
            if not pron:
                continue
            mc = {k: pron.get(k, 0.0) for k in ALL}
            # 用 danger 口径（含 _mc_bias 与量化）以便与实盘档位对齐
            kc2 = g2._get_known_used_counter(my_pos)
            prof2 = g2._read_opponent_profile(wpos)
            mc_d = {(t.suit, t.value if t.value else 5):
                    g2._danger_against(t, prof2, kc2) for t in H._all_kinds(g2)}
        except Exception:
            continue
        arms['A 纯MC(现状)']['rank'].append(topk(mc_d, wk, 5))
        arms['A 纯MC(现状)']['auc'].append(auc(mc_d, wk))

        # 贝叶斯真先验 / 均匀先验
        try:
            bt, _ = B3.bayes_v3(g, prof, my_pos, detail=True)
            bu = bayes_with(g, prof, my_pos, UNIFORM)
        except Exception:
            continue
        arms['B 纯贝叶斯']['rank'].append(topk(bt, wk, 5))
        arms['B 纯贝叶斯']['auc'].append(auc(bt, wk))

        # 重要性权重 w = bt/bu（bu 是 MC 的隐含 proposal）
        try:
            w = {}
            for k in ALL:
                u = bu.get(k, 0.0)
                w[k] = (bt.get(k, 0.0) / u) if u > 1e-12 else 1.0
            hyb = {k: mc[k] * w[k] for k in ALL}      # 概率口径
            s = sum(hyb.values())
            hyb = {k: v / s for k, v in hyb.items()} if s > 0 else hyb
            hyb_d = {k: (min(0.32, hyb.get(k, 0) * GUI._mc_bias(
                MahjongTile(k[0], k[1]))) * 33.0) for k in ALL}
            hyb_r = {k: int(round(v)) for k, v in hyb_d.items()}
            arms['C MC×重要性权重']['rank'].append(topk(hyb_r, wk, 5))
            arms['C MC×重要性权重']['auc'].append(auc(hyb_r, wk))
            # 连续口径（不量化）看量化损失多少
            arms['C2 同上但不量化']['rank'].append(topk(hyb_d, wk, 5))
            arms['C2 同上但不量化']['auc'].append(auc(hyb_d, wk))
            pair.append((topk(mc_d, wk, 5), topk(hyb_r, wk, 5)))
        except Exception as e:
            print('  hyb err', e)

        # 对照：几何平均（v2 的拍脑袋版）
        try:
            geo = {k: (mc[k] ** 0.5) * (bt.get(k, 0) ** 0.5) if mc[k] > 0 else 0.0
                   for k in ALL}
            arms['D MC×贝叶斯(几何)']['rank'].append(topk(geo, wk, 5))
            arms['D MC×贝叶斯(几何)']['auc'].append(auc(geo, wk))
        except Exception:
            pass
        # 理论 MC 极限：均匀形状的纯贝叶斯
        arms['E 均匀形状贝叶斯']['rank'].append(topk(bu, wk, 5))
        arms['E 均匀形状贝叶斯']['auc'].append(auc(bu, wk))

    print()
    hdr = '%-22s %4s %8s %8s %7s %7s  %s'
    print(hdr % ('口径', 'n', 'Top1', 'Top5', 'AUC', 'CI', ''))
    order = ['A 纯MC(现状)', 'B 纯贝叶斯', 'C MC×重要性权重',
             'C2 同上但不量化', 'D MC×贝叶斯(几何)', 'E 均匀形状贝叶斯']
    for name in order:
        d = arms.get(name)
        if not d or not d['rank']:
            print('%-22s 无样本' % name)
            continue
        rs, au = d['rank'], [x for x in d['auc'] if x is not None]
        n = len(rs)
        lo, hi = ci(au)
        print(hdr % (name, n,
                     '%.1f%%' % (100.0 * sum(1 for x in rs if x <= 1) / n),
                     '%.1f%%' % (100.0 * sum(1 for x in rs if x <= 5) / n),
                     '%.3f' % (sum(au) / len(au)),
                     '%.2f-%.2f' % (lo, hi), ''))
    print('   随机: Top1 2.9%  Top5 14.7%  AUC 0.5')

    # 配对符号检验：C 相对 A 的 Top5 是否真的改善
    if pair:
        better = sum(1 for a, b in pair if b < a)
        worse = sum(1 for a, b in pair if b > a)
        same = sum(1 for a, b in pair if b == a)
        n = better + worse
        p = 0.5
        if n:
            # 双尾二项检验
            from math import comb
            k = min(better, worse)
            p = 2.0 * sum(comb(n, i) for i in range(k + 1)) / (2.0 ** n)
            p = min(1.0, p)
        print('\n[配对] C vs A 名次: 更好 %d / 更差 %d / 相同 %d  符号检验 p=%.3f'
              % (better, worse, same, p))


if __name__ == '__main__':
    main()
