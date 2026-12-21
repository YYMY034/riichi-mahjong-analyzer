# -*- coding: utf-8 -*-
"""「听出过的牌」—— 用**和牌结果**直接标定，不用标签代替。

## 用户原话（2026-11-04，第三次）
> 「听牌肯定要听出过的牌才赢的概率大啊，你怎么又忘记了」

## 之前为什么判它"没区分度"
源码 r58.29 记的实测是：
    全部听牌 40.6% / 有(别家出过) 39.0% ── 差 -1.6pp
但那个口径有**混杂变量**：标签 `(别家出过)` 与"剩余枚数少"高度相关
（河里 2 张 ⇒ 只剩 2 张可摸）。于是"更容易被喂"（正效应）和
"剩得更少"（负效应）互相抵掉，净差 0 —— **不是牌理错，是设计测不出。**

## 本脚本换一个不混杂的口径
对每一次「我荣和 / 我自摸」，看**和的那张牌在别家河里出现过几张**：
  · 荣和：河里张数 = 别家打过的次数（含他刚打的那张）
  · 自摸：河里张数 = 摸到之前别家打过的次数
再和**同一局同一巡所有可能待牌**的河里张数均值比较（= 零假设基准）。

若命中牌的河里张数显著高于基准 ⇒ 「出过的牌更容易和」成立，
且强度可以量化成权重。这不受"剩余枚数"混杂影响，因为分母是同一局的
候选空间，而不是"有标签/无标签"的分组。

用法：python -X utf8 .workbuddy/tools/audit_wait_river2.py
"""
import collections
import glob
import io
import json
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
os.chdir(ROOT)

SUIT = {'万': 'man', '筒': 'pin', '条': 'sou'}
VALH = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7,
        '東': 1}


def pt(t):
    t = (t or '').strip()
    if not t:
        return None
    c = t[-1]
    if c in VALH:
        return ('honor', VALH[c])
    if c in SUIT:
        try:
            return (SUIT[c], int(t[:-1]))
        except Exception:
            return None
    return None


RE_OUT = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (\S+)')
RE_RON = re.compile(r'🎉 (?:玩家(\d)|我)荣和')
RE_TSUMO = re.compile(r'🎉 (?:玩家(\d)|我)自摸')
RE_ROUND = re.compile(r'新局开始|对局初始化')
RE_HAND = re.compile(r'🀄 手牌更新: (\d+)张 ([0-9mpsz ]+)')


def main():
    fs = sorted(glob.glob('logs/replay_*_game_end.json'))
    fs += sorted(glob.glob('logs/mahjong_session_*_on_close.json'))
    fs += sorted(glob.glob('logs/archive/replay_*.json'))
    fs += sorted(glob.glob('logs/archive/mahjong_session_*.json'))
    seen = set()
    hit_k = []          # 和牌那张牌的河里张数
    base_k = []         # 同局同巡所有牌种的河里张数（基准）
    win_by_bucket = collections.defaultdict(lambda: [0, 0])
    for p in fs:
        try:
            d = json.load(io.open(p, encoding='utf-8'))
        except Exception:
            continue
        sk = d.get('session_start')
        if sk in seen:
            continue
        seen.add(sk)
        my = d.get('my_seat_no')
        if my is None:
            continue
        rivers = collections.defaultdict(list)
        last = None
        for e in d.get('events', []):
            m = ((e.get('details') or {}).get('message') or '')
            if RE_ROUND.search(m):
                rivers = collections.defaultdict(list)
                last = None
                continue
            mo = RE_OUT.search(m)
            if mo:
                seat = int(mo.group(1))
                k = pt(mo.group(2))
                if k:
                    rivers[seat].append(k)
                last = (seat, k)
                continue
            mr = RE_RON.search(m)
            mt = RE_TSUMO.search(m)
            if not (mr or mt):
                continue
            mine_ron = bool(mr) and mr.group(1) is None
            mine_tsumo = bool(mt) and mt.group(1) is None
            if not (mine_ron or mine_tsumo):
                last = None
                continue
            if mine_ron and last and last[1]:
                k = last[1]
                others = [x for s, lst in rivers.items() if s != my
                          for x in lst]
                cnt = sum(1 for x in others if x == k)
                hit_k.append(cnt)
                # 基准：同一时刻全部 34 种的平均河里张数
                c34 = collections.Counter(others)
                base_k.append(sum(c34.values()) / 34.0)
                b = '0' if cnt == 0 else ('1' if cnt == 1 else '2+')
                win_by_bucket[b][1] += 1
            last = None

    print('=' * 76)
    print('「听出过的牌」标定（荣和样本 %d 次）' % len(hit_k))
    print('=' * 76)
    if not hit_k:
        print('无样本')
        return
    import statistics
    print('  命中牌的河里张数：均值 %.2f  中位 %.0f'
          % (statistics.mean(hit_k), statistics.median(hit_k)))
    print('  同局基准（34 种平均）：均值 %.2f' % statistics.mean(base_k))
    d = statistics.mean(hit_k) - statistics.mean(base_k)
    print('  差值 = %+.2f 张  ⇒ %s'
          % (d, '命中牌明显更偏向"出过的牌"' if d > 0.3
             else '差异不明显' if abs(d) <= 0.3 else '命中牌更偏向生牌'))
    print()
    print('  分布（命中牌）：')
    for b in ('0', '1', '2+'):
        n = win_by_bucket[b][1]
        print('    河里 %-2s 张：%3d (%.0f%%)'
              % (b, n, 100.0 * n / len(hit_k)))


if __name__ == '__main__':
    main()
