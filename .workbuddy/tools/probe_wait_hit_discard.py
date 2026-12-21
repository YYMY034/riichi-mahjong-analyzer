# -*- coding: utf-8 -*-
"""统计：程序读牌「要: X N%」命中的牌，有多少仍被打了出去。

口径：同一巡内，最近一条 [WAIT] 的「要」列表里出现的牌，
      与随后 [PLAY] 注入出牌的牌做比对。
"""
import io
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

LOG = 'logs/auto_debug_20261029.log'

RE_WAIT = re.compile(r'\[WAIT\] .*?要: (.+)$')
RE_PLAY = re.compile(r'\[PLAY\] 注入出牌 (\S+)')
RE_TIME = re.compile(r'^\[(\d\d:\d\d:\d\d)')

last_wait = None       # (time, text)
rows = []

for ln in io.open(LOG, encoding='utf-8', errors='ignore'):
    tm = RE_TIME.match(ln)
    t = tm.group(1) if tm else ''
    mw = RE_WAIT.search(ln)
    if mw:
        last_wait = (t, mw.group(1))
        continue
    mp = RE_PLAY.search(ln)
    if mp:
        tile = mp.group(1)
        if last_wait:
            hit = tile in last_wait[1]
            rows.append((t, tile, hit, last_wait[1]))
        else:
            rows.append((t, tile, None, ''))
        last_wait = None

tot = len(rows)
hit = sum(1 for r in rows if r[2] is True)
miss = sum(1 for r in rows if r[2] is False)
none = sum(1 for r in rows if r[2] is None)
print('注入出牌 %d 次' % tot)
print('  该牌在最近 [WAIT]「要」列表里 : %d  (%.0f%%)' % (hit, hit / max(1, tot) * 100))
print('  不在列表里                    : %d' % miss)
print('  没有 WAIT 参照                : %d' % none)
print()
print('=== 命中了却仍打出的样本 ===')
n = 0
for t, tile, h, txt in rows:
    if h:
        print(' %s 打 %s' % (t, tile))
        print('    读牌: %s' % txt[:150])
        n += 1
        if n >= 12:
            break
