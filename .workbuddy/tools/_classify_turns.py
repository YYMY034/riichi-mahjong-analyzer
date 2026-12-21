# -*- coding: utf-8 -*-
"""把我的回合分类：注入出牌 / 立直跳过 / 杠让位 / 其他未出牌。

分类规则（按 `排程检查` 那一行的 op 与 立直 字段，再看同 epoch 后续事件）：
  ① 立直=True                → riichi_skip（r54.13b 设计：不代打）
  ② 后续有 注入出牌/落地确认   → ok
  ③ op 里没有 1（无出牌权）    → noperm
  ④ 同 epoch 有「本巡优先自动杠」→ gang_yield
  ⑤ 其他                      → other
"""
import re
import sys
import io
from collections import Counter, OrderedDict

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

LOG = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs\auto_debug_20261102.log'

RE_LINE = re.compile(r'^\[(\d\d:\d\d:\d\d\.\d\d\d)\]\s+\[(\w+)\]\s+(.*)$')
RE_TURN = re.compile(r'排程检查：推荐=(\S+)\s+op=(\S*)\s+epoch=(\d+)\s+手牌=(\d+)张\s+立直=(\w+)')

START = sys.argv[1] if len(sys.argv) > 1 else '00:00:00'
END = sys.argv[2] if len(sys.argv) > 2 else '23:59:59'

rows = []
for raw in open(LOG, encoding='utf-8', errors='replace'):
    m = RE_LINE.match(raw.strip())
    if not m:
        continue
    t, tag, msg = m.group(1), m.group(2), m.group(3)
    if START <= t <= END:
        rows.append((t, tag, msg))

turns = []
for i, (t, tag, msg) in enumerate(rows):
    mm = RE_TURN.search(msg)
    if mm:
        turns.append((i, t, mm.group(1), mm.group(2), int(mm.group(3)),
                      int(mm.group(4)), mm.group(5) == 'True'))

cat = Counter()
detail = OrderedDict()
for k, (i, t, tile, op, epoch, hand, riichi) in enumerate(turns):
    nxt = turns[k + 1][0] if k + 1 < len(turns) else len(rows)
    injected = False
    gangyield = False
    for j in range(i + 1, min(nxt, i + 40)):
        t2, tag2, msg2 = rows[j]
        if '注入出牌' in msg2 or '落地确认' in msg2:
            injected = True
            break
        if '本巡优先自动杠' in msg2 or '排程自动杠' in msg2:
            gangyield = True
    if injected:
        c = 'ok'
    elif riichi:
        c = 'riichi_skip'
    elif gangyield:
        c = 'gang_yield'
    elif '1' not in (op.split(',') if op else []):
        c = 'noperm'
    else:
        c = 'other'
    cat[c] += 1
    detail.setdefault(c, []).append((t, tile, op or '空', hand))

tot = sum(cat.values())
print('时间窗 %s ~ %s' % (START, END))
print('我的回合(排程检查) 共 %d 个' % tot)
for c, n in cat.most_common():
    print('  %-12s %4d  (%.0f%%)' % (c, n, 100.0 * n / max(tot, 1)))
print()
for c in ('other', 'noperm', 'gang_yield'):
    if c not in detail:
        continue
    print('--- %s (%d) ---' % (c, len(detail[c])))
    for t, tile, op, hand in detail[c][:40]:
        print('  [%s] 推荐=%-4s op=%-6s 手牌=%d张' % (t, tile, op, hand))
    print()
if 'riichi_skip' in detail:
    print('--- riichi_skip 时间点 (%d) ---' % len(detail['riichi_skip']))
    print('  ' + '  '.join(x[0][:8] for x in detail['riichi_skip']))
