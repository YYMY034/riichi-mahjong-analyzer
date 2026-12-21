# -*- coding: utf-8 -*-
"""今天(YYYYMMDD)逐场 + 逐局统计。

口径铁律（见 .workbuddy-ai/memory/MEMORY.md）：
  - 顺位/和牌次数只用 score_history[].delta[my_seat_no]
  - 不用 events[].hules[].seat（delta 恒 None，是坏的）

注意：replay 文件的 score_history 是**整个 session 累积**的，
一个文件只代表「最后一次 game_end 的那一刻」= 一场。
所以要从末尾倒切出最后一场（到最后一次出现的东1局0本场为止）。

用法：python .workbuddy/tools/_diag_today_1031.py [20261031]
"""
import collections
import glob
import json
import os
import sys

sys.stdout.reconfigure(encoding='utf-8')

DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'


def last_game_slice(sh):
    """从 score_history 倒切出「最后一场」。返回 (起点下标, 终点下标)。"""
    end = None
    for i in range(len(sh) - 1, -1, -1):
        if sh[i].get('tag') == 'game_end':
            end = i
            break
    if end is None:
        end = len(sh)
    start = 0
    for i in range(end - 1, -1, -1):
        s = sh[i]
        if s.get('tag') == 'new_round':
            if (s.get('chang'), s.get('kyoku'), s.get('honba')) == (0, 0, 0):
                start = i
                break
        elif s.get('tag') == 'game_end':
            start = i + 1
            break
    return start, end


def parse_game(sh, me):
    rounds = []
    cur = None
    for s in sh:
        t = s.get('tag')
        if t == 'new_round':
            cur = {'label': '%d-%d' % (s.get('chang', 0) + 1, s.get('kyoku', 0) + 1),
                   'honba': s.get('honba', 0), 'res': []}
            rounds.append(cur)
        elif t in ('hule', 'liuju'):
            if cur is None:
                continue
            dl = s.get('delta') or []
            v = dl[me] if me is not None and me < len(dl) else 0
            # 区分「放铳」与「被自摸」：
            #   放铳 = 只有 1 家为负；自摸 = 3 家为负
            negs = sum(1 for x in dl if x < 0)
            cur['res'].append((t, v, negs))
    return rounds


rows = []
for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
    try:
        d = json.load(open(p, encoding='utf-8'))
    except Exception:
        continue
    if d.get('final_rank') is None:
        continue
    sh = d.get('score_history') or []
    me = d.get('my_seat_no')
    a, b = last_game_slice(sh)
    rounds = parse_game(sh[a:b], me)
    win = sum(1 for r in rounds for t, v, g in r['res'] if t == 'hule' and v > 0)
    deal = sum(1 for r in rounds for t, v, g in r['res']
               if t == 'hule' and v < 0 and g == 1)
    ron_by = sum(1 for r in rounds for t, v, g in r['res']
                 if t == 'hule' and v < 0 and g >= 3)
    draw = sum(1 for r in rounds for t, v, g in r['res'] if t == 'liuju')
    rows.append({
        'time': os.path.basename(p)[16:22],
        'rank': int(d['final_rank']),
        'pt': int(d['final_point']),
        'rounds': len([r for r in rounds if r['res']]),
        'win': win, 'deal': deal, 'drawn_on': ron_by, 'draw': draw,
        'scores': d.get('final_scores'),
        'seat': me,
        'rounds_detail': rounds,
    })

print('=' * 84)
print('逐场明细（%s，共 %d 场）' % (DAY, len(rows)))
print('=' * 84)
print('%-8s %-4s %8s %4s %4s %4s %4s %4s   %s'
      % ('时间', '顺位', '点数', '局数', '和', '铳', '被摸', '流', '终局分数'))
print('-' * 84)
tw = td = tn = tr = tdraw = 0
for r in rows:
    sc = r['scores'] or []
    ss = '/'.join(str(x) for x in sc) if sc else '-'
    print('%-8s  %d位  %8d %4d %4d %4d %4d %4d   %s'
          % (r['time'], r['rank'], r['pt'], r['rounds'], r['win'], r['deal'],
             r['drawn_on'], r['draw'], ss))
    tw += r['win']
    td += r['deal']
    tn += r['drawn_on']
    tr += r['rounds']
    tdraw += r['draw']

print('-' * 84)
print('合计 %d 场 %d 局   和 %d (%.1f%%)   放铳 %d (%.1f%%)   被自摸 %d (%.1f%%)   流局 %d'
      % (len(rows), tr, tw, 100.0 * tw / max(1, tr),
         td, 100.0 * td / max(1, tr),
         tn, 100.0 * tn / max(1, tr), tdraw))
c = collections.Counter(r['rank'] for r in rows)
n = len(rows)
print()
print('顺位  1位 %d (%.1f%%)   2位 %d (%.1f%%)   3位 %d (%.1f%%)   4位 %d (%.1f%%)'
      % (c[1], 100.0 * c[1] / n, c[2], 100.0 * c[2] / n,
         c[3], 100.0 * c[3] / n, c[4], 100.0 * c[4] / n))
a12, a34 = c[1] + c[2], c[3] + c[4]
print('  1+2 = %d (%.1f%%)   3+4 = %d (%.1f%%)   均顺位 %.3f'
      % (a12, 100.0 * a12 / n, a34, 100.0 * a34 / n,
         sum(r['rank'] for r in rows) / n))
print('  验收：①1>4 %s  ②2>3 %s  ③1+2>3+4 %s'
      % ('✅' if c[1] > c[4] else '❌',
         '✅' if c[2] > c[3] else '❌',
         '✅' if a12 > a34 else '❌'))
