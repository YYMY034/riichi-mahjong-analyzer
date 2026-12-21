# -*- coding: utf-8 -*-
"""_diag_seat_lock_lag.py —— ★10/26~10/28 凹陷第一嫌疑：座位锁定变晚了★

背景
----
`_diag_new_lines.py` 显示 10/26 座位逻辑被重写：
  · 旧：`我的座位=待定（起手张数与庄家座位矛盾）`
  · 新：`我的座位=待定（my_seat尚未确认，等首次摸牌锁定）` + `新局状态: my_seat=N 已锁定（首次带牌摸牌/AuthGame/庄家N张）`

同一天非庄家和了率从 29.0% 掉到 18.3%（10/28 只有 8.0%），而放铳不动。

本脚本量一个能直接解释"手变慢"的量：
**从「对局初始化」到「座位真正锁定」之间，我打了几张牌？**
打牌张数 = 我的巡目数 = 那段"不知道自己是谁"的时间。

判据
----
  · 锁定行 = `已锁定` / `座位兜底识别: my_seat = N` / `座位识别: my_seat = N`
  · 我方出牌 = `🃏 [雀魂] 玩家M出牌`，M 由锚点（摸牌后第一次出牌）确定
  · 逐日给出：锁定前我方出牌数的中位/均值/分位；从未锁定的比例
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from result_metrics import scan_session, resolve_seats

RE_NR = 'ActionNewRound -> new_round'
RE_HU = 'ActionHule -> hule'
RE_NT = 'ActionNoTile -> notile'
RE_LJ = 'ActionLiuJu -> liuju'
RE_LOCK = re.compile(r'已锁定|座位兜底识别: my_seat\s*=\s*\d|座位识别: my_seat\s*=\s*\d')
RE_INIT = '对局初始化'
RE_DISC = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌')
RE_ME = re.compile(r'📥 \[雀魂\] 摸牌')
RE_H14 = re.compile(r'🀄 手牌更新: 14张')


def kyoku_lags(path):
    """返回 [(是否锁定, 锁定前我方出牌数, 锁定前总事件数, 我方总出牌数)]"""
    d = json.load(io.open(path, encoding='utf-8'))
    out = []
    armed = False
    votes = Counter()
    has = False
    state = {'seen_init': False, 'n_ev_after': 0,
             'my_disc_before': 0, 'my_disc_total': 0, 'lock_n_ev': None}

    def flush():
        if not has:
            return
        locked = (not state['seen_init']) or (state['lock_n_ev'] is not None)
        out.append((locked, state['my_disc_before'],
                    state['lock_n_ev'], state['my_disc_total']))

    def reset():
        return {'seen_init': False, 'n_ev_after': 0,
                'my_disc_before': 0, 'my_disc_total': 0, 'lock_n_ev': None}

    for e in d['events']:
        m = ((e.get('details') or {}).get('message') or '')
        if RE_NR in m:
            flush()
            has = True
            state = reset()
            armed = False
            votes = Counter()
            continue
        if not has:
            continue
        if RE_HU in m or RE_NT in m or RE_LJ in m:
            continue
        if RE_INIT in m:
            state['seen_init'] = True
            continue
        if state['seen_init'] and state['lock_n_ev'] is None and RE_LOCK.search(m):
            state['lock_n_ev'] = state['n_ev_after']

        md = RE_DISC.search(m)
        if md:
            s = int(md.group(1))
            if armed:
                votes[s] += 1
                armed = False
            if state['seen_init'] and votes:
                best = votes.most_common(1)[0][0]
                if s == best:
                    state['my_disc_total'] += 1
                    if state['lock_n_ev'] is None:
                        state['my_disc_before'] += 1
        if RE_ME.search(m) or RE_H14.search(m):
            armed = True
        if state['seen_init']:
            state['n_ev_after'] += 1
    flush()
    return out


def main():
    from result_metrics import scan_session, resolve_seats, judge
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    per_day = defaultdict(list)
    mismatch = 0
    for lp in files:
        day = os.path.basename(lp).split('_')[1]
        lags = kyoku_lags(lp)
        ms = scan_session(lp)
        resolve_seats(ms)
        flat = [k for mt in ms for k in mt['kyokus']]
        if len(lags) != len(flat):
            mismatch += 1
            continue
        for lag_row, k in zip(lags, flat):
            r = judge(k)
            won = r['res'] in ('me_ron', 'me_tsumo')
            di = r['res'] == 'me_deal_in'
            per_day[day].append(tuple(lag_row) + (won, di))
    if mismatch:
        print('!! 局数不一致的文件: %d（已跳过）' % mismatch)

    print('=' * 92)
    print('座位"锁定滞后"体检：从对局初始化到座位锁定，我打了几张牌')
    print('=' * 92)
    print('\n%-9s %6s %8s %9s %9s %8s' % ('日期', '局', '从未锁定', '锁定前中位', '锁定前均值', '>=2张占比'))
    for day in sorted(per_day):
        rows = per_day[day]
        n = len(rows)
        never = sum(1 for r in rows if not r[0])
        befores = sorted(r[1] for r in rows if r[0])
        med = befores[len(befores) // 2] if befores else 0
        mean = sum(befores) / len(befores) if befores else 0
        ge2 = sum(1 for b in befores if b >= 2)
        print('%-9s %6d %8d %9d %9.2f %8.1f%%'
              % (day, n, never, med, mean, 100.0 * ge2 / len(befores) if befores else 0))

    print('\n【按 10/26 分界汇总】')
    for lab, sel in (('10/21~10/25', lambda d: d <= '20261025'),
                     ('10/26~10/29', lambda d: d >= '20261026')):
        rows = [r for d in per_day if sel(d) for r in per_day[d]]
        if not rows:
            continue
        never = sum(1 for r in rows if not r[0])
        befores = [r[1] for r in rows if r[0]]
        print('  %-12s n=%4d  从未锁定 %3d (%.1f%%)  锁定前均值 %.2f 张  >=1张 %.1f%%  >=2张 %.1f%%'
              % (lab, len(rows), never, 100.0 * never / len(rows),
                 sum(befores) / len(befores) if befores else 0,
                 100.0 * sum(1 for b in befores if b >= 1) / len(befores) if befores else 0,
                 100.0 * sum(1 for b in befores if b >= 2) / len(befores) if befores else 0))

    # ── ★同日对照：lag=0 vs lag>=1★（比跨日强得多）──
    print('\n【★同日对照：座位锁定前打 0 张 vs >=1 张★】')
    import math

    def two_prop(s1, n1, s2, n2):
        if not n1 or not n2:
            return 0.0, 0.0, 0.0, 0.0
        p1, p2 = s1 / float(n1), s2 / float(n2)
        se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
        return p1, p2, se, ((p2 - p1) / se if se else 0.0)

    for day in sorted(per_day):
        rows = per_day[day]
        a = [r for r in rows if r[0] and r[1] == 0]
        b = [r for r in rows if r[0] and r[1] >= 1]
        if len(a) < 20 or len(b) < 10:
            print('  %s  样本不足（lag0=%d lag1+=%d）' % (day, len(a), len(b)))
            continue
        aw = sum(1 for r in a if r[4])
        bw = sum(1 for r in b if r[4])
        ad = sum(1 for r in a if r[5])
        bd = sum(1 for r in b if r[5])
        p1, p2, se, t = two_prop(aw, len(a), bw, len(b))
        q1, q2, se2, t2 = two_prop(ad, len(a), bd, len(b))
        print('  %s  lag=0 n=%3d 和了 %5.1f%% ｜ lag>=1 n=%3d 和了 %5.1f%% '
              '差 %+6.2fpp t=%5.2f ｜ 放铳 %5.1f%% vs %5.1f%% (t=%.2f)'
              % (day, len(a), 100 * p1, len(b), 100 * p2, 100 * (p2 - p1), t,
                 100.0 * ad / len(a), 100.0 * bd / len(b), t2))
    print('=' * 92)


if __name__ == '__main__':
    main()
