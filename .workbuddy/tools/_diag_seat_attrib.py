# -*- coding: utf-8 -*-
"""_diag_seat_attrib.py —— 决定性问题：seat_fixed=1 的局里，"我"到底有没有被写成"玩家N"

judge() 里两套归属口径不一样：
    和了  : `who == 'ME'`            ← 只认日志文字里的"我"
    放铳  : `last_discard == my_seat` ← 认座位号
于是「和了腰斩、放铳一分不差」唯一自洽的解释是：
**待定局的日志没有把我的和了写成"我"，而写成了"玩家N"**，
于是我和了被记到别人头上；放铳走座位号，反而没受影响。

本诊断直接数：
  A. seat_fixed=1 的局里，hora 是 'ME' 还是 int？
  B. int 的那些，值等不等于修正后的 my_seat？（等于 ⇒ 那就是我，判据漏了）
  C. 对照组 seat_fixed=0 的同样两个数。
  D. 若把 `who == my_seat` 也算成"我"，两组的和了率差还剩多少。
"""
from __future__ import annotations

import glob
import os
import sys
from collections import Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from result_metrics import scan_session, resolve_seats


def main():
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    groups = {0: [], 1: []}
    for lp in files:
        base = os.path.basename(lp)
        matches = scan_session(lp)
        resolve_seats(matches)
        for mt in matches:
            for k in mt['kyokus']:
                groups[1 if k.get('seat_fixed') else 0].append(k)

    print('=' * 90)
    print('和了归属口径体检')
    print('=' * 90)

    for g in (1, 0):
        ks = groups[g]
        n = len(ks)
        me = sum(1 for k in ks if k['hora'] == 'ME')
        num = [k for k in ks if isinstance(k['hora'], int)]
        eq = [k for k in num if k['my_seat'] is not None
              and k['hora'] == k['my_seat']]
        ne = [k for k in num if k['my_seat'] is not None
              and k['hora'] != k['my_seat']]
        nomy = [k for k in ks if k['my_seat'] is None]
        print('\n【seat_fixed=%d】%d 局' % (g, n))
        print('  和了记成"ME"      : %4d  (%5.2f%%)' % (me, 100.0 * me / n))
        print('  和了记成数字       : %4d  (%5.2f%%)' % (len(num), 100.0 * len(num) / n))
        print('    ├ 数字 == 我的座位: %4d  (%5.2f%%)  ← ★应该是"我和了"★'
              % (len(eq), 100.0 * len(eq) / n))
        print('    └ 数字 != 我的座位: %4d  (%5.2f%%)' % (len(ne), 100.0 * len(ne) / n))
        print('  my_seat 为 None    : %4d' % len(nomy))
        print('  ⇒ 现口径和了率 %.2f%%   ｜  并入口径（ME + 数字==我）%.2f%%'
              % (100.0 * me / n, 100.0 * (me + len(eq)) / n))

    # 交叉：待定局里"数字==我"的，数字具体是几？
    ks1 = groups[1]
    eq = [k for k in ks1 if isinstance(k['hora'], int)
          and k['my_seat'] is not None and k['hora'] == k['my_seat']]
    print('\n【seat_fixed=1 中 hora==my_seat 的 %d 局，座位分布】' % len(eq))
    print('  ', dict(Counter(k['my_seat'] for k in eq)))
    print('【同组 hora 是数字但 != my_seat 的，hora 分布】')
    ne = [k for k in ks1 if isinstance(k['hora'], int)
          and k['my_seat'] is not None and k['hora'] != k['my_seat']]
    print('  ', dict(Counter(k['hora'] for k in ne)))
    print('【对照组 seat_fixed=0，hora 是数字的分布】')
    ks0 = groups[0]
    num0 = [k for k in ks0 if isinstance(k['hora'], int)]
    print('  ', dict(Counter(k['hora'] for k in num0)))

    print('\n' + '=' * 90)


if __name__ == '__main__':
    main()
