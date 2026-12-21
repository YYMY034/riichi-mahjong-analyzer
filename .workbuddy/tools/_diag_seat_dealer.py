# -*- coding: utf-8 -*-
"""_diag_seat_dealer.py —— 第三层控制：庄家

已确认两件事：
  ① 座位基本是对的（众数 vs 程序自锁 98.92% 一致）；
  ② `庄家=我` 在待定组只有 1.1%，对照组 30.8% ⇒ **待定 ⊂ "我不是庄家"**
     （判据原文："起手张数与庄家座位矛盾" —— 程序默认座位=庄家，只有起手 13 张才怀疑）

若"待定组和了率腰斩"完全由 `我不是庄家` 造成，那么**只在非庄家的局里比**，
两组差应大幅缩小甚至消失；若仍在，才说明另有机制。

庄家优势是实打实的（+1.5 番、同点庄家胜、连庄），所以这一层必须做。
"""
from __future__ import annotations

import glob
import math
import os
import sys

ROOT = os.path.abspath(os.path.join(ROOT0 := os.path.dirname(os.path.abspath(__file__)),
                                    '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from result_metrics import scan_session, resolve_seats, judge


def two_prop(s1, n1, s2, n2):
    if not n1 or not n2:
        return 0.0, 0.0, 0.0, 0.0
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
                r['fixed'] = bool(k.get('seat_fixed'))
                r['is_dealer'] = (k['dealer'] is not None
                                  and k['dealer'] == k['my_seat'])
                r['first'] = (k['kyoku_idx'] == 0)
                rows.append(r)

    def cell(sel):
        s = [r for r in rows if sel(r)]
        n = len(s)
        w = sum(1 for r in s if r['res'] in ('me_ron', 'me_tsumo'))
        d = sum(1 for r in s if r['res'] == 'me_deal_in')
        return n, w, d

    print('=' * 90)
    print('第三层控制：庄家  n=%d' % len(rows))
    print('=' * 90)

    print('\n【1】先在**非庄家**的局里比 待定 vs 非待定')
    for lab, sel in (('全部局', lambda r: not r['is_dealer']),
                     ('只看第0局', lambda r: not r['is_dealer'] and r['first']),
                     ('只看非第0局', lambda r: not r['is_dealer'] and not r['first'])):
        a = cell(lambda r, s=sel: s(r) and r['fixed'])
        b = cell(lambda r, s=sel: s(r) and not r['fixed'])
        if not a[0] or not b[0]:
            print('  %-12s 样本不足' % lab)
            continue
        p1, p2, se, t = two_prop(a[1], a[0], b[1], b[0])
        print('  %-12s 待定 %5.1f%%(n=%4d)  非待定 %5.1f%%(n=%4d)  差 %+6.2fpp t=%5.2f %s'
              % (lab, 100 * p1, a[0], 100 * p2, b[0], 100 * (p2 - p1), t,
                 '★显著★' if abs(t) >= 2 else '分辨不出'))

    print('\n【2】庄家自己的和了率（不分待定，验证"庄家优势"在这份数据里有多大）')
    a = cell(lambda r: r['is_dealer'])
    b = cell(lambda r: not r['is_dealer'])
    p1, p2, se, t = two_prop(a[1], a[0], b[1], b[0])
    print('  我是庄家 %5.1f%% (n=%4d)  我不是庄家 %5.1f%% (n=%4d)  差 %+6.2fpp t=%.2f'
          % (100 * p1, a[0], 100 * p2, b[0], 100 * (p2 - p1), t))
    print('  放铳：庄家 %5.1f%%  非庄家 %5.1f%%'
          % (100.0 * a[2] / a[0], 100.0 * b[2] / b[0]))

    print('\n【3】待定组的庄家构成（这就是"选择效应"的证据）')
    for f, lab in ((True, '待定'), (False, '非待定')):
        s = [r for r in rows if r['fixed'] == f]
        n = sum(1 for r in s if r['is_dealer'])
        print('  %-6s n=%4d  其中我是庄家 %3d = %5.1f%%' % (lab, len(s), n, 100.0 * n / len(s)))

    print('=' * 90)


if __name__ == '__main__':
    main()
