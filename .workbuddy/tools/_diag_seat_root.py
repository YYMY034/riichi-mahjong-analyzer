# -*- coding: utf-8 -*-
"""_diag_seat_root.py —— seat_fixed=1 的根因定位（只诊断，不改数据）

要回答三个问题（不许猜）：
  Q1 同一「场」里，非待定局的 my_seat 到底恒不恒定？
  Q2 待定局出现在场内第几局？如果几乎都在第 0 局，用同场众数本应是对的。
  Q3 切场有没有把两场混成一场（缺 match_start）？混了的话众数就来自别的牌局。

用法：python _diag_seat_root.py
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
from collections import Counter, defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from result_metrics import scan_session, RE_MATCH_START, RE_GAME_END


def main():
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    print('=' * 86)
    print('seat_fixed 根因诊断 ｜ %d 个 session 文件' % len(files))
    print('=' * 86)

    n_match = 0
    n_kyoku = 0
    # Q1
    homog = Counter()            # trusted 集合里有几个不同值
    mode_conf = []               # (size_of_best, size_of_second) 用于看众数有多确定
    # Q2
    pending_at = Counter()       # 待定局的 kyoku_idx
    pend_with_trusted = Counter()
    # Q3
    big_match = []
    no_start_kyoku = 0

    for lp in files:
        base = os.path.basename(lp)
        # 计数 match_start / game_end
        d = json.load(io.open(lp, encoding='utf-8'))
        evs = d.get('events') or []
        n_ms = sum(1 for e in evs
                   if RE_MATCH_START in (((e.get('details') or {}).get('message') or '')))
        n_ge = sum(1 for e in evs
                   if RE_GAME_END in (((e.get('details') or {}).get('message') or '')))

        matches = scan_session(lp)
        # 第一个 match 之前有没有局（说明文件开头没有 match_start）
        for mi, mt in enumerate(matches):
            ks = mt['kyokus']
            n_match += 1
            n_kyoku += len(ks)
            cand = [k['seat_states'][-1] if k['seat_states'] else None for k in ks]
            trusted = [c for k, c in zip(ks, cand)
                       if c is not None and not k['seat_pending']]
            homog[len(set(trusted))] += 1
            if trusted:
                cc = Counter(trusted).most_common(2)
                mode_conf.append((cc[0][1], cc[1][1] if len(cc) > 1 else 0,
                                  len(trusted)))
            if len(ks) > 10:
                big_match.append((base, mi, len(ks), n_ms, n_ge))
            for ki, k in enumerate(ks):
                if k['seat_pending'] or cand[ki] is None:
                    pending_at[ki] += 1
                    if k['seat_pending'] and not k['seat_states']:
                        pend_with_trusted['既有待定也无seat_states'] += 1
                    elif k['seat_pending']:
                        pend_with_trusted['写了待定但仍给了seat_states'] += 1
                    else:
                        pend_with_trusted['无seat_states(未写待定)'] += 1

    print('\n【规模】%d 场 / %d 局，场均 %.2f 局' % (n_match, n_kyoku, n_kyoku / n_match))

    print('\n【Q1】同一场内 trusted 座位的**不同取值个数**（1 = 恒定，符合"座位在一场内恒定"）')
    for k in sorted(homog):
        print('    %d 种取值 : %4d 场  (%.1f%%)'
              % (k, homog[k], 100.0 * homog[k] / n_match))

    print('\n【Q1b】众数有多确定（best / 2nd / 总数）')
    if mode_conf:
        full = sum(1 for b, s, n in mode_conf if b == n)
        tie = sum(1 for b, s, n in mode_conf if b == s and s > 0)
        print('    众数覆盖全场（无分歧） : %d 场 (%.1f%%)'
              % (full, 100.0 * full / len(mode_conf)))
        print('    best == 2nd（真平票）  : %d 场' % tie)

    print('\n【Q2】待定/缺失座位出现在场内第几局')
    for ki in sorted(pending_at):
        print('    kyoku_idx=%d : %4d 局' % (ki, pending_at[ki]))
    print('    合计 %d 局' % sum(pending_at.values()))
    print('    构成：')
    for k, v in pend_with_trusted.items():
        print('      %-28s %d' % (k, v))

    print('\n【Q3】单场超过 10 局的（疑似两场被合并，众数会来自别的牌局）')
    if big_match:
        for base, mi, n, n_ms, n_ge in big_match[:15]:
            print('    %s 场#%d  %d 局  (match_start=%d game_end=%d)'
                  % (base, mi, n, n_ms, n_ge))
        print('    ... 共 %d 个' % len(big_match))
    else:
        print('    无')

    print('\n' + '=' * 86)


if __name__ == '__main__':
    main()
