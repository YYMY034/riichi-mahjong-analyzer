# -*- coding: utf-8 -*-
"""找「打着打着就不自动出了」：注入出牌的长空档 + 空档里的关键日志。

用法： python _find_play_gaps.py [最小空档秒数] [起始HH:MM] [结束HH:MM]
"""
import re
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

LOG = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs\auto_debug_20261102.log'

MIN_GAP = float(sys.argv[1]) if len(sys.argv) > 1 else 40.0
START = sys.argv[2] if len(sys.argv) > 2 else '00:00:00'
END = sys.argv[3] if len(sys.argv) > 3 else '23:59:59'

RE_LINE = re.compile(r'^\[(\d\d):(\d\d):(\d\d)\.(\d\d\d)\]\s+\[(\w+)\]\s+(.*)$')

# 空档里值得看的行
KEY = re.compile(r'排程检查|注入出牌|落地确认|不是我出牌回合|不出牌|自动出牌开关|'
                 r'权限快照|副露幻觉|对局初始化|空画像|退避|结算|匹配|立直|'
                 r'未落地|未排程|已过期|开关|手牌=|待确认|超时')

rows = []
for raw in open(LOG, encoding='utf-8', errors='replace'):
    m = RE_LINE.match(raw.strip())
    if not m:
        continue
    h, mi, s, ms, tag, msg = m.groups()
    t = '%s:%s:%s.%s' % (h, mi, s, ms)
    if not (START <= t <= END):
        continue
    sec = int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000.0
    rows.append((sec, t, tag, msg))

inj = [(sec, t) for sec, t, tag, msg in rows if '注入出牌' in msg]
print('时间窗 %s~%s   注入出牌 %d 次' % (START, END, len(inj)))
print()

gaps = []
for k in range(len(inj) - 1):
    d = inj[k + 1][0] - inj[k][0]
    if d >= MIN_GAP:
        gaps.append((d, inj[k][1], inj[k + 1][1], inj[k][0], inj[k + 1][0]))

gaps.sort(reverse=True)
print('== 注入出牌空档 >= %.0f 秒：%d 处 ==' % (MIN_GAP, len(gaps)))
for d, t0, t1, s0, s1 in gaps:
    print('  %6.1f 秒   %s → %s' % (d, t0, t1))
print()

for d, t0, t1, s0, s1 in gaps[:6]:
    print('=' * 70)
    print('空档 %.1f 秒：%s → %s' % (d, t0, t1))
    shown = 0
    for sec, t, tag, msg in rows:
        if not (s0 <= sec <= s1):
            continue
        if not KEY.search(msg):
            continue
        print('  [%s] [%s] %s' % (t, tag, msg[:150]))
        shown += 1
        if shown >= 45:
            print('  …')
            break
    print()
