# -*- coding: utf-8 -*-
"""上线前的三项体检：先验灵敏度 / 量纲一致性 / 耗时。

为什么要做（都是前面几步暴露出来的真实风险）：

  S1 【先验灵敏度】E（均匀先验）AUC 0.775 略高于 B（经验先验）0.760，
     但我只有 48 个样本。若换几个合理先验 AUC 就乱跳 ⇒ 说明是在拟合噪声，
     不该拿它当"最优先验"来卖；若各先验都稳定在同一区间 ⇒ 结论稳健，
     就用文献里最有依据的那组（两面 55%）。
  S2 【量纲一致性】这是**上线硬门槛**：贝叶斯要把 0~10 危险度塞进现有
     UI/阈值体系（读牌区阈值 3~6、noyaku 守门、r56.71 极端档 9）。
     若贝叶斯整体给 3、MC 给 6，同一屏两套口径立刻错乱。
     所以必须在**同一批快照**上比两者的分布（均值/分位/相关）。
  S3 【耗时】用户要"速算"。MC 实测 0.56~0.69s，贝叶斯必须 < 1ms 才有意义。
"""

import collections
import glob
import os
import random
import sys
import time

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

import replay_danger_calibration as H  # noqa: E402
import proto_bayes_v3 as B3  # noqa: E402

MOD, GUI, MahjongTile = H.MOD, H.GUI, H.MahjongTile
ALL = B3.ALL

PRIORS = {
    'P1 文献值(两面55)': {'ryanmen': 0.55, 'kanchan': 0.20, 'penchan': 0.05,
                          'shanpon': 0.15, 'tanki': 0.05},
    'P2 均匀': {'ryanmen': 1.0, 'kanchan': 1.0, 'penchan': 1.0,
                'shanpon': 1.0, 'tanki': 1.0},
    'P3 两面70': {'ryanmen': 0.70, 'kanchan': 0.15, 'penchan': 0.05,
                  'shanpon': 0.08, 'tanki': 0.02},
    'P4 两面40': {'ryanmen': 0.40, 'kanchan': 0.22, 'penchan': 0.06,
                  'shanpon': 0.24, 'tanki': 0.08},
    'P5 双碰偏重': {'ryanmen': 0.45, 'kanchan': 0.18, 'penchan': 0.04,
                    'shanpon': 0.25, 'tanki': 0.08},
}


def bayes_with(g, prof, my_pos, prior):
    old = dict(B3.SHAPE_PRIOR)
    try:
        B3.SHAPE_PRIOR.clear()
        B3.SHAPE_PRIOR.update(prior)
        return B3.bayes_v3(g, prof, my_pos)
    finally:
        B3.SHAPE_PRIOR.clear()
        B3.SHAPE_PRIOR.update(old)


def collect_ron():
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


def collect_riichi_snaps():
    """全部含立直者的预警快照（S2 量纲用，不限于荣和事件）。"""
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, 'logs', 'replay_202610*.json'))):
        try:
            rounds = H.parse_rounds(f, want=('warn',))
        except Exception:
            continue
        for rd in rounds:
            for o in rd.obs:
                if o.get('kind') != 'warn':
                    continue
                snap = o['snap']
                r = snap.get('riichi') or set()
                if not r:
                    continue
                for wa in r:
                    out.append((snap, rd.pos_of(wa)))
    return out


def topk(sc, kind):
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


def pct(xs, q):
    if not xs:
        return 0.0
    s = sorted(xs)
    i = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return s[i]


