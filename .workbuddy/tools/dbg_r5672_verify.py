# -*- coding: utf-8 -*-
"""源码版次级排序复测 —— 直接打 `日麻记牌器增强版.py` 里的实现。

为什么必须重测：我在修筋的语义时**大改了 `_bayes_wait_dist_core`**
（形状整组排除 + 证据修正的 cls_mass + 34 种铺满）。数学上更对了，
但"更对的数学"完全可能预测更差。不能拿旧的一次测试结果当结论。

口径：
  基线 = 只用 danger 排序，并列按枚举顺序（= r56.72 之前的行为）
  新   = danger 主序 + 贝叶斯次级
另外单独报"贝叶斯作为主排序"（不掺 MC），看它自己的区分度。
"""

import collections
import glob
import importlib.util
import os
import random
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

import replay_danger_calibration as H  # noqa: E402

SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
spec = importlib.util.spec_from_file_location('zsmj_new', SRC)
MOD = importlib.util.module_from_spec(spec)
sys.modules['zsmj_new'] = MOD
spec.loader.exec_module(MOD)
MOD.auto_diag = lambda *a, **k: None            # 隔离

GUI = MOD.CompleteMahjongRecordEnhancedGUI
T = MOD.MahjongTile
ALL = [(s, v) for s in ('man', 'pin', 'sou') for v in range(1, 10)] + \
      [('honor', v) for v in range(1, 8)]
ENUM = {k: i for i, k in enumerate(ALL)}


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


def rank_in(seq, k):
    for i, x in enumerate(seq):
        if x == k:
            return i + 1
    return None


def main():
    ev = collect()
    print('立直家荣和事件 %d' % len(ev))
    if not ev:
        return
    arms = collections.defaultdict(list)
    ties = []
    pairs = []

    for snap, wpos, wk in ev:
        try:
            g = H.build_engine(snap)
            # 用**源码版**的引擎（H.build_engine 造的是 H.MOD 的实例，
            # 而 H.MOD 也是同一份源码 ⇒ 函数是新的；只是要确保
            # _bayes_wait_dist 存在）
            if not hasattr(g, '_bayes_wait_dist'):
                continue
            my_pos = g.turn_manager.get_my_position()
            prof = g._read_opponent_profile(wpos)
            kc = g._get_known_used_counter(my_pos)
        except Exception:
            continue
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
        post, cm = g._bayes_wait_dist(prof)
        if not post:
            continue

        base = sorted(danger, key=lambda k: (-danger[k], ENUM[k]))
        new = sorted(danger, key=lambda k: (-danger[k], -post.get(k, 0.0),
                                            ENUM[k]))
        pure = sorted(post, key=lambda k: (-post.get(k, 0.0), ENUM[k]))
        rb = rank_in(base, wk)
        rn = rank_in(new, wk)
        rp = rank_in(pure, wk)
        if rb and rn:
            arms['基线(并列按枚举)'].append(rb)
            arms['danger+贝叶斯次级'].append(rn)
            pairs.append((rb, rn))
        if rp:
            arms['纯贝叶斯(不掺MC)'].append(rp)
        mx = max(danger.values())
        ties.append(sum(1 for v in danger.values() if v == mx))

    print('\n最高分并列张数 均值 %.1f 中位 %d'
          % (sum(ties) / len(ties), sorted(ties)[len(ties) // 2]))
    print('\n%-22s %5s %8s %8s %8s %9s'
          % ('排序口径', 'n', 'Top1', 'Top3', 'Top5', '平均名次'))
    for name in ('基线(并列按枚举)', 'danger+贝叶斯次级', '纯贝叶斯(不掺MC)'):
        rs = arms.get(name) or []
        if not rs:
            print('%-22s 无样本' % name)
            continue
        n = len(rs)
        print('%-22s %5d %7.1f%% %7.1f%% %7.1f%% %9.2f'
              % (name, n,
                 100.0 * sum(1 for x in rs if x <= 1) / n,
                 100.0 * sum(1 for x in rs if x <= 3) / n,
                 100.0 * sum(1 for x in rs if x <= 5) / n,
                 sum(rs) / n))
    print('(随机: Top1 2.9% Top3 8.8% Top5 14.7% 平均 17.5)')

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
        print('\n配对符号检验: 更好 %d / 更差 %d / 相同 %d  p=%.3f'
              % (better, worse, same, p))


if __name__ == '__main__':
    main()
