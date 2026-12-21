# -*- coding: utf-8 -*-
"""_diag_seat_anchor.py —— 用"我摸牌"这个动作反推我的座位（不依赖任何座位字段）

原理
----
`📥 [雀魂] 摸牌: X` 只在我摸牌时打印（25 个 session 里出现 4170 次，
而出牌事件 17895 次 ≈ 4 倍 ⇒ 恰好是"我的巡目"）。
紧接着的那条 `🃏 [雀魂] 玩家M出牌` 里的 M，就是**我**。

这条锚点完全不看 `my_seat` / `自风` / `庄家`，因此可以用来**判定别的方法对不对**。

输出
----
  A. 每局的多票结果与置信度（票数 / 总票数）
  B. 与现有三个来源（新局状态 / 座位兜底识别 / 众数）的一致率
  C. ★用新座位重算和了归属：`hora == 我的座位` 应出现约 1/4 的和了★
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
import sys
from collections import Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from result_metrics import scan_session, resolve_seats

RE_NEWROUND = 'ActionNewRound -> new_round'
RE_HULE = 'ActionHule -> hule'
RE_NOTILE = 'ActionNoTile -> notile'
RE_LIUJU = 'ActionLiuJu -> liuju'
RE_DRAW_ME = re.compile(r'📥 \[雀魂\] 摸牌')
RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌')
RE_HAND14 = re.compile(r'🀄 手牌更新: 14张')


def votes_by_kyoku(path):
    """返回 [Counter({seat: 票数})]，按局序。"""
    d = json.load(io.open(path, encoding='utf-8'))
    out = []
    cur = None
    armed = False        # 刚看到"我摸牌"或"我手牌 14 张"
    for e in d['events']:
        m = ((e.get('details') or {}).get('message') or '')
        if RE_NEWROUND in m:
            if cur is not None:
                out.append(cur)
            cur = Counter()
            armed = False
            continue
        if cur is None:
            continue
        if RE_HULE in m or RE_NOTILE in m or RE_LIUJU in m:
            continue
        if RE_DRAW_ME.search(m) or RE_HAND14.search(m):
            armed = True
            continue
        md = RE_DISCARD.search(m)
        if md and armed:
            cur[int(md.group(1))] += 1
            armed = False
    if cur is not None:
        out.append(cur)
    return out


def main():
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    agree = Counter()
    tot = 0
    noa = 0
    conf = []
    mism = []

    for lp in files:
        base = os.path.basename(lp)
        vs = votes_by_kyoku(lp)
        ms = scan_session(lp)
        resolve_seats(ms)
        flat = [k for mt in ms for k in mt['kyokus']]
        if len(flat) != len(vs):
            print('!! 局数不一致 %s  scan=%d votes=%d' % (base, len(flat), len(vs)))
            continue
        for k, v in zip(flat, vs):
            tot += 1
            if not v:
                noa += 1
                continue
            seat, n = v.most_common(1)[0]
            conf.append((n, sum(v.values()), len(v)))
            s2 = k['seat_locks'][-1] if k['seat_locks'] else None
            if k['my_seat'] == seat:
                agree['众数一致'] += 1
            else:
                agree['众数不一致'] += 1
                if len(mism) < 12:
                    mism.append((base, k['kyoku_idx'], k['my_seat'], seat,
                                 dict(v), k['seat_states'], k['seat_locks'],
                                 k['seat_pending'], k['dealer']))
            if s2 is not None:
                agree['S2一致' if s2 == seat else 'S2不一致'] += 1

    print('=' * 90)
    print('以"我摸牌→下一次出牌者"为锚点反推座位 ｜ %d 局' % tot)
    print('=' * 90)
    print('\n【A】可判定 %d 局，无法判定 %d 局' % (tot - noa, noa))
    if conf:
        full = sum(1 for n, s, d in conf if n == s)
        print('    全体票一致（无分歧）：%d/%d = %.1f%%'
              % (full, len(conf), 100.0 * full / len(conf)))
        print('    平均票数 %.1f（占该局总票 %.0f%%）'
              % (sum(n for n, s, d in conf) / len(conf),
                 100.0 * sum(n / float(s) for n, s, d in conf) / len(conf)))
        print('    出现 >1 个候选的比例：%d/%d = %.1f%%'
              % (sum(1 for n, s, d in conf if d > 1), len(conf),
                 100.0 * sum(1 for n, s, d in conf if d > 1) / len(conf)))

    print('\n【B】与现有来源的一致率')
    for kk in ('众数一致', '众数不一致', 'S2一致', 'S2不一致'):
        if agree[kk]:
            base_ = agree['众数一致'] + agree['众数不一致']
            print('    %-10s %5d  (%.2f%%)'
                  % (kk, agree[kk],
                     100.0 * agree[kk] / (base_ if kk.startswith('众数')
                                          else agree['S2一致'] + agree['S2不一致'])))

    print('\n【C】不一致样例（base, kyoku, 众数, 锚点, 票, 新局状态, 锁定行, 待定, 庄家）')
    for r in mism:
        print('   ', r)
    print('=' * 90)


if __name__ == '__main__':
    main()
