# -*- coding: utf-8 -*-
"""按 session 拆分「和率/放铳率/被自摸率」，用 score_history 的 delta（最可靠）。"""
import collections, glob, json, os, sys
sys.stdout.reconfigure(encoding='utf-8')

DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'


def last_game_slice(sh):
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


by = collections.OrderedDict()
for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
    try:
        d = json.load(open(p, encoding='utf-8'))
    except Exception:
        continue
    if d.get('final_rank') is None:
        continue
    k = (d.get('session_start') or '')[:19]
    A = by.setdefault(k, dict(n=0, rnd=0, win=0, deal=0, tsu=0, draw=0,
                              other=0, pt=0, rk=[]))
    A['n'] += 1
    A['pt'] += int(d['final_point']) - 25000
    A['rk'].append(int(d['final_rank']))
    sh = d.get('score_history') or []
    me = d.get('my_seat_no')
    a, b = last_game_slice(sh)
    cur = False
    for s in sh[a:b]:
        t = s.get('tag')
        if t == 'new_round':
            cur = True
        elif t in ('hule', 'liuju'):
            if not cur:
                continue
            cur = False
            A['rnd'] += 1
            if t == 'liuju':
                A['draw'] += 1
                continue
            dl = s.get('delta') or []
            v = dl[me] if me is not None and me < len(dl) else 0
            if v > 0:
                A['win'] += 1
            elif v < 0:
                if sum(1 for x in dl if x < 0) == 1:
                    A['deal'] += 1
                else:
                    A['tsu'] += 1
            else:
                A['other'] += 1

print('%-10s %-20s %4s %5s | %6s %6s %6s %6s %6s | 顺位' % (
    '日期', 'session', '场', '局', '和率', '放铳', '被摸', '别家', '流局'))
print('-' * 108)
T = collections.Counter()
for k in by:
    A = by[k]
    r = max(1, A['rnd'])
    print('%-10s %-20s %4d %5d | %5.1f%% %5.1f%% %5.1f%% %5.1f%% %5.1f%% | %s'
          % (DAY, k, A['n'], A['rnd'],
             100.0 * A['win'] / r, 100.0 * A['deal'] / r, 100.0 * A['tsu'] / r,
             100.0 * A['other'] / r, 100.0 * A['draw'] / r,
             ''.join(map(str, A['rk']))))
    for key in ('n', 'rnd', 'win', 'deal', 'tsu', 'other', 'draw', 'pt'):
        T[key] += A[key]
r = max(1, T['rnd'])
print('-' * 108)
print('%-10s %-20s %4d %5d | %5.1f%% %5.1f%% %5.1f%% %5.1f%% %5.1f%% | 净%+d'
      % (DAY, '合计', T['n'], T['rnd'], 100.0 * T['win'] / r,
         100.0 * T['deal'] / r, 100.0 * T['tsu'] / r,
         100.0 * T['other'] / r, 100.0 * T['draw'] / r, T['pt']))
