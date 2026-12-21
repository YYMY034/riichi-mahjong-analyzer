# -*- coding: utf-8 -*-
"""全天向听曲线统计：每局最好到达几向听？停在几向听？
用独立实现 `_shanten_ref`（8/8 自测通过），不依赖引擎。"""
import collections
import glob
import json
import re
import sys

sys.path.insert(0, '.workbuddy/tools')
from _shanten_ref import shanten  # noqa: E402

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

RE_HAND = re.compile(r'手牌更新: 13张 (.*?) \(回合=')
rows = []
for k in best:
    cur = None
    for e in best[k][1]['events']:
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            cur = dict(sh=[], meld=0, me=0, others=0)
            rows.append(cur)
            continue
        if cur is None:
            continue
        mm = RE_HAND.search(m)
        if mm:
            try:
                cur['sh'].append(shanten(mm.group(1)))
            except Exception:
                pass
        if re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m):
            cur['meld'] += 1
        if re.search(r'🎉 我(荣和|自摸)', m):
            cur['me'] = 1
        if re.search(r'🎉 玩家\d(荣和|自摸)', m):
            cur['others'] = 1

ok = [r for r in rows if r['sh']]
n = len(ok)
print('=' * 84)
print('%s  有向听记录的局 %d' % (DAY, n))
print('=' * 84)
print('  「最好到达」的向听分布：')
c = collections.Counter(min(r['sh']) for r in ok)
for k2 in sorted(c):
    print('    向听 %2d : %3d 局 (%.0f%%)' % (k2, c[k2], 100.0 * c[k2] / n))
print()
print('  「最后停在」的向听分布：')
c2 = collections.Counter(r['sh'][-1] for r in ok)
for k2 in sorted(c2):
    print('    向听 %2d : %3d 局 (%.0f%%)' % (k2, c2[k2], 100.0 * c2[k2] / n))
print()
reach = lambda r: min(r['sh']) <= 0
print('  到达听牌（最好 <=0）: %d 局 (%.0f%%)，其中和了 %d 局'
      % (sum(1 for r in ok if reach(r)), 100.0 * sum(1 for r in ok if reach(r)) / n,
         sum(1 for r in ok if reach(r) and r['me'])))
print('  从未到听牌          : %d 局 (%.0f%%)'
      % (sum(1 for r in ok if not reach(r)),
         100.0 * sum(1 for r in ok if not reach(r)) / n))
print()
print('  没听牌的局，最好向听的分布：')
bad = [r for r in ok if not reach(r)]
cb = collections.Counter(min(r['sh']) for r in bad)
for k2 in sorted(cb):
    print('    最好 %d 向听 : %3d 局 (%.0f%%)' % (k2, cb[k2], 100.0 * cb[k2] / len(bad)))
print()
print('  向听倒退（后一手比前一手差）的局数：%d (%.0f%%)'
      % (sum(1 for r in ok if any(r['sh'][i] < r['sh'][i + 1]
                                  for i in range(len(r['sh']) - 1))),
         100.0 * sum(1 for r in ok if any(r['sh'][i] < r['sh'][i + 1]
                                          for i in range(len(r['sh']) - 1))) / n))
