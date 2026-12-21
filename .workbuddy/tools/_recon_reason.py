# -*- coding: utf-8 -*-
"""把「我实际出牌但程序没注入」的每一张归类。

三类：
  A 立直后   —— 我这一局已经宣告立直（`🤖 自动立直…已注入` 之后）
  B 杠窗口   —— 同一时刻日志里有 `排程自动杠` / `本巡优先自动杠`
  C 其他     —— 需要单独查

输出每类的张数与占比，以及 C 类的明细。
"""
import json
import re
import sys
import io
from collections import Counter

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

PATH = sys.argv[1] if len(sys.argv) > 1 else \
    r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs\replay_20261102_121709_game_end.json'

d = json.load(open(PATH, encoding='utf-8'))
ev = d['events']


def ts(s):
    hh, mm, ss = s[11:19].split(':')
    return int(hh) * 3600 + int(mm) * 60 + float(ss)


RE_SEAT = re.compile(r'my_seat=(\d)')
RE_MY_DISC = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌')
RE_INJ = re.compile(r'🤖 自动出牌：(\S+?)(?:（摸切）)?\s*已注入')
RE_RIICHI = re.compile(r'🤖 自动立直：.*已注入')
RE_GANG = re.compile(r'排程自动杠|本巡优先自动杠|自动暗杠已注入|自动加杠已注入')

segs, cur = [], None
for e in ev:
    msg = (e.get('details') or {}).get('message') or ''
    if '对局初始化' in msg:
        cur = {'start': e['timestamp'], 'seats': Counter(), 'mine': [],
               'inj': [], 'riichi_ts': None, 'gang_ts': []}
        segs.append(cur)
        continue
    if cur is None:
        continue
    t = e['timestamp']
    m = RE_SEAT.search(msg)
    if m:
        cur['seats'][int(m.group(1))] += 1
    if RE_RIICHI.search(msg):
        cur['riichi_ts'] = ts(t)
    if RE_GANG.search(msg):
        cur['gang_ts'].append(ts(t))
    m = RE_MY_DISC.search(msg)
    if m:
        cur['mine'].append((t, int(m.group(1)),
                            msg.split('出牌:')[-1].strip()))
        continue
    m = RE_INJ.search(msg)
    if m:
        cur['inj'].append((t, m.group(1)))

cat = Counter()
detail = {'C': []}
tot_mine = tot_inj = 0

for i, s in enumerate(segs, 1):
    if not s['seats']:
        continue
    seat = s['seats'].most_common(1)[0][0]
    mine = [x for x in s['mine'] if x[1] == seat]
    tot_mine += len(mine)
    tot_inj += len(s['inj'])
    used = set()
    for t, _s2, tile in mine:
        hit = None
        for k, (ti, tv) in enumerate(s['inj']):
            if k in used or tv != tile:
                continue
            if 0 <= ts(t) - ts(ti) < 4.0:
                hit = k
                break
        if hit is not None:
            used.add(hit)
            cat['auto'] += 1
            continue
        # 手打：归类
        if s['riichi_ts'] is not None and ts(t) > s['riichi_ts']:
            cat['A_立直后'] += 1
        elif any(0 <= ts(t) - g < 8.0 for g in s['gang_ts']):
            cat['B_杠窗口'] += 1
        else:
            cat['C_其他'] += 1
            detail['C'].append((i, t, tile, s['start'][11:19]))

print('replay: %s' % PATH.split('\\')[-1])
print('我出牌 %d 张，程序自动注入 %d 张（%.1f%%）'
      % (tot_mine, tot_inj, 100.0 * tot_inj / max(tot_mine, 1)))
print()
print('== 没自动打的 %d 张，按原因分类 ==' % (tot_mine - tot_inj))
for k, v in cat.most_common():
    if k == 'auto':
        continue
    print('  %-10s %3d 张  (%.0f%%)'
          % (k, v, 100.0 * v / max(tot_mine - tot_inj, 1)))
print()
if detail['C']:
    print('== C_其他 明细 ==')
    for i, t, tile, st in detail['C']:
        print('  第%-3d局(%s开) %s  打 %s' % (i, st, t[11:19], tile))
