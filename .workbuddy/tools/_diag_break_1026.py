# -*- coding: utf-8 -*-
"""_diag_break_1026.py —— 10/25 vs 10/26 断点：和了率/放铳率/净差 前后对比。

发现（r57.66）：文本口径 10/21~10/25 和了 27.29%，10/26~10/29 和了 21.54%，
z=+3.19。本脚本把三项指标 + 场内聚类校正后的 z 一起报出来，
并检查这个断点是不是「场」层面的（即同一场内一致，还是跨场跳变）。
"""
from __future__ import annotations
import glob, os, re, sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import result_metrics as RM

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')


def day_of(p):
    m = re.search(r'replay_(\d{8})_', os.path.basename(p))
    return m.group(1) if m else '?'


def z2(p1, n1, p2, n2):
    P = (p1 * n1 + p2 * n2) / (n1 + n2)
    se = (P * (1 - P) * (1.0 / n1 + 1.0 / n2)) ** 0.5
    return (p1 - p2) / se if se else 0.0


def main():
    by = defaultdict(Counter)
    match_level = []      # 每场：和了数/局数/放铳数
    for p in sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json'))):
        day = day_of(p)
        ms = RM.scan_session(p)
        RM.resolve_seats(ms)
        for mt in ms:
            c = Counter()
            for k in mt['kyokus']:
                r = RM.judge(k)
                c['n'] += 1
                if r['res'] in ('me_tsumo', 'me_ron'):
                    c['h'] += 1
                elif r['res'] == 'me_deal_in':
                    c['d'] += 1
                elif r['res'] == 'ryukyoku':
                    c['ry'] += 1
            by[day].update(c)
            c['day'] = day
            match_level.append(c)

    print('=' * 88)
    print('A. 逐日（文本口径）')
    print('=' * 88)
    print(f'{"日期":>10s} {"局":>5s} {"和":>4s} {"铳":>4s} {"流":>4s} {"和了率":>7s} {"放铳率":>7s} {"净差pp":>8s}')
    for day in sorted(by):
        c = by[day]
        n = c['n']
        print(f'{day:>10s} {n:>5d} {c["h"]:>4d} {c["d"]:>4d} {c["ry"]:>4d} '
              f'{100.0*c["h"]/n:>6.2f}% {100.0*c["d"]/n:>6.2f}% {100.0*(c["h"]-c["d"])/n:>+7.2f}')

    A, B = Counter(), Counter()
    for day in sorted(by):
        (A if day <= '20261025' else B).update(by[day])
    print()
    print('=' * 88)
    print('B. 断点对比（10/21~10/25  vs  10/26~10/29）')
    print('=' * 88)
    for lbl, c in (('10/21-25', A), ('10/26-29', B)):
        n = c['n']
        print(f'  {lbl}: {n:>5d} 局  和了 {100.0*c["h"]/n:6.2f}%  '
              f'放铳 {100.0*c["d"]/n:6.2f}%  流局 {100.0*c["ry"]/n:6.2f}%  '
              f'净差 {100.0*(c["h"]-c["d"])/n:+6.2f}pp')
    print()
    print(f'  和了率 z = {z2(A["h"]/A["n"], A["n"], B["h"]/B["n"], B["n"]):+.2f}')
    print(f'  放铳率 z = {z2(A["d"]/A["n"], A["n"], B["d"]/B["n"], B["n"]):+.2f}')
    print(f'  流局率 z = {z2(A["ry"]/A["n"], A["n"], B["ry"]/B["n"], B["n"]):+.2f}')

    print()
    print('=' * 88)
    print('C. 场内聚类校正（把「场」当独立单位做加权）')
    print('=' * 88)
    for lbl, lo, hi in (('10/21-25', '20261001', '20261025'), ('10/26-29', '20261026', '20261031')):
        g = [m for m in match_level if lo <= m['day'] <= hi]
        if not g:
            continue
        nm = len(g)
        k = sum(m['n'] for m in g)
        h = sum(m['h'] for m in g)
        p = h / k
        # 场级比例的经验方差 / 二项方差 ⇒ 设计效应
        per = [m['h'] / m['n'] for m in g if m['n']]
        mu = sum(per) / len(per)
        emp = sum((x - mu) ** 2 for x in per) / max(1, len(per) - 1)
        binom = p * (1 - p) / (k / nm)
        deff = emp / binom if binom else 0
        print(f'  {lbl}: {nm} 场 / {k} 局   和了 {100*p:.2f}%   '
              f'场级设计效应 {deff:.2f}  ⇒ 校正后有效 n ≈ {k/deff:.0f}')
    # 用设计效应重算 z
    g1 = [m for m in match_level if m['day'] <= '20261025']
    g2 = [m for m in match_level if m['day'] >= '20261026']
    deffs = []
    for g in (g1, g2):
        k = sum(m['n'] for m in g)
        nm = len(g)
        p = sum(m['h'] for m in g) / k
        per = [m['h'] / m['n'] for m in g if m['n']]
        mu = sum(per) / len(per)
        emp = sum((x - mu) ** 2 for x in per) / max(1, len(per) - 1)
        binom = p * (1 - p) / (k / nm)
        deffs.append(emp / binom if binom else 1.0)
    deff = max(1.0, sum(deffs) / 2)
    p1 = A['h'] / A['n']; p2 = B['h'] / B['n']
    P = (A['h'] + B['h']) / (A['n'] + B['n'])
    se_c = (P * (1 - P) * (deff / A['n'] + deff / B['n'])) ** 0.5
    print(f'  ⇒ 设计效应均值 {deff:.2f}，和了率 z(校正) = {(p1-p2)/se_c:+.2f}')


if __name__ == '__main__':
    main()
