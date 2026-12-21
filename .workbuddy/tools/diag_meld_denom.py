# -*- coding: utf-8 -*-
"""1-6 巡「有对手副露」的点占多少 —— 用来给 287 个翻转点找分母

结论要用它：
    修复后只有「场上已有对手副露」的点才可能翻转（其余点的
    `player_melds[对手]` 仍为空 ⇒ 输入逐字节相同）。
    若翻转数 / 有副露点数 ≈ 1，说明**每一个**这类点都被防守项接管，
    问题不是"偶发误判"，而是"早期防守项整体过强"。

用法：python diag_meld_denom.py [--limit N]
"""
import argparse
import importlib
import io
import json
import os
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault('PROBE_MC', 'off')

import offline_discard_probe as P   # noqa: E402

P.load_engine()   # 只为了注入 MahjongTile（replay_game 需要它解析牌面）


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    args = ap.parse_args()

    games = sorted(P.MJAI_DIR.glob('*.mjson'))
    if args.limit:
        games = games[:args.limit]
    band = {'1-6': [0, 0], '7-12': [0, 0], '13+': [0, 0]}
    per_j = {}
    n = 0
    for gp in games:
        try:
            seat, pts = P.replay_game(gp)
        except Exception as e:
            print('skip %s: %s' % (gp.name, e))
            continue
        n += 1
        for p in pts:
            if len(p['hand']) < 2:
                continue
            j = p['junme']
            opp = sum(len(v) for k, v in
                      (p.get('melds_by_pos') or {}).items()
                      if k != p.get('my_pos'))
            b = '1-6' if j <= 6 else ('7-12' if j <= 12 else '13+')
            band[b][0] += 1
            if opp > 0:
                band[b][1] += 1
            d = per_j.setdefault(j, [0, 0])
            d[0] += 1
            if opp > 0:
                d[1] += 1
    print('局数 %d' % n)
    print('%-6s %8s %10s %8s' % ('巡目带', '决策点', '有对手副露', '占比'))
    for b in ('1-6', '7-12', '13+'):
        t, k = band[b]
        print('%-6s %8d %10d %7.1f%%' % (b, t, k, 100.0 * k / t if t else 0))
    print()
    print('%-5s %8s %10s %8s' % ('junme', '决策点', '有副露', '占比'))
    for j in sorted(per_j):
        t, k = per_j[j]
        print('%-5d %8d %10d %7.1f%%' % (j, t, k, 100.0 * k / t if t else 0))


if __name__ == '__main__':
    main()
