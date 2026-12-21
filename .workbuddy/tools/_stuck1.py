# -*- coding: utf-8 -*-
"""卡在 1 向听的局：把停在 1 向听时的手牌拆开，看缺的是什么。

分类（用独立向听实现）：
  A 缺雀头   —— 4 面子齐、无对子（单骑等雀头）
  B 缺 1 面子+有搭子 —— 3 面子 + 2 搭子 + 雀头
  C 搭子不足 —— 3 面子 + 1 搭子
  D 其它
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


def decompose(ids):
    """返回 (面子数, 搭子数, 有雀头) 的最优分解"""
    c = [0] * 34
    for i in ids:
        c[i] += 1
    # ★口径★ 先比面子数、再比搭子数、最后看雀头（元组直比会把
    # "搭子多"排在"面子多"前面，导致 4 面子的牌被误判成 2 面 3 搭）
    bestv = [(-1, -1, False)]

    def _score(x):
        return (x[0], min(x[1], 4 - x[0]), 1 if x[2] else 0)

    def dfs(i, m, t, pair):
        if i >= 34:
            if _score((m, t, pair)) > _score(bestv[0]):
                bestv[0] = (m, t, pair)
            return
        if c[i] == 0:
            dfs(i + 1, m, t, pair)
            return
        suit = i // 9 if i < 27 else 3
        if c[i] >= 3:
            c[i] -= 3; dfs(i, m + 1, t, pair); c[i] += 3
        if suit < 3 and i % 9 <= 6 and c[i + 1] and c[i + 2]:
            c[i] -= 1; c[i + 1] -= 1; c[i + 2] -= 1
            dfs(i, m + 1, t, pair)
            c[i] += 1; c[i + 1] += 1; c[i + 2] += 1
        if c[i] >= 2 and not pair:
            c[i] -= 2; dfs(i, m, t, True); c[i] += 2
        if c[i] >= 2:
            c[i] -= 2; dfs(i, m, t + 1, pair); c[i] += 2
        if suit < 3 and i % 9 <= 7 and c[i + 1]:
            c[i] -= 1; c[i + 1] -= 1; dfs(i, m, t + 1, pair)
            c[i] += 1; c[i + 1] += 1
        if suit < 3 and i % 9 <= 6 and c[i + 2]:
            c[i] -= 1; c[i + 2] -= 1; dfs(i, m, t + 1, pair)
            c[i] += 1; c[i + 2] += 1
        c[i] -= 1; dfs(i, m, t, pair); c[i] += 1

    dfs(0, 0, 0, False)
    return bestv[0]


rows = []
for k in best:
    cur = None
    for e in best[k][1]['events']:
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            cur = dict(sh=[], last=None, me=0)
            rows.append(cur)
            continue
        if cur is None:
            continue
        mm = RE_H.search(m)
        if mm:
            hs = mm.group(1)
            try:
                st = shanten(hs)
            except Exception:
                continue
            cur['sh'].append(st)
            cur['last'] = hs
        if re.search(r'🎉 我(荣和|自摸)', m):
            cur['me'] = 1

g1 = [r for r in rows if r['sh'] and min(r['sh']) == 1]
print('=' * 90)
print('「最好只到 1 向听」%d 局 —— 停在 1 向听时的手牌结构' % len(g1))
print('=' * 90)
cls = collections.Counter()
examples = collections.defaultdict(list)
for r in g1:
    if not r['last'] or r['sh'][-1] != 1:
        continue
    try:
        ids = parse(r['last'])
    except Exception:
        continue
    if len(ids) != 13:
        continue
    m, t, pair = decompose(ids)
    if m >= 4:
        k2 = 'A 4面子齐·缺雀头'
    elif m == 3 and t >= 2:
        k2 = 'B 3面子+2搭子·缺1面子'
    elif m == 3 and t == 1:
        k2 = 'C 3面子+1搭子·搭子不足'
    else:
        k2 = 'D 其它(%d面%d搭)' % (m, t)
    k2 += '·有雀头' if pair else '·无雀头'
    cls[k2] += 1
    if len(examples[k2]) < 4:
        examples[k2].append(r['last'])
for k2, v in cls.most_common():
    print('  %-24s %3d 局' % (k2, v))
    for e2 in examples[k2]:
        print('       %s' % e2)
