# -*- coding: utf-8 -*-
"""死区局到底发生了什么：回合数 / 副露机会时机 / 他人和牌速度。

★口径警告★
`🎉 玩家N荣和` **不含点炮者信息**，所以它只代表「这一局有别人和了」，
**不能**当成「我放铳」。真正放铳率只能看 score_history 的 delta
（单家为负）。本脚本因此只统计「这局有没有人和」，不统计「谁点炮」。
"""
import collections
import glob
import json
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'
best = {}
for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
    try:
        d = json.load(open(p, encoding='utf-8'))
    except Exception:
        continue
    if d.get('final_rank') is None:
        continue
    k = (d.get('session_start') or '')[:19]
    if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
        best[k] = (p, d)

R = []
for k in best:
    cur = None
    for e in best[k][1]['events']:
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            cur = dict(ri=0, meld=0, me=0, chance=0, turns=0,
                       first_chance_turn=None, tsumo=0, others_win=0,
                       my_turns_before_first_chance=None)
            R.append(cur)
            continue
        if cur is None:
            continue
        if '🎴 手牌更新' in m or '🀄 手牌更新' in m:
            cur['turns'] += 1
        if '我已立直' in m:
            cur['ri'] += 1
        if re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m):
            cur['meld'] += 1
        if re.search(r'🎉 我(荣和|自摸)', m):
            cur['me'] = 1
        if re.search(r'🎉 玩家\d(荣和|自摸)', m):
            cur['others_win'] = 1
        if '碰杠吃机会' in m:
            cur['chance'] += 1
            if cur['first_chance_turn'] is None:
                cur['first_chance_turn'] = cur['turns']

dead = [r for r in R if r['ri'] == 0 and r['meld'] == 0]
live = [r for r in R if r['ri'] > 0 or r['meld'] > 0]
n = len(R)
print('=' * 88)
print('%s  总 %d 局：死区 %d 局（%.0f%%）／有动作 %d 局'
      % (DAY, n, len(dead), 100.0 * len(dead) / n, len(live)))
print('=' * 88)
for name, g in (('死区', dead), ('有动作', live)):
    m = len(g)
    if not m:
        continue
    print()
    print('【%s】%d 局' % (name, m))
    print('  平均手牌更新次数  %.1f' % (sum(r['turns'] for r in g) / m))
    print('  和率              %.0f%%' % (100.0 * sum(r['me'] for r in g) / m))
    print('  这局有别人和了的  %.0f%%' % (100.0 * sum(r['others_win'] for r in g) / m))
    print('  有副露机会的局    %.0f%%' % (100.0 * sum(1 for r in g if r['chance']) / m))
    fc = [r['first_chance_turn'] for r in g if r['first_chance_turn']]
    if fc:
        print('  第一次副露机会在第 %.1f 次手牌更新（中位 %d）'
              % (sum(fc) / len(fc), sorted(fc)[len(fc) // 2]))
    print('  平均副露机会次数  %.2f' % (sum(r['chance'] for r in g) / m))
