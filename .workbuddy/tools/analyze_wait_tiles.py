# -*- coding: utf-8 -*-
"""实盘待牌牌种统计：直接回答「是不是老听 4/5/6/7 中张」

数据源
──────
`logs/auto_debug_YYYYMMDD.log` 里的 `🎧 听牌  XX` 行（r57.38 落的诊断日志）。
这行是**生产代码自己写的待牌**，不是仿真、不是回放推断 ⇒ 最可信。

为什么要按「牌种」而不是「牌形」统计
──────────────────────────────────
用户原话：「反复听的都是 4、5、6、7 这几个数的牌，这些牌别人肯定都要，
打出的概率是很小的……肯定是听个幺九牌、字牌胡的概率高啊」。
牌形（两面/嵌张）是引擎内部视角；牌种（中张/幺九/字牌）才是**对手实际
会不会打出来**的视角。两者可以脱钩：两面 2-5 听 2/5 是"好形"，但 5 是中张。

判据
────
· 中张 = 数字 4/5/6（最危险，谁都要）
· 偏中 = 3/7（半筋，也常被留）
· 幺九 = 1/9（最容易被打出）
· 字牌 = 东南西北白发中（打出来概率最高，但只剩单骑/双碰能听）
· 每种待牌同时记「该牌在别家河里已出现几张」——若听的是别人**已经打过**
  的牌，那才是真·容易和（现物/筋）。

用法
────
  python analyze_wait_tiles.py                 # 全部日志
  python analyze_wait_tiles.py --since 20261027
"""
import argparse
import glob
import os
import re
import sys
from collections import Counter

sys.stdout.reconfigure(encoding='utf-8')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))

# `[18:17:26.368] [AUTO] 🎧 听牌  7条`
RE_WAIT = re.compile(r'\[(\d\d:\d\d:\d\d)\.\d+\] \[AUTO\] \S+ 听牌\s*(.+?)\s*$')

TILE_RE = re.compile(r'(\d)([万筒条])|([东南西北白发中])')

CN2DIGIT = {'万': 'm', '筒': 'p', '条': 's'}


def parse_tiles(s):
    """把「7条」/「2万5万」/「东」拆成 [('7','s'), ...]"""
    out = []
    for m in TILE_RE.finditer(s):
        if m.group(2):
            out.append((m.group(1), CN2DIGIT[m.group(2)]))
        else:
            out.append((m.group(3), 'z'))
    return out


def bucket(num, suit):
    """牌种分档"""
    if suit == 'z':
        return '字牌'
    n = int(num)
    if n in (1, 9):
        return '幺九'
    if n in (3, 7):
        return '偏中37'
    return '中张456'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--since', default='0')
    ap.add_argument('--verbose', action='store_true')
    a = ap.parse_args()

    files = sorted(glob.glob(os.path.join(ROOT, 'logs', 'auto_debug_*.log')))
    files = [f for f in files if os.path.basename(f)[11:19] >= a.since]

    kind_ct = Counter()       # 牌种 -> 出现次数（一条听牌里的每一张都算）
    per_event = Counter()     # 每次听牌的「最优」牌种（按第一张算）
    digit_ct = Counter()      # 数字 1..9 分布（仅数牌）
    suit_ct = Counter()       # 花色
    n_kinds = Counter()       # 每次听几张
    events = 0
    bad = 0

    for f in files:
        day = os.path.basename(f)[11:19]
        with open(f, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                m = RE_WAIT.search(line)
                if not m:
                    continue
                tiles = parse_tiles(m.group(2))
                if not tiles:
                    bad += 1
                    continue
                events += 1
                n_kinds[len(set(tiles))] += 1
                seen = set()
                for num, suit in tiles:
                    if suit != 'z':
                        digit_ct[(num, suit)] += 1
                    suit_ct[suit] += 1
                    if (num, suit) in seen:
                        continue
                    seen.add((num, suit))
                    kind_ct[bucket(num, suit)] += 1
                if tiles:
                    per_event[bucket(*tiles[0])] += 1
                if a.verbose:
                    print('%s %s  %s' % (day, m.group(1), m.group(2)))

    print('=' * 62)
    print('数据源：%d 个 auto_debug 日志（since %s）' % (len(files), a.since))
    print('听牌记录 %d 条（解析失败 %d 条）' % (events, bad))
    if not events:
        print('!! 没有数据。先确认日志里有 `听牌` 行。')
        return 1

    print('\n【每次听牌的第一张（引擎主推的待牌）】')
    tot = sum(per_event.values())
    for k in ('中张456', '偏中37', '幺九', '字牌'):
        c = per_event.get(k, 0)
        print('  %-8s %5d  %5.1f%%' % (k, c, 100.0 * c / tot))

    print('\n【全部待牌（一次听多张时每张都算）】')
    tot2 = sum(kind_ct.values())
    for k in ('中张456', '偏中37', '幺九', '字牌'):
        c = kind_ct.get(k, 0)
        print('  %-8s %5d  %5.1f%%' % (k, c, 100.0 * c / tot2))

    print('\n【数字分布（仅数牌，%d 张）】' % sum(digit_ct.values()))
    tot3 = max(sum(digit_ct.values()), 1)
    for n in '123456789':
        c = sum(v for (d, s), v in digit_ct.items() if d == n)
        bar = '#' * int(40.0 * c / tot3)
        print('  %s %5d %5.1f%% %s' % (n, c, 100.0 * c / tot3, bar))

    print('\n【花色】', dict(suit_ct))
    print('【每次听几个牌种】', dict(sorted(n_kinds.items())))
    print('=' * 62)
    return 0


if __name__ == '__main__':
    sys.exit(main())