def main():
    print('=' * 70)
    print('[S1] 先验灵敏度')
    ev = collect_ron()
    print('立直家荣和事件 %d' % len(ev))
    rows = {}
    for name, prior in PRIORS.items():
        rs, aus = [], []
        for snap, wpos, wk in ev:
            try:
                g = H.build_engine(snap)
                my_pos = g.turn_manager.get_my_position()
                prof = g._read_opponent_profile(wpos)
                sc = bayes_with(g, prof, my_pos, prior)
            except Exception:
                continue
            r = topk(sc, wk)
            a = auc(sc, wk)
            if r is None:
                continue
            rs.append(r)
            aus.append(a)
        if rs:
            rows[name] = (len(rs),
                          100.0 * sum(1 for x in rs if x <= 1) / len(rs),
                          100.0 * sum(1 for x in rs if x <= 5) / len(rs),
                          sum(aus) / len(aus))
    print('  %-18s %4s %8s %8s %7s' % ('先验', 'n', 'Top1', 'Top5', 'AUC'))
    for name, (n, t1, t5, a) in rows.items():
        print('  %-18s %4d %7.1f%% %7.1f%% %7.3f' % (name, n, t1, t5, a))
    if rows:
        av = [v[3] for v in rows.values()]
        print('  AUC 极差 %.3f（%.3f~%.3f）⇒ %s'
              % (max(av) - min(av), min(av), max(av),
                 '先验不敏感，结论稳健' if max(av) - min(av) < 0.06
                 else '先验敏感，不能宣称最优'))

    print()
    print('=' * 70)
    print('[S2] 量纲一致性（同一批立直快照，逐张牌比 34 个危险度）')
    snaps = collect_riichi_snaps()
    print('立直快照×家 = %d' % len(snaps))
    bd, md, hd = [], [], []
    corr = []
    for snap, wpos in snaps[:120]:
        try:
            g = H.build_engine(snap)
            my_pos = g.turn_manager.get_my_position()
            prof = g._read_opponent_profile(wpos)
            kc = g._get_known_used_counter(my_pos)
        except Exception:
            continue
        # 贝叶斯（按 _mc_bias 映射到同一 0~10 刻度）
        try:
            post = B3.bayes_v3(g, prof, my_pos)
            for k in ALL:
                t = MahjongTile(k[0], k[1])
                p = min(0.32, post.get(k, 0.0) * GUI._mc_bias(t))
                bd.append(max(0, min(10, int(round(p * 33.0)))))
        except Exception:
            pass
        # MC
        try:
            g2 = H.build_engine(snap)
            g2._mc_get_tables(force=True)
            prof2 = g2._read_opponent_profile(wpos)
            kc2 = g2._get_known_used_counter(my_pos)
            for t in H._all_kinds(g2):
                md.append(g2._danger_against(t, prof2, kc2))
            # 逐快照相关（贝叶斯 vs MC 的 34 点）
            post2 = B3.bayes_v3(g2, prof2, my_pos)
            a = {}
            b = {}
            for t in H._all_kinds(g2):
                k = (t.suit, t.value if t.value else 5)
                a[k] = post2.get(k, 0.0)
                b[k] = g2._danger_against(t, prof2, kc2)
            ka = sorted(a, key=lambda x: -a[x])
            kb = sorted(b, key=lambda x: -b[x])
            top5a = set(ka[:5])
            top5b = set(kb[:5])
            corr.append(len(top5a & top5b) / 5.0)
        except Exception:
            pass
        # 旧启发
        try:
            g3 = H.build_engine(snap)
            prof3 = g3._read_opponent_profile(wpos)
            for t in H._all_kinds(g3):
                hd.append(g3._danger_against(t, prof3, kc, use_mc=False))
        except Exception:
            pass

    def report(name, xs):
        if not xs:
            print('  %-10s 无样本' % name)
            return
        print('  %-10s n=%-6d 均值 %4.2f  中位 %2d  P25/P75/P90 %2d/%2d/%2d  最大 %d'
              % (name, len(xs), sum(xs) / len(xs), int(pct(xs, 0.5)),
                 int(pct(xs, 0.25)), int(pct(xs, 0.75)), int(pct(xs, 0.90)),
                 int(max(xs))))
    report('贝叶斯', bd)
    report('MC', md)
    report('旧启发', hd)
    if corr:
        print('  Top5 重合率（贝叶斯 vs MC，逐快照）：均值 %.0f%%  中位 %.0f%%'
              % (100 * sum(corr) / len(corr), 100 * pct(corr, 0.5)))

    print()
    print('=' * 70)
    print('[S3] 耗时（单次 bayes_v3，同一快照循环）')
    if snaps:
        snap, wpos = snaps[0]
        g = H.build_engine(snap)
        my_pos = g.turn_manager.get_my_position()
        prof = g._read_opponent_profile(wpos)
        B3.bayes_v3(g, prof, my_pos)          # 预热
        N = 500
        t0 = time.perf_counter()
        for _ in range(N):
            B3.bayes_v3(g, prof, my_pos)
        el = (time.perf_counter() - t0) / N
        print('  baive_v3 平均 %.3f ms/次  (MC 实测 560~690 ms ⇒ 约 %.0f 倍)'
              % (el * 1000, 0.6 / el))


if __name__ == '__main__':
    main()
