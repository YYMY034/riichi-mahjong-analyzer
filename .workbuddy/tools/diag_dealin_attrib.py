# -*- coding: utf-8 -*-
"""放铳归因：把每次我方放铳的时刻，与 auto_debug 里的 [DEFENSE]/[WAIT]/[PLAY] 对齐

核心问题：放铳那一刻引擎知不知道危险？
  · 若危险度已经 >=9 却仍打出去 ⇒ 守门失效（真 bug）
  · 若危险度 0~2 ⇒ 读牌没识别（信号缺失，另一类问题）
  · 若当时根本在立直/进攻态 ⇒ 策略选择问题
"""
import json, sys, glob, re, os
from datetime import datetime
sys.stdout.reconfigure(encoding='utf-8')

RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (.+)')
RE_RON = re.compile(r'🎉 (?:玩家(\d)荣和|我荣和)')

files = sorted(glob.glob('logs/replay_20261027_*_game_end.json'))
seen = set()
dealin = []   # (datetime, my_seat, tile)

for fp in files:
    d = json.load(open(fp, encoding='utf-8'))
    evs = d.get('events') or []
    my = d.get('my_seat_no')
    last = None
    for e in evs:
        msg = str((e.get('details') or {}).get('message') or '')
        ts_full = e.get('timestamp') or ''
        m = RE_DISCARD.search(msg)
        if m:
            last = (int(m.group(1)), m.group(2).strip())
            continue
        if '荣和' in msg and last and last[0] == my:
            key = (ts_full, last[1])
            if key not in seen:
                seen.add(key)
                dealin.append((ts_full, my, last[1]))
            last = None

dealin.sort()
print('=' * 80)
print('我方放铳 %d 次 —— 逐次对齐引擎当时的判断' % len(dealin))
print('=' * 80)

# 读 auto_debug 全部行（按时间索引）
dbg = []
for fp in ['logs/auto_debug_20261027.log']:
    if not os.path.exists(fp):
        continue
    for line in open(fp, encoding='utf-8', errors='ignore'):
        m = re.match(r'\[(\d\d):(\d\d):(\d\d)\.\d+\] (.*)', line)
        if m:
            dbg.append((m.group(1), m.group(2), m.group(3), m.group(4).rstrip()))

def hms(ts):
    return (ts[11:13], ts[14:16], ts[17:19])

def secs(h, m, s):
    return int(h) * 3600 + int(m) * 60 + int(s)

for ts, my, tile in dealin:
    h, mi, s = hms(ts)
    t0 = secs(h, mi, s)
    print()
    print('─' * 80)
    print('【放铳 %s】打出 %s  → 时间轴前后 40s 内的引擎记录：' % (ts[11:19], tile))
    # 取放铳前 40 秒内的日志
    ctx = [r for r in dbg if t0 - 40 <= secs(*r[:3]) <= t0 + 2]
    if not ctx:
        print('   ⚠️ 无 auto_debug 记录（可能日志未覆盖该时段）')
    for r in ctx:
        line = r[3]
        mark = ''
        if '[DEFENSE]' in line:
            mark = '  <<< 防守'
        elif '[PLAY]' in line:
            mark = '  <<< 出牌'
        elif '危险' in line:
            mark = '  <<< 危险度'
        if mark:
            print('  %s:%s:%s %s%s' % (r[0], r[1], r[2], line[:150], mark))
