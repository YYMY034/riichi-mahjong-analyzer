# -*- coding: utf-8 -*-
"""卡在 1 向听的 58 局：到底被什么拖住了？
候选原因：① 对手立直/副露 → 进防守 ② 自己在防守组垫后 ③ 一直没进张
"""
import collections
import glob
import json
import re
import sys

sys.path.insert(0, '.workbuddy/tools')
from _shanten_ref import parse, shanten  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')

DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'
best = {}
for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
    d = json.load(open(p, encoding='utf-8'))
    if d.get('final_rank') is None:
        continue
    k = (d.get('session_start') or '')[:19]
    if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
        best[k] = (p, d)

RE_H = re.compile(r'手牌更新: 13张 (.*?) \(回合=')
rows = []
for k in best:
    cur = None
    for e in best[k][1]['events']:
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            cur = dict(sh=[], opp_ri=0, my_ri=0, meld=0, fold=0,
                       deal=0, me=0, opp_meld=0)
            rows.append(cur)
            continue
        if cur is None:
            continue
        mm = RE_H.search(m)
        if mm:
            try:
                cur['sh'].append(shanten(mm.group(1)))
            except Exception:
                pass
        if re.search(r'玩家\d\[已立直\]|玩家\d 已立直', m):
            cur['opp_ri'] += 1
        if '我已立直' in m:
            cur['my_ri'] += 1
        if re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m):
            cur['meld'] += 1
        if re.search(r'玩家\d副露', m):
            cur['opp_meld'] += 1
        if '弃和' in m or 'fold' in m.lower():
            cur['fold'] += 1
        if re.search(r'🎉 我(荣和|自摸)', m):
            cur['me'] = 1

g1 = [r for r in rows if r['sh'] and min(r['sh']) == 1]
other = [r for r in rows if r['sh'] and min(r['sh']) <= 0]
print('=' * 92)
print('卡在 1 向听 %d 局  vs  曾到听牌 %d 局' % (len(g1), len(other)))
print('=' * 92)
print('%-16s %10s %10s' % ('指标', '卡1向听', '曾听牌'))
def avg(g, key):
    return sum(r[key] for r in g) / max(1, len(g))
for key, name in (('opp_ri', '对手立直消息数'), ('opp_meld', '对手副露数'),
                  ('meld', '我副露数'), ('my_ri', '我立直数'),
                  ('fold', '弃和提示数')):
    print('%-16s %10.2f %10.2f' % (name, avg(g1, key), avg(other, key)))
print()
print('  卡 1 向听局里：对手立直过 %d 局 (%.0f%%)'
      % (sum(1 for r in g1 if r['opp_ri']), 100.0 * sum(1 for r in g1 if r['opp_ri']) / len(g1)))
print('  曾听牌局里  ：对手立直过 %d 局 (%.0f%%)'
      % (sum(1 for r in other if r['opp_ri']), 100.0 * sum(1 for r in other if r['opp_ri']) / max(1, len(other))))
print()
print('  卡 1 向听局：我副露过 %d 局 (%.0f%%)'
      % (sum(1 for r in g1 if r['meld']), 100.0 * sum(1 for r in g1 if r['meld']) / len(g1)))
print('  曾听牌局  ：我副露过 %d 局 (%.0f%%)'
      % (sum(1 for r in other if r['meld']), 100.0 * sum(1 for r in other if r['meld']) / max(1, len(other))))
