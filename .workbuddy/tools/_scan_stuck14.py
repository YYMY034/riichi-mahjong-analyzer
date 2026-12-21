# -*- coding: utf-8 -*-
"""扫「我的回合但没出牌」的窗口。

口径：以 `排程检查：推荐=... 手牌=N张` 为「我的回合」锚点，
看**同一个 epoch** 之后到下一个锚点之间，有没有 `注入出牌` / `落地确认`。

判「卡住」= 锚点 epoch=E、推荐=tile、之后同 epoch 内**既没有注入也没有落地确认**。
"""
import re
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

LOG = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs\auto_debug_20261102.log'

RE_LINE = re.compile(r'^\[(\d\d:\d\d:\d\d\.\d\d\d)\]\s+\[(\w+)\]\s+(.*)$')
RE_TURN = re.compile(r'排程检查：推荐=(\S+)\s+op=(\S*)\s+epoch=(\d+)\s+手牌=(\d+)张')
RE_INJ = re.compile(r'注入出牌[：:]?\s*(\S*)')
RE_LAND = re.compile(r'落地确认[：:]?\s*(\S*)')

START = sys.argv[1] if len(sys.argv) > 1 else '12:00:00'
END = sys.argv[2] if len(sys.argv) > 2 else '23:59:59'


def in_win(t):
    return START <= t <= END


rows = []
for raw in open(LOG, encoding='utf-8', errors='replace'):
    m = RE_LINE.match(raw.strip())
    if not m:
        continue
    t, tag, msg = m.group(1), m.group(2), m.group(3)
    if not in_win(t):
        continue
    rows.append((t, tag, msg))

# 切分锚点
turns = []          # (idx, t, tile, op, epoch, hand)
for i, (t, tag, msg) in enumerate(rows):
    mm = RE_TURN.search(msg)
    if mm:
        turns.append((i, t, mm.group(1), mm.group(2), int(mm.group(3)),
                      int(mm.group(4))))

print('时间窗 %s ~ %s   锚点 %d 个' % (START, END, len(turns)))
print()

stuck = []
for k, (i, t, tile, op, epoch, hand) in enumerate(turns):
    nxt = turns[k + 1][0] if k + 1 < len(turns) else len(rows)
    inj = None
    land = None
    for j in range(i + 1, min(nxt, i + 40)):
        t2, tag2, msg2 = rows[j]
        if inj is None:
            mm = RE_INJ.search(msg2)
            if mm:
                inj = (t2, msg2[:70])
        if land is None:
            mm = RE_LAND.search(msg2)
            if mm:
                land = (t2, msg2[:70])
        if inj and land:
            break
    if inj is None:
        stuck.append((t, tile, op, epoch, hand, land))

print('== 没有「注入出牌」的我的回合：%d / %d ==' % (len(stuck), len(turns)))
for t, tile, op, epoch, hand, land in stuck:
    print('  [%s] 推荐=%-4s op=%-6s epoch=%-4d 手牌=%d张  落地=%s'
          % (t, tile, op or '空', epoch, hand,
             ('有 ' + land[0]) if land else '无'))
print()

# 14 张但没出牌
h14 = [x for x in stuck if x[4] == 14]
print('== 其中「手牌=14张却没出牌」：%d ==' % len(h14))
for t, tile, op, epoch, hand, land in h14:
    print('  [%s] 推荐=%-4s op=%-6s epoch=%d' % (t, tile, op or '空', epoch))
