# -*- coding: utf-8 -*-
"""_diag_seat_truth.py —— 拿"程序自己锁定的座位"当标尺，量众数法错了几成

三个独立来源：
  S1 `新局状态: my_seat=N`            ← 旧实现唯一用的，待定局写的是默认值（=庄家）
  S2 `座位兜底识别 / 座位识别: my_seat = N` ← 程序在首次带牌摸牌时**真正锁定**的座位
  S3 `自动设置: 自风[X] 场风[Y] 庄家[σ]`   ← 由自风/场风反推，与 S2 互相独立

判据全部自己算，不看结论：
  A. S2/S3 互相一致率（两个独立来源，若高度一致 ⇒ 可信）
  B. 众数（旧实现）与 S2 的一致率
  C. 换成 S2 后，`hora == my_seat` 的次数是否从 0 变成"约 1/4 的和了" ← 决定性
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
    rows = []
    for lp in files:
        ms = scan_session(lp)
        resolve_seats(ms)
        for mt in ms:
            for k in mt['kyokus']:
                rows.append(k)

    print('=' * 88)
    print('座位三来源交叉校验 ｜ %d 局' % len(rows))
    print('=' * 88)

    def s2(k):
        return k['seat_locks'][-1] if k['seat_locks'] else None

    def s3(k):
        return k['seat_autoset']

    both = [k for k in rows if s2(k) is not None and s3(k) is not None]
    same = sum(1 for k in both if s2(k) == s3(k))
    print('\n【A】S2(锁定行) vs S3(自风反推)：可比 %d 局，一致 %d 局 = %.2f%%'
          % (len(both), same, 100.0 * same / len(both)))
    dis = [k for k in both if s2(k) != s3(k)]
    print('    不一致 %d 局，样例（S2 / S3 / 庄家 / 场风 / 待定）：' % len(dis))
    for k in dis[:8]:
        print('      %s / %s / dealer=%s / %s / pending=%s'
              % (s2(k), s3(k), k['dealer'], k['bakaze'], k['seat_pending']))

    has2 = [k for k in rows if s2(k) is not None]
    print('\n【B】S2 覆盖 %d/%d = %.1f%%'
          % (len(has2), len(rows), 100.0 * len(has2) / len(rows)))
    agree = sum(1 for k in has2 if k['my_seat'] == s2(k))
    print('    旧实现（众数）与 S2 一致：%d/%d = %.2f%%'
          % (agree, len(has2), 100.0 * agree / len(has2)))

    fx = [k for k in rows if k['seat_fixed']]
    fx2 = [k for k in fx if s2(k) is not None]
    print('\n    ★只看 seat_fixed=1 的 %d 局（其中 %d 有 S2）★'
          % (len(fx), len(fx2)))
    if fx2:
        ag = sum(1 for k in fx2 if k['my_seat'] == s2(k))
        print('    众数与 S2 一致：%d/%d = %.2f%%  ⇒ **错 %.2f%%**'
              % (ag, len(fx2), 100.0 * ag / len(fx2),
                 100.0 * (len(fx2) - ag) / len(fx2)))

    print('\n【C】★决定性判据：hora == my_seat 的次数★')
    for tag, f in (('旧：众数座位', lambda k: k['my_seat']),
                   ('新：S2 锁定座位', s2)):
        for grp, sel in (('fixed=1', lambda k: k['seat_fixed']),
                         ('fixed=0', lambda k: not k['seat_fixed'])):
            ks = [k for k in rows if sel(k)]
            num = [k for k in ks if isinstance(k['hora'], int)]
            hit = [k for k in num if f(k) is not None and k['hora'] == f(k)]
            print('    %-16s %-8s  和了(数字) %4d  其中 == 我 %3d (%5.2f%%)'
                  % (tag, grp, len(num), len(hit),
                     100.0 * len(hit) / len(num) if num else 0.0))

    print('\n【D】若我实际上和了却被记成"别人"，则命中率应≈我的真实和了率')
    print('    固定 my_seat 后，`hora==me` 占比应接近 26%（对照组的和了率）')


if __name__ == '__main__':
    main()
