# -*- coding: utf-8 -*-
"""_diag_match_slice.py —— 为什么「全量 2367 局」和「58 场最后一场」的和了率差 6.5pp？

r57.66 发现：
  全量（2367 局）      和了率 24.88% / 放铳率 11.32%  ⇒ E ≈ +681 点/局
  58 场「最后一场」    和了率 18.36% / 放铳率 16.39%  ⇒ 真实净点 +148 点/场（≈ 打平）
两者差 24 倍。和了率**不依赖座位**（只认文本"我"），所以差异只能来自**局的集合**。

本脚本按两个正交维度拆：
  A. 按天
  B. 按「场内位置」：文件里第 1/2/3… 场（最后一个 MATCH_START 之后 vs 之前）
  C. 按「本场是否报了 final_scores」（＝10/26 之后才有的落盘能力）

回答：这 6.5pp 是「最近真的变差」还是「切局把某些局算漏了」。

用法：python _diag_match_slice.py
"""
from __future__ import annotations

import glob
import os
import re
import sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import result_metrics as RM  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')


def day_of(p):
    m = re.search(r'replay_(\d{8})_', os.path.basename(p))
    return m.group(1) if m else '?'


def z2(p1, n1, p2, n2):
    """两比例 z。"""
    if n1 == 0 or n2 == 0:
        return 0.0
    P = (p1 * n1 + p2 * n2) / (n1 + n2)
    se = (P * (1 - P) * (1.0 / n1 + 1.0 / n2)) ** 0.5
    return 0.0 if se == 0 else (p1 - p2) / se


def agg(rows):
    n = len(rows)
    if n == 0:
        return dict(n=0, h=0.0, di=0.0, ry=0.0)
    h = sum(1 for r in rows if r['res'] in ('me_tsumo', 'me_ron'))
    di = sum(1 for r in rows if r['res'] == 'me_deal_in')
    ry = sum(1 for r in rows if r['res'] == 'ryukyoku')
    return dict(n=n, h=h / n, di=di / n, ry=ry / n, hc=h, dic=di, ryc=ry)


def main():
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    by_day = defaultdict(list)
    by_pos = defaultdict(list)      # pos = 'last' / 'earlier'
    by_day_pos = defaultdict(list)
    for p in files:
        day = day_of(p)
        matches = RM.scan_session(p)
        RM.resolve_seats(matches)
        nm = len(matches)
        for mi, mt in enumerate(matches):
            pos = 'last' if mi == nm - 1 else 'earlier'
            for k in mt['kyokus']:
                r = RM.judge(k)
                by_day[day].append(r)
                by_pos[pos].append(r)
                by_day_pos[(day, pos)].append(r)

    print('=' * 96)
    print('A. 按天')
    print('=' * 96)
    print(f'{"日期":>10s} {"局":>5s} {"和了率":>7s} {"放铳率":>7s} {"流局率":>7s} {"净差pp":>7s}')
    for day in sorted(by_day):
        a = agg(by_day[day])
        print(f'{day:>10s} {a["n"]:>5d} {100*a["h"]:>6.2f}% {100*a["di"]:>6.2f}% '
              f'{100*a["ry"]:>6.2f}% {100*(a["h"]-a["di"]):>+6.2f}')

    print()
    print('=' * 96)
    print('B. ★按「场内位置」拆（这是 6.5pp 分歧的来源）★')
    print('=' * 96)
    for pos in ('earlier', 'last'):
        a = agg(by_pos[pos])
        print(f'  {pos:>8s}: {a["n"]:>5d} 局  和了 {100*a["h"]:>6.2f}%  放铳 {100*a["di"]:>6.2f}%  '
              f'流局 {100*a["ry"]:>6.2f}%  净差 {100*(a["h"]-a["di"]):>+6.2f}pp')
    a1, a2 = agg(by_pos['earlier']), agg(by_pos['last'])
    if a1['n'] and a2['n']:
        print(f'  → 和了率差 {100*(a1["h"]-a2["h"]):+.2f}pp  z={z2(a1["h"],a1["n"],a2["h"],a2["n"]):+.2f}')
        print(f'  → 放铳率差 {100*(a1["di"]-a2["di"]):+.2f}pp  z={z2(a1["di"],a1["n"],a2["di"],a2["n"]):+.2f}')

    print()
    print('=' * 96)
    print('C. 逐日 × 场内位置（看是不是只有 10/26+ 才有这个偏差）')
    print('=' * 96)
    print(f'{"日期":>10s} {"早场局":>7s} {"早和了":>7s} {"早放铳":>7s} {"末场局":>7s} {"末和了":>7s} {"末放铳":>7s} {"Δ和了pp":>9s}')
    for day in sorted(by_day):
        e = agg(by_day_pos[(day, 'earlier')])
        l = agg(by_day_pos[(day, 'last')])
        d = 100 * (e['h'] - l['h']) if e['n'] and l['n'] else 0.0
        print(f'{day:>10s} {e["n"]:>7d} {100*e["h"]:>6.2f}% {100*e["di"]:>6.2f}% '
              f'{l["n"]:>7d} {100*l["h"]:>6.2f}% {100*l["di"]:>6.2f}% {d:>+8.2f}')

    print()
    print('=' * 96)
    print('D. 每文件场数分布（一个 replay 文件装几场？）')
    print('=' * 96)
    cnt = Counter()
    for p in files:
        matches = RM.scan_session(p)
        cnt[len(matches)] += 1
    for k in sorted(cnt):
        print(f'  {k} 场/文件 : {cnt[k]} 个文件')

    print()
    print('=' * 96)
    print('E. 每场局数分布（东风战 4 局起，半庄 8 局起）')
    print('=' * 96)
    kc = Counter()
    for p in files:
        matches = RM.scan_session(p)
        for mt in matches:
            kc[len(mt['kyokus'])] += 1
    for k in sorted(kc):
        print(f'  {k} 局/场 : {kc[k]} 场')


if __name__ == '__main__':
    main()
