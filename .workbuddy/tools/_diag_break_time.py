# -*- coding: utf-8 -*-
"""_diag_break_time.py —— 把和了率断点定位到「文件/小时」级别。

r57.66：10/21-25 和了 27.29% → 10/26-29 21.54%（z=+3.19，聚类校正 +3.02）。
本脚本按 replay 文件名的时间戳（= 会话开始时刻）排序，输出滚动和了率，
看断点是「10/26 某个时刻的硬切」还是「几天内渐降」。
"""
from __future__ import annotations
import glob, os, re, sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import result_metrics as RM

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')


def main():
    rows = []
    for p in sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json'))):
        m = re.search(r'replay_(\d{8})_(\d{6})', os.path.basename(p))
        day, hm = m.group(1), m.group(2)
        ms = RM.scan_session(p)
        RM.resolve_seats(ms)
        c = Counter()
        for mt in ms:
            for k in mt['kyokus']:
                r = RM.judge(k)
                c['n'] += 1
                if r['res'] in ('me_tsumo', 'me_ron'):
                    c['h'] += 1
                elif r['res'] == 'me_deal_in':
                    c['d'] += 1
        rows.append((day, hm, c['n'], c['h'], c['d'], os.path.basename(p)))
    rows.sort()
    print(f'{"日期":>9} {"时刻":>7} {"局":>4} {"和":>3} {"铳":>3} {"和了率":>7} {"放铳率":>7}')
    # 逐文件
    for day, hm, n, h, d, _ in rows:
        if n == 0:
            continue
        print(f'{day:>9} {hm:>7} {n:>4d} {h:>3d} {d:>3d} {100.0*h/n:>6.1f}% {100.0*d/n:>6.1f}%')

    # 累计滚动
    print()
    print('=' * 78)
    print('累计（按时间顺序）')
    print('=' * 78)
    cn = ch = cd = 0
    for day, hm, n, h, d, _ in rows:
        cn += n; ch += h; cd += d
        if cn >= 200:
            print(f'  截至 {day} {hm}  局 {cn:>5d}  和了 {100.0*ch/cn:5.2f}%  放铳 {100.0*cd/cn:5.2f}%  '
                  f'净差 {100.0*(ch-cd)/cn:+5.2f}pp')

    # 逐小时
    print()
    print('=' * 78)
    print('逐小时')
    print('=' * 78)
    byh = defaultdict(Counter)
    for day, hm, n, h, d, _ in rows:
        k = f'{day} {hm[:2]}时'
        byh[k]['n'] += n; byh[k]['h'] += h; byh[k]['d'] += d
    for k in sorted(byh):
        c = byh[k]
        if c['n'] < 15:
            continue
        print(f'  {k}  局 {c["n"]:>4d}  和了 {100.0*c["h"]/c["n"]:5.1f}%  '
              f'放铳 {100.0*c["d"]/c["n"]:5.1f}%  净差 {100.0*(c["h"]-c["d"])/c["n"]:+5.1f}pp')


if __name__ == '__main__':
    main()
