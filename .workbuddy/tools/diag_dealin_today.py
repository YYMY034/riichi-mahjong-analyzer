# -*- coding: utf-8 -*-
"""统计今日 replay 里每一局的荣和归属（谁放的铳）"""
import json, sys, glob, re, os
sys.stdout.reconfigure(encoding='utf-8')

RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (.+)')
RE_RON = re.compile(r'🎉 (?:玩家(\d)荣和|我荣和)')
RE_TSUMO = re.compile(r'🎉 (?:玩家(\d)自摸|我自摸)')

files = sorted(glob.glob('logs/replay_20261027_*_game_end.json'))
# 同一局会被多次导出（累积快照）⇒ 按 (session_start, 局数) 去重
seen = set()
rows = []

for fp in files:
    d = json.load(open(fp, encoding='utf-8'))
    evs = d.get('events') or []
    my = d.get('my_seat_no')
    start = d.get('session_start')
    # 当前局的动作缓存
    last_discard = None      # (actor, tile, ts)
    kyoku_idx = 0
    in_kyoku = False
    for e in evs:
        msg = str((e.get('details') or {}).get('message') or '')
        ts = (e.get('timestamp') or '')[11:19]
        if '起手配牌' in msg or '对局开始' in msg or '东风' in msg and '局' in msg and '开始' in msg:
            # 新一局
            kyoku_idx += 1
            last_discard = None
        m = RE_DISCARD.search(msg)
        if m:
            last_discard = (int(m.group(1)), m.group(2).strip(), ts)
            continue
        if '荣和' in msg:
            m = RE_RON.search(msg)
            winner = int(m.group(1)) if (m and m.group(1)) else my
            # 去重：同一时刻+同一和了者+同一张牌 = 同一次事件（多个累积快照会重复导出）
            key = (ts, winner, last_discard[1] if last_discard else '?')
            if key in seen:
                continue
            seen.add(key)
            dealer = last_discard[0] if last_discard else None
            tile = last_discard[1] if last_discard else '?'
            is_mine = (dealer == my)
            rows.append({
                'file': os.path.basename(fp)[:26],
                'my': my, 'winner': winner, 'from': dealer,
                'tile': tile, 'ts': ts, 'mine': is_mine,
                'kyoku': kyoku_idx,
            })
            last_discard = None

print('=' * 78)
print('今日荣和记录（按时间）：我方放铳标 ★')
print('=' * 78)
print('%-8s %-4s %-6s %-6s %-8s %s' % ('时间', '我座', '和了者', '放铳者', '牌', '归属'))
for r in sorted(rows, key=lambda x: x['ts']):
    who = '★ 我放铳' if r['mine'] else ('自摸' if r['from'] is None else '别家放铳')
    print('%-8s %-4s %-6s %-6s %-8s %s' % (
        r['ts'], r['my'], '玩家%s' % r['winner'],
        ('玩家%s' % r['from']) if r['from'] is not None else '-',
        r['tile'], who))

print()
mine_n = sum(1 for r in rows if r['mine'])
print('总荣和次数: %d   我方放铳: %d (%.0f%%)' % (
    len(rows), mine_n, 100.0 * mine_n / max(1, len(rows))))
