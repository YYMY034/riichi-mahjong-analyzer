# -*- coding: utf-8 -*-
"""用 replay 的「🃏 玩家N出牌」对账「🤖 自动出牌已注入」。

replay 的 events 里同时有两种记录：
  · `🤖 自动出牌：X 已注入（seq=...）`   ← 程序自己发的
  · `🃏 [雀魂] 玩家N出牌: X`             ← 服务器确认的
两者按局对齐，就能算出「我这一局实际打了几张 / 其中几张是程序打的」。
差额就是用户手点的（= 程序没自动出）。

★座位必须逐局解析★（雀魂每场换座，顶层 my_seat_no 只是最后一场）：
   每局取 `摸牌诊断: ... my_seat=N` 的众数。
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
print('replay: %s' % PATH.split('\\')[-1])
print('事件 %d 条，%s ~ %s' % (len(ev), ev[0]['timestamp'][11:19],
                              ev[-1]['timestamp'][11:19]))
print()

def _ts(s):
    """'2026-11-02T12:17:08.822824' → 秒（只取时分秒毫秒，够用）"""
    hh, mm, ss = s[11:19].split(':')
    return int(hh) * 3600 + int(mm) * 60 + float(ss)


RE_SEAT = re.compile(r'my_seat=(\d)')
RE_MY_DISC = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌')
RE_INJ = re.compile(r'🤖 自动出牌：(\S+?)(?:（摸切）)?\s*已注入')
RE_INJ_ANY = re.compile(r'🤖 自动(\S+?)已注入')

# 切局
segs = []
cur = None
for e in ev:
    msg = (e.get('details') or {}).get('message') or ''
    if '对局初始化' in msg:
        cur = {'start': e['timestamp'], 'seats': Counter(), 'mine': [],
               'inj': [], 'other_inj': [], 'hu': []}
        segs.append(cur)
        continue
    if cur is None:
        continue
    m = RE_SEAT.search(msg)
    if m:
        cur['seats'][int(m.group(1))] += 1
    m = RE_MY_DISC.search(msg)
    if m:
        cur['mine'].append((e['timestamp'], int(m.group(1)),
                            msg.split('出牌:')[-1].strip()))
        continue
    m = RE_INJ.search(msg)
    if m:
        cur['inj'].append((e['timestamp'], m.group(1)))
        continue
    m = RE_INJ_ANY.search(msg)
    if m:
        cur['other_inj'].append((e['timestamp'], m.group(1)))

print('局数 %d' % len(segs))
print()
hdr = ('%-3s %-9s %-6s %5s %5s %5s  %s'
       % ('#', '开局', '我的座', '我出牌', '注入', '差额', '备注'))
print(hdr)
print('-' * 92)

tot_mine = tot_inj = 0
bad = []
for i, s in enumerate(segs, 1):
    if not s['seats']:
        seat = None
    else:
        seat = s['seats'].most_common(1)[0][0]
    if seat is None:
        print('%-3d %-9s %-6s %5s %5s %5s  ★座位未识别'
              % (i, s['start'][11:19], '?', '-', '-', '-'))
        continue
    mine = [x for x in s['mine'] if x[1] == seat]
    n_mine, n_inj = len(mine), len(s['inj'])
    tot_mine += n_mine
    tot_inj += n_inj
    diff = n_mine - n_inj
    note = ''
    if diff > 0:
        note = '★有 %d 张没自动打' % diff
        bad.append((i, s, mine, n_inj, diff))
    print('%-3d %-9s 玩家%-3d %5d %5d %5d  %s%s'
          % (i, s['start'][11:19], seat, n_mine, n_inj, diff, note,
             ('  其他自动: ' + ','.join(x[1] for x in s['other_inj']))
             if s['other_inj'] else ''))

print()
print('合计：我出牌 %d 张，程序注入 %d 张，差 %d 张（%.1f%% 自动）'
      % (tot_mine, tot_inj, tot_mine - tot_inj,
         100.0 * tot_inj / max(tot_mine, 1)))
print()

for i, s, mine, n_inj, diff in bad:
    print('=' * 70)
    print('第 %d 局（%s 开）我出牌 %d / 注入 %d ⇒ 手打 %d 张'
          % (i, s['start'][11:19], len(mine), n_inj, diff))
    # 把该局所有事件按时间排出来，标出哪几张是注入的
    print('  我的出牌: ' + ' '.join('%s@%s' % (x[2], x[0][11:19]) for x in mine))
    print('  程序注入: ' + ' '.join('%s@%s' % (x[1], x[0][11:19]) for x in s['inj']))
    # 逐张判定：这张出牌前 4 秒内有没有同名注入
    un = []
    used = set()
    for t, _seat2, tile in mine:
        hit = None
        for k, (ti, tv) in enumerate(s['inj']):
            if k in used:
                continue
            if tv != tile:
                continue
            if 0 <= (_ts(t) - _ts(ti)) < 4.0:
                hit = k
                break
        if hit is None:
            un.append((t, tile))
        else:
            used.add(hit)
    if un:
        print('  ★手打的 %d 张: ' % len(un)
              + ' '.join('%s@%s' % (x[1], x[0][11:19]) for x in un))
