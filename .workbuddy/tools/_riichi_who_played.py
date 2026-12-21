# -*- coding: utf-8 -*-
"""立直后到底是谁在打牌？—— 用「距上一张舍牌的间隔」判别。

原理：
  · 程序注入：排程后固定 _AUTO_DELAY_MS(1 秒) 才发，间隔 ≈ 1.0~1.5 秒
  · 雀魂自己摸切：几乎即时，间隔 ≈ 0.3~0.8 秒
  · 人手动点：要看屏幕+反应，间隔 ≈ 1.5~4 秒，且分布发散

对比「程序自动注入的那一手」与「立直后没注入的那一手」的间隔分布。
"""
import json
import re
import sys
import io
import statistics

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

PATH = sys.argv[1] if len(sys.argv) > 1 else \
    r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs\replay_20261102_121709_game_end.json'

d = json.load(open(PATH, encoding='utf-8'))
ev = d['events']


def ts(s):
    """'2026-11-02T12:17:08.822824' → 秒（含毫秒，否则间隔全被量化成整数）"""
    hh, mm, ss = s[11:19].split(':')
    frac = 0.0
    if '.' in s:
        frac = float('0.' + s.split('.')[1])
    return int(hh) * 3600 + int(mm) * 60 + int(ss) + frac


RE_SEAT = re.compile(r'my_seat=(\d)')
RE_DISC = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌')
RE_INJ = re.compile(r'🤖 自动出牌：(\S+?)(?:（摸切）)?\s*已注入')
RE_RIICHI = re.compile(r'🤖 自动立直：.*已注入')

segs, cur = [], None
for e in ev:
    msg = (e.get('details') or {}).get('message') or ''
    if '对局初始化' in msg:
        cur = {'seats': [], 'disc': [], 'inj': [], 'riichi': None}
        segs.append(cur)
        continue
    if cur is None:
        continue
    t = e['timestamp']
    m = RE_SEAT.search(msg)
    if m:
        cur['seats'].append(int(m.group(1)))
    if RE_RIICHI.search(msg):
        cur['riichi'] = ts(t)
    m = RE_DISC.search(msg)
    if m:
        cur['disc'].append((t, int(m.group(1)),
                            msg.split('出牌:')[-1].strip()))
        continue
    m = RE_INJ.search(msg)
    if m:
        cur['inj'].append((t, m.group(1)))

from collections import Counter

gap_auto, gap_riichi, gap_other = [], [], []

for s in segs:
    if not s['seats']:
        continue
    seat = Counter(s['seats']).most_common(1)[0][0]
    used = set()
    prev_t = None
    for t, sd, tile in s['disc']:
        gap = (ts(t) - ts(prev_t)) if prev_t else None
        prev_t = t
        if sd != seat:
            continue
        # 是不是程序注入的
        hit = None
        for k, (ti, tv) in enumerate(s['inj']):
            if k in used or tv != tile:
                continue
            if 0 <= ts(t) - ts(ti) < 4.0:
                hit = k
                break
        if hit is not None:
            used.add(hit)
            if gap is not None:
                gap_auto.append(gap)
        else:
            if gap is None:
                continue
            if s['riichi'] is not None and ts(t) > s['riichi']:
                gap_riichi.append(gap)
            else:
                gap_other.append(gap)


def stat(name, xs):
    if not xs:
        print('%-14s 0 个' % name)
        return
    xs = sorted(xs)
    n = len(xs)
    print('%-14s n=%-4d 中位=%.2fs  均值=%.2fs  P25=%.2f P75=%.2f  '
          '<0.9s 占 %.0f%%'
          % (name, n, statistics.median(xs), sum(xs) / n,
             xs[n // 4], xs[3 * n // 4],
             100.0 * sum(1 for x in xs if x < 0.9) / n))


print('replay: %s' % PATH.split('\\')[-1])
print()
print('== 「距上一张舍牌」的间隔分布 ==')
stat('程序自动注入', gap_auto)
stat('立直后(未注入)', gap_riichi)
stat('其他(未注入)', gap_other)
