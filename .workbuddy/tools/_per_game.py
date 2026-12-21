# -*- coding: utf-8 -*-
"""按「场」分组统计（正确的场边界：每次东1局0本场 起算，或 game_end 之后）。
输出：每场的和/铳/被摸次数 + 顺位，用来找 3位 的结构性成因。"""
import collections, glob, json, os, sys
sys.stdout.reconfigure(encoding='utf-8')

DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'

# 每个 session 只取 events 最多的文件（累积快照）
best = {}
for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
    d = json.load(open(p, encoding='utf-8'))
    if d.get('final_rank') is None:
        continue
    k = (d.get('session_start') or '')[:19]
    if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
        best[k] = (p, d)

rows = []
for k in sorted(best):
    p, d = best[k]
    me = d.get('my_seat_no')
    sh = d.get('score_history') or []
    # 按 game 切：遇到 (0,0,0) new_round 或 game_end 之后的 new_round 开新场
    games = []
    cur = None
    for s in sh:
        t = s.get('tag')
        if t == 'new_round':
            ky = (s.get('chang'), s.get('kyoku'), s.get('honba'))
            if cur is None or ky == (0, 0, 0):
                cur = dict(rnd=0, win=0, deal=0, tsu=0, oth=0, draw=0,
                           wins=[], deals=[], tsus=[])
                games.append(cur)
            cur['rnd'] += 1
        elif t in ('hule', 'liuju'):
            if cur is None:
                continue
            if t == 'liuju':
                cur['draw'] += 1
                continue
            dl = s.get('delta') or []
            v = dl[me] if me is not None and me < len(dl) else 0
            if v > 0:
                cur['win'] += 1
                cur['wins'].append(v)
            elif v < 0:
                if sum(1 for x in dl if x < 0) == 1:
                    cur['deal'] += 1
                    cur['deals'].append(-v)
                else:
                    cur['tsu'] += 1
                    cur['tsus'].append(-v)
            else:
                cur['oth'] += 1
    for g in games:
        rows.append(g)

print('=' * 104)
print('按场统计（%s）  共 %d 场，%d 局' % (DAY, len(rows), sum(r['rnd'] for r in rows)))
print('=' * 104)
print('%-4s %4s %4s %4s %4s | %6s %6s %6s | 和了点均  放铳点均' % (
    '和', '铳', '被摸', '别家', '流局', '和率', '铳率', '被摸率'))
print('-' * 104)
for r in rows:
    n = max(1, r['rnd'])
    print('%-4d %4d %4d %4d %4d | %5.0f%% %5.0f%% %5.0f%% | %+8.0f  %+8.0f' % (
        r['win'], r['deal'], r['tsu'], r['oth'], r['draw'],
        100.0 * r['win'] / n, 100.0 * r['deal'] / n, 100.0 * r['tsu'] / n,
        (sum(r['wins']) / len(r['wins'])) if r['wins'] else 0,
        -(sum(r['deals']) / len(r['deals'])) if r['deals'] else 0))
