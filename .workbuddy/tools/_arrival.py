# -*- coding: utf-8 -*-
"""手牌「到点时间」：第几巡才到 1 向听 / 听牌，以及一局总共几巡。

如果 1 向听平均要到第 11 巡（总共 18 巡），跑道自然只剩 5~6 巡，
那问题就不在"选牌"，而在"前 10 巡没推进"——要看 2/3 向听段是不是在磨。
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
    c = cnt(ids)
    st = std_sh(c)
    pairs = sum(1 for x in c if x >= 2)
    kinds = sum(1 for x in c if x)
    st = min(st, 6 - pairs + max(0, 7 - kinds))
    y = [0, 8, 9, 17, 18, 26] + list(range(27, 34))
    kk = sum(1 for i in y if c[i])
    pp = 1 if any(c[i] >= 2 for i in y) else 0
    r = min(st, 13 - kk - pp)
    _C[k] = r
    return r


def sh14(ids):
    return min(sh13([y for j, y in enumerate(ids) if j != jj])
               for jj in range(len(ids)))


DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'
best = {}
for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
    d = json.load(open(p, encoding='utf-8'))
    if d.get('final_rank') is None:
        continue
    k = (d.get('session_start') or '')[:19]
    if k not in best or d.get('total_events', 0) > best[k].get('total_events', 0):
        best[k] = d

RE_H = re.compile(r'手牌更新: 14张 (.*?) \(回合=')
RE_D = re.compile(r'📥 \[雀魂\] 摸牌:')
rows = []
for k in best:
    cur = None
    for e in best[k]['events']:
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            cur = dict(hs=[], meld=0)
            rows.append(cur)
            continue
        if cur is None:
            continue
        if RE_D.search(m):
            cur.setdefault('draws', 0)
            cur['draws'] = cur.get('draws', 0) + 1
        mm = RE_H.search(m)
        if mm:
            cur['hs'].append(mm.group(1))
        if re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m):
            cur['meld'] += 1

arr1 = []
arr0 = []
tot = []
for r in rows:
    if r['meld'] > 0 or not r['hs']:
        continue
    seq = []
    for hs in r['hs'][:40]:
        try:
            ids = parse(hs)
        except Exception:
            continue
        if len(ids) == 14:
            seq.append(sh14(ids))
    if not seq:
        continue
    tot.append(len(seq))
    a1 = next((i for i, s in enumerate(seq) if s <= 1), None)
    a0 = next((i for i, s in enumerate(seq) if s <= 0), None)
    arr1.append(a1 if a1 is not None else 999)
    arr0.append(a0 if a0 is not None else 999)

def show(name, v, cap=50):
    if not v:
        return
    v2 = sorted(v)
    hit = [x for x in v2 if x < cap]
    print('  %-16s 样本 %3d | 均 %4.1f | 中位 %2d | 到点率 %.0f%%'
          % (name, len(v),
             (sum(hit) / len(hit)) if hit else 0,
             hit[len(hit) // 2] if hit else 0,
             100.0 * len(hit) / len(v2)))
    b = collections.Counter()
    for x in v2:
        if x >= cap:
            b['从未'] += 1
        elif x <= 4:
            b['1~5 巡'] += 1
        elif x <= 8:
            b['6~9 巡'] += 1
        elif x <= 12:
            b['10~13 巡'] += 1
        else:
            b['14 巡+'] += 1
    for k2 in ('1~5 巡', '6~9 巡', '10~13 巡', '14 巡+', '从未'):
        if b[k2]:
            print('        %-10s %3d (%.0f%%)' % (k2, b[k2], 100.0 * b[k2] / len(v2)))

print('=' * 84)
print('手牌到点时间（%s，纯门清，巡次从第一张摸牌算起）' % DAY)
print('=' * 84)
print('  一局总巡数 均 %.1f（门清手牌样本 %d）'
      % (sum(tot) / max(1, len(tot)), len(tot)))
show('到 1 向听', arr1, 99)
show('到听牌', arr0, 99)
