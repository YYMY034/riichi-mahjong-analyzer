# -*- coding: utf-8 -*-
"""跨天放铳率趋势：判断"现在点炮更多"是真趋势还是单日波动

口径（每局独立统计，避免同一局多个累积快照被重复算）：
  · 用 replay_YYYYMMDD_*_game_end.json，按 session_start 去重
  · 局数 = 去重后的 session 数
  · 我局放铳次数 = 该 session 里「荣和 且 上一张牌是我打的」
  · 出牌手数 = auto_debug 里 我方「落地确认」次数
"""
import json, sys, glob, re, os
from collections import defaultdict
sys.stdout.reconfigure(encoding='utf-8')

RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (.+)')
RE_RON = re.compile(r'🎉 (?:玩家(\d)荣和|我荣和)')
RE_LAND = re.compile(r'落地确认：(\S+) 已生效')

days = ['20261021', '20261022', '20261023', '20261024',
        '20261025', '20261026', '20261027']

print('%-10s %6s %8s %8s %8s' % ('日期', '对局数', '我局放铳', '每局均值', '出牌手数'))
print('-' * 50)

rows = []
for day in days:
    files = sorted(glob.glob('logs/replay_%s_*_game_end.json' % day))
    # 按 session_start 去重（同局多次导出）
    sessions = {}
    for fp in files:
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        ss = d.get('session_start')
        evs = d.get('events') or []
        # 更长的那份是更完整的快照
        if ss not in sessions or len(evs) > len(sessions[ss]):
            sessions[ss] = d

    tot_ron = 0
    per_session = []
    for ss, d in sessions.items():
        my = d.get('my_seat_no')
        last = None
        n_mine = 0
        for e in (d.get('events') or []):
            msg = str((e.get('details') or {}).get('message') or '')
            m = RE_DISCARD.search(msg)
            if m:
                last = (int(m.group(1)), m.group(2).strip())
                continue
            if '荣和' in msg and last and last[0] == my:
                n_mine += 1
                last = None
        tot_ron += n_mine
        per_session.append(n_mine)

    # 出牌手数
    hands = 0
    lp = 'logs/auto_debug_%s.log' % day
    if os.path.exists(lp):
        for line in open(lp, encoding='utf-8', errors='ignore'):
            if RE_LAND.search(line):
                hands += 1

    n = len(sessions)
    avg = tot_ron / n if n else 0
    rows.append((day, n, tot_ron, avg, hands))
    print('%-10s %6d %8d %8.2f %8d' % (day, n, tot_ron, avg, hands))

print()
print('说明：「我局放铳」= 该局里荣和的放铳者是我；每局均值才是可比指标'
      '（对局数不同）。')
