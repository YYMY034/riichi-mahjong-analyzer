# -*- coding: utf-8 -*-
"""卡在 1 向听时，进张到底多不多？

如果 1 向听时进张只有 8~12 张（正常好形 1 向听应有 30+），
那就不是"运气差"，而是**牌型本身是愚形**，需要改造而不是等牌。
只统计纯门清局（副露局的 13 张手牌向听算法不适用）。
"""
import collections
import glob
import json
import re
import sys

sys.path.insert(0, '.workbuddy/tools')

sys.stdout.reconfigure(encoding='utf-8')
from _shanten_ref import parse  # noqa: E402


def cnt(ids):
    c = [0] * 34
    for i in ids:
        c[i] += 1
    return c


def std_sh(c):
    best = [8]

    def dfs(i, m, t, pair):
        if i >= 34:
            tt = min(t, 4 - m)
            st = 8 - 2 * m - tt - (1 if pair else 0)
            if st < best[0]:
                best[0] = st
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
    return best[0]


_C = {}


def sh13(ids):
    k = tuple(sorted(ids))
    if k in _C:
        return _C[k]
    r = _sh13(ids)
    _C[k] = r
    return r


def _sh13(ids):
    c = cnt(ids)
    st = std_sh(c)
    pairs = sum(1 for x in c if x >= 2)
    kinds = sum(1 for x in c if x)
    st = min(st, 6 - pairs + max(0, 7 - kinds))
    y = [0, 8, 9, 17, 18, 26] + list(range(27, 34))
    kk = sum(1 for i in y if c[i])
    pp = 1 if any(c[i] >= 2 for i in y) else 0
    return min(st, 13 - kk - pp)


def uk13(ids):
    """13 张手牌的有效进张总数（活张，未扣场上）"""
    st0 = sh13(ids)
    c = cnt(ids)
    tot = 0
    for t in range(34):
        if c[t] >= 4:
            continue
        rest = list(ids) + [t]
        if sh13(rest) < st0:
            tot += 4 - c[t]
    return st0, tot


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
            cur = dict(hs=[], meld=0, me=0)
            rows.append(cur)
            continue
        if cur is None:
            continue
        mm = RE_H.search(m)
        if mm:
            cur['hs'].append(mm.group(1))
        if re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m):
            cur['meld'] += 1
        if re.search(r'🎉 我(荣和|自摸)', m):
            cur['me'] = 1

stat = collections.defaultdict(list)
for r in rows:
    if r['meld'] > 0 or not r['hs']:
        continue
    for hs in r['hs'][:40]:
        try:
            ids = parse(hs)
            if len(ids) != 13:
                continue
            st, uk = uk13(ids)
        except Exception:
            continue
        if st == 1:
            stat['1向听'].append(uk)
        elif st == 0:
            stat['听牌'].append(uk)
        elif st == 2:
            stat['2向听'].append(uk)

print('=' * 80)
print('纯门清局：各个向听档位的「有效进张总数」分布（%s）' % DAY)
print('=' * 80)
for name in ('1向听', '听牌', '2向听'):
    v = stat[name]
    if not v:
        continue
    v.sort()
    print('  %-6s 样本 %4d  | 均 %5.1f 张 | 中位 %3d | P25 %3d | P75 %3d'
          % (name, len(v), sum(v) / len(v), v[len(v) // 2],
             v[len(v) // 4], v[len(v) * 3 // 4]))
    b = collections.Counter()
    for x in v:
        if x <= 8:
            b['<=8 张（很窄）'] += 1
        elif x <= 16:
            b['9~16 张'] += 1
        elif x <= 30:
            b['17~30 张'] += 1
        else:
            b['>30 张（很宽）'] += 1
    for k2 in ('<=8 张（很窄）', '9~16 张', '17~30 张', '>30 张（很宽）'):
        if b[k2]:
            print('        %-14s %4d (%.0f%%)'
                  % (k2, b[k2], 100.0 * b[k2] / len(v)))
