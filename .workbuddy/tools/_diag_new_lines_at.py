# -*- coding: utf-8 -*-
"""_diag_new_lines_at.py —— 在指定时刻前后比对日志「行型」，找新上线的埋点。

用法：python _diag_new_lines_at.py <cut_iso> [预算文件数]
  例：python _diag_new_lines_at.py 2026-10-26T19:28

行型（line type）= 把一行里的数字/牌名/变量部分归一化成占位符后的骨架。
只在 cut 之后出现、且 cut 之前从未出现的行型，就是「那之后上线的代码路径」。
它不是决策变更的决定性证据（决策改了不一定加日志），但能定位版本边界。
"""
from __future__ import annotations
import glob, json, os, re, sys
from collections import Counter

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')

# 归一化：数字 → #，牌面 → [P]，引号内 → "S"
RE_DIGITS = re.compile(r'\d+')
RE_TILES = re.compile(r'[0-9][mpsz]')
RE_TS = re.compile(r'^\[[\d:.]+\]\s*')


def linetype(s):
    s = RE_TS.sub('', s)
    s = RE_TILES.sub('[P]', s)
    s = RE_DIGITS.sub('#', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s[:160]


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cut = sys.argv[1]
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    before, after = Counter(), Counter()
    nker = 0
    for p in files:
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:                              # noqa: BLE001
            continue
        for e in d.get('events') or []:
            m = ((e.get('details') or {}).get('message') or '')
            if not m:
                continue
            ts = e.get('timestamp') or ''
            lt = linetype(m)
            if ts < cut:
                before[lt] += 1
            else:
                after[lt] += 1
            nker += 1
    print(f'事件总数 {nker}   cut={cut}')
    print(f'行型种类：cut 前 {len(before)} / cut 后 {len(after)}')
    new = [(k, v) for k, v in after.items() if before.get(k, 0) == 0]
    new.sort(key=lambda x: -x[1])
    print()
    print('=' * 96)
    print(f'★只在 cut 之后出现的行型（共 {len(new)} 种，按次数排序）★')
    print('=' * 96)
    for k, v in new[:45]:
        print(f'  {v:>6d}  {k}')
    gone = [(k, v) for k, v in before.items() if after.get(k, 0) == 0]
    gone.sort(key=lambda x: -x[1])
    print()
    print('=' * 96)
    print(f'★只在 cut 之前出现的行型（共 {len(gone)} 种）★')
    print('=' * 96)
    for k, v in gone[:25]:
        print(f'  {v:>6d}  {k}')


if __name__ == '__main__':
    main()
