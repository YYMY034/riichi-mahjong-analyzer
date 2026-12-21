# -*- coding: utf-8 -*-
"""_diag_seat_strat.py —— 分层：seat_fixed 是不是在替"第 0 局"背锅

上一版结论（"座位修正导致和了腰斩"）已被推翻：众数与程序自己锁定的座位
一致 98.92%。同时 224/277 的待定局都在场内第 0 局。
⇒ 必须做 2×2 分层：{第 0 局 / 非第 0 局} × {待定 / 非待定}，否则分不清是
"待定"的锅还是"首局"的锅。
"""
from __future__ import annotations

import glob
import math
import os
import sys
from collections import Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from result_metrics import scan_session, resolve_seats, judge


def wilson(s, n):
    if not n:
        return 0.0, 0.0
    p = s / float(n)
    z = 1.96
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - r) / d, (c + r) / d


def two_prop(s1, n1, s2, n2):
    p1, p2 = s1 / float(n1), s2 / float(n2)
    se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    return p1, p2, se, ((p2 - p1) / se if se else 0.0)


def main():
    rows = []
    for lp in sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json'))):
        ms = scan_session(lp)
        resolve_seats(ms)
        for mt in ms:
            for k in mt['kyokus']:
                r = judge(k)
                r['first'] = (k['kyoku_idx'] == 0)
                r['fixed'] = bool(k.get('seat_fixed'))
                rows.append(r)

    print('=' * 92)
    print('2×2 分层：{第0局, 非第0局} × {待定, 非待定}   n=%d' % len(rows))
    print('=' * 92)

    cells = {}
    for f in (True, False):
        for x in (True, False):
            sel = [r for r in rows if r['first'] == f and r['fixed'] == x]
            n = len(sel)
            w = sum(1 for r in sel if r['res'] in ('me_ron', 'me_tsumo'))
            d = sum(1 for r in sel if r['res'] == 'me_deal_in')
            ry = sum(1 for r in sel if r['res'] == 'ryukyoku')
            cells[(f, x)] = (n, w, d, ry)
            lo, hi = wilson(w, n)
            print('  %-8s %-8s n=%4d  和了 %5.1f%% CI[%4.1f,%4.1f]  放铳 %5.1f%%  流局 %4.1f%%'
                  % ('第0局' if f else '非第0局', '待定' if x else '非待定',
                     n, 100.0 * w / n, 100 * lo, 100 * hi,
                     100.0 * d / n, 100.0 * ry / n))

    print('\n【A】★控制"第0局"后，待定 vs 非待定 的和了率差★')
    for f in (True, False):
        a = cells[(f, True)]
        b = cells[(f, False)]
        p1, p2, se, t = two_prop(a[1], a[0], b[1], b[0])
        print('  %-8s 待定 %5.1f%%  vs 非待定 %5.1f%%  差 %+6.2fpp  t=%6.2f  %s'
              % ('第0局' if f else '非第0局', 100 * p1, 100 * p2, 100 * (p2 - p1), t,
                 '★显著★' if abs(t) >= 2 else '分辨不出'))

    print('\n【B】★控制"待定"后，第0局 vs 非第0局 的和了率差★')
    for x in (True, False):
        a = cells[(True, x)]
        b = cells[(False, x)]
        p1, p2, se, t = two_prop(a[1], a[0], b[1], b[0])
        print('  %-8s 第0局 %5.1f%%  vs 非第0局 %5.1f%%  差 %+6.2fpp  t=%6.2f  %s'
              % ('待定' if x else '非待定', 100 * p1, 100 * p2, 100 * (p2 - p1), t,
                 '★显著★' if abs(t) >= 2 else '分辨不出'))

    print('\n【C】总体（不分层，即上一轮报的数）')
    a = cells[(True, True)]; b = cells[(False, True)]
    c = cells[(True, False)]; d = cells[(False, False)]
    T = (a[0] + b[0], a[1] + b[1], a[2] + b[2], a[3] + b[3])
    N = (c[0] + d[0], c[1] + d[1], c[2] + d[2], c[3] + d[3])
    p1, p2, se, t = two_prop(T[1], T[0], N[1], N[0])
    print('  待定 %5.2f%% (n=%d)  vs 非待定 %5.2f%% (n=%d)  差 %+6.2fpp t=%.2f'
          % (100 * p1, T[0], 100 * p2, N[0], 100 * (p2 - p1), t))

    print('\n【D】"第0局"本身的和了率（不分待定）')
    f0 = [r for r in rows if r['first']]
    f1 = [r for r in rows if not r['first']]
    for lab, sel in (('第0局', f0), ('非第0局', f1)):
        n = len(sel)
        w = sum(1 for r in sel if r['res'] in ('me_ron', 'me_tsumo'))
        print('  %-8s n=%4d  和了 %5.1f%%' % (lab, n, 100.0 * w / n))
    p1, p2, se, t = two_prop(sum(1 for r in f0 if r['res'] in ('me_ron', 'me_tsumo')),
                             len(f0),
                             sum(1 for r in f1 if r['res'] in ('me_ron', 'me_tsumo')),
                             len(f1))
    print('  差 %+6.2fpp  t=%6.2f  %s' % (100 * (p2 - p1), t,
                                        '★显著★' if abs(t) >= 2 else '分辨不出'))
    print('=' * 92)


if __name__ == '__main__':
    main()
