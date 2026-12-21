# -*- coding: utf-8 -*-
"""_diag_split_at.py <cut_iso> —— 在任意时刻做两段对比（和了率/放铳率/流局率）。

用法：python _diag_split_at.py 2026-10-26T19:28
"""
from __future__ import annotations
import glob, json, os, re, sys
from collections import Counter

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import result_metrics as RM

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')


def z2(p1, n1, p2, n2):
    P = (p1 * n1 + p2 * n2) / (n1 + n2)
    se = (P * (1 - P) * (1.0 / n1 + 1.0 / n2)) ** 0.5
    return (p1 - p2) / se if se else 0.0


def main():
    cut = sys.argv[1]
    A, B = Counter(), Counter()
    for p in sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json'))):
        d = json.load(open(p, encoding='utf-8'))
        ev = d.get('events') or []
        # 按事件时间把该文件切成前后两段，分别跑 scan
        # 简化：用每局第一帧时间戳判定归属
        ms = RM.scan_session(p)
        RM.resolve_seats(ms)
        # 建立 局 → 起始时间
        starts = []
        for e in ev:
            m = ((e.get('details') or {}).get('message') or '')
            if 'ActionNewRound -> new_round' in m:
                starts.append(e.get('timestamp') or '')
        i = 0
        for mt in ms:
            for k in mt['kyokus']:
                ts = starts[i] if i < len(starts) else ''
                i += 1
                r = RM.judge(k)
                c = A if ts < cut else B
                c['n'] += 1
                if r['res'] in ('me_tsumo', 'me_ron'):
                    c['h'] += 1
                elif r['res'] == 'me_deal_in':
                    c['d'] += 1
                elif r['res'] == 'ryukyoku':
                    c['ry'] += 1
    print(f'cut = {cut}')
    print('=' * 90)
    for lbl, c in ((f'< {cut}', A), (f'>= {cut}', B)):
        n = c['n']
        if not n:
            print(f'  {lbl}: 0 局')
            continue
        print(f'  {lbl}: {n:>5d} 局   和了 {100.0*c["h"]/n:6.2f}%   放铳 {100.0*c["d"]/n:6.2f}%   '
              f'流局 {100.0*c["ry"]/n:6.2f}%   净差 {100.0*(c["h"]-c["d"])/n:+6.2f}pp')
    if A['n'] and B['n']:
        print()
        print(f'  和了率 z = {z2(A["h"]/A["n"], A["n"], B["h"]/B["n"], B["n"]):+.2f}')
        print(f'  放铳率 z = {z2(A["d"]/A["n"], A["n"], B["d"]/B["n"], B["n"]):+.2f}')
        print(f'  流局率 z = {z2(A["ry"]/A["n"], A["n"], B["ry"]/B["n"], B["n"]):+.2f}')


if __name__ == '__main__':
    main()
