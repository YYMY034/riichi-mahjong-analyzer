# -*- coding: utf-8 -*-
"""按 5 分钟桶统计：注入出牌 / 排程检查 / 我的回合 的密度。

用来回答「打着打着就不自动出了」——看密度是不是随时间掉下去。
"""
import re
import sys
import io
from collections import OrderedDict

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

LOG = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs\auto_debug_20261102.log'
START = sys.argv[1] if len(sys.argv) > 1 else '10:00:00'
END = sys.argv[2] if len(sys.argv) > 2 else '23:59:59'
BUCKET = 300  # 秒

RE_LINE = re.compile(r'^\[(\d\d):(\d\d):(\d\d)\.(\d\d\d)\]\s+\[(\w+)\]\s+(.*)$')

buckets = OrderedDict()
for raw in open(LOG, encoding='utf-8', errors='replace'):
    m = RE_LINE.match(raw.strip())
    if not m:
        continue
    h, mi, s, ms, tag, msg = m.groups()
    t = '%s:%s:%s.%s' % (h, mi, s, ms)
    if not (START <= t <= END):
        continue
    sec = int(h) * 3600 + int(mi) * 60 + int(s)
    b = sec - (sec % BUCKET)
    d = buckets.setdefault(b, {'inj': 0, 'chk': 0, 'riichi': 0,
                               'layout': 0, 'play': 0, 'other': 0})
    if '注入出牌' in msg:
        d['inj'] += 1
    elif '排程检查' in msg:
        d['chk'] += 1
        if '立直=True' in msg:
            d['riichi'] += 1
    elif tag == 'LAYOUT':
        d['layout'] += 1
    elif tag == 'PLAY':
        d['play'] += 1
    else:
        d['other'] += 1

print('%-8s %5s %5s %5s %5s' % ('时段', '注入', '检查', '立直', 'LAYOUT'))
print('-' * 40)
for b, d in buckets.items():
    hh = b // 3600
    mm = (b % 3600) // 60
    bar = '#' * min(40, d['inj'])
    print('%02d:%02d    %5d %5d %5d %5d  %s'
          % (hh, mm, d['inj'], d['chk'], d['riichi'], d['layout'], bar))
