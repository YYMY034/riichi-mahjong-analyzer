# -*- coding: utf-8 -*-
"""v6 还剩多少决策没导出？

对照物是**牌谱本身**：`start_kyoku.tehais` 里唯一明牌的那一家就是我，
数我在这一局里 `dahai` 了多少次，就是「我实际做了多少次出牌决策」。
导出的决策数（ptr 块）应该等于这个数（减去候选不足 2 的）。
"""
import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MJAI = os.path.join(ROOT, 'logs', 'mjai')


def my_seat_and_dahai(path):
    seat = None
    n_dahai = 0
    n_tsumo = 0
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            ev = json.loads(line)
            t = ev.get('type')
            if t == 'start_kyoku':
                th = ev.get('tehais') or []
                cand = [i for i, h in enumerate(th)
                        if len([x for x in (h or []) if x != '?']) >= 13]
                seat = cand[0] if len(cand) == 1 else None
                continue
            if seat is None:
                continue
            if t == 'tsumo' and ev.get('actor') == seat:
                n_tsumo += 1
            elif t == 'dahai' and ev.get('actor') == seat:
                n_dahai += 1
    return seat, n_dahai, n_tsumo


def main():
    files = sorted(glob.glob(os.path.join(MJAI, '*.mjson')))
    d = np.load(os.path.join(HERE, 'buffer', 'real_v6.npz'), allow_pickle=True)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    cnt = {}
    for i in range(len(ptr) - 1):
        cnt[int(seed[i])] = cnt.get(int(seed[i]), 0) + 1

    rows = []
    for gi in sorted(cnt):
        seat, nd, nt = my_seat_and_dahai(files[gi])
        rows.append((gi, cnt[gi], nd, nt, seat))

    got = np.array([r[1] for r in rows])
    real = np.array([r[2] for r in rows])
    tsu = np.array([r[3] for r in rows])
    print('局数 %d' % len(rows))
    print('导出决策 %d / 我方实际 dahai %d / 我方 tsumo %d'
          % (got.sum(), real.sum(), tsu.sum()))
    print('整体覆盖率 %.1f%%' % (100.0 * got.sum() / max(real.sum(), 1)))
    print('每局：导出 %.2f / dahai %.2f / tsumo %.2f'
          % (got.mean(), real.mean(), tsu.mean()))
    print('导出 > dahai 的局：%d（说明有重复计数或座位判断不同）'
          % int((got > real).sum()))
    diff = real - got
    print('\n缺口分布（dahai − 导出）：')
    vals, cts = np.unique(diff, return_counts=True)
    for v, c in zip(vals, cts):
        print('  缺 %+3d : %4d 局' % (v, c))
    print('\n按缺口大小分组：')
    for lo, hi in ((-99, -1), (0, 0), (1, 3), (4, 6), (7, 99)):
        m = (diff >= lo) & (diff <= hi)
        if m.sum():
            print('  %+3d..%+3d : %4d 局（占导出决策 %d）'
                  % (lo, hi, int(m.sum()), int(got[m].sum())))


if __name__ == '__main__':
    main()
