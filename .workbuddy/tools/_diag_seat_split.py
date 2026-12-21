# -*- coding: utf-8 -*-
"""_diag_seat_split.py —— 那 65 场"一场内两个座位值"的到底是什么

若座位的序列是 [0,0,0,0,2,2,2,2]，且场风从 東 跳到 東（honba 归 0 / bakaze 回退），
说明**两场被并成了一场** ⇒ 众数会从 A 场借到 B 场头上。
若序列是单场内 東1→南4 而座位变了 ⇒ 座位确实会变，众数法本身就是错的。

判据：看 bakaze/honba/dealer 的序列是否"重新开始过一次"。
"""
from __future__ import annotations

import glob
import io
import json
import os
import sys
from collections import Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from result_metrics import scan_session, RE_MATCH_START, RE_GAME_END, RE_NEWROUND

_ORDER = {'東': 0, '南': 1, '西': 2, '北': 3}


def main():
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    two = []
    for lp in files:
        base = os.path.basename(lp)
        d = json.load(io.open(lp, encoding='utf-8'))
        evs = d.get('events') or []
        n_ms = sum(1 for e in evs
                   if RE_MATCH_START in (((e.get('details') or {}).get('message') or '')))
        ml = [(i, ((e.get('details') or {}).get('message') or ''))
              for i, e in enumerate(evs)
              if RE_MATCH_START in (((e.get('details') or {}).get('message') or ''))]
        matches = scan_session(lp)
        for mi, mt in enumerate(matches):
            ks = mt['kyokus']
            cand = [k['seat_states'][-1] if k['seat_states'] else None for k in ks]
            trusted = [c for k, c in zip(ks, cand)
                       if c is not None and not k['seat_pending']]
            if len(set(trusted)) >= 2:
                two.append((base, mi, n_ms, ks, cand))

    print('=' * 90)
    print('"一场内出现 ≥2 个座位值" 的场：共 %d 个' % len(two))
    print('=' * 90)

    has_pend = 0
    for base, mi, n_ms, ks, cand in two[:12]:
        print('\n%s  场#%d  局数=%d  (文件内 match_start=%d)'
              % (base, mi, len(ks), n_ms))
        seq = []
        for i, k in enumerate(ks):
            seq.append('%s%d-%d/%s%s'
                       % (k['bakaze'], (k['dealer'] or 0) + 1, k['honba'],
                          '待' if k['seat_pending'] else str(cand[i]),
                          '' if not k['seat_pending'] else '(c=%s)' % cand[i]))
        print('   ' + '  '.join(seq))
        # 场风/本场是否"重置"过
        rz = [(i, ks[i]['bakaze'], ks[i]['honba']) for i in range(1, len(ks))
              if ks[i]['bakaze'] == '東' and ks[i - 1]['bakaze'] != '東']
        if rz:
            print('   ★场风回退到東的位置：%s ⇒ 疑似两场合并' % rz)
    if len(two) > 12:
        print('\n...（只显示前 12 个）')

    print('\n' + '-' * 90)
    for base, mi, n_ms, ks, cand in two:
        if any(k['seat_pending'] or c is None for k, c in zip(ks, cand)):
            has_pend += 1
    print('这 %d 个里面，**含待定局**的：%d 个' % (len(two), has_pend))
    print('（只有含待定局的场才会把众数错误传导到 seat_fixed=1 的局上）')
    print('=' * 90)


if __name__ == '__main__':
    main()
