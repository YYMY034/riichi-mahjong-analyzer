# -*- coding: utf-8 -*-
"""1 向听的手，到底还有几次摸牌机会？（v2：按真实摸牌事件计时）

## 为什么问这个

MEMORY 结论是「1 向听进张腰斩（26.5 → 13.8 张）」。
但 13.8 张进张 ≈ 19.7%/巡，如果还有 6 巡，摸到概率 1-0.803^6 ≈ 73%
—— 那 27% 的到听率就解释不通。

所以真正的问题可能是：**1 向听的手根本没拿到足够的巡数**。

## v1 的坑（已修）

v1 用 `手牌更新: 13张` 的条数当巡数 ⇒ 得到「均 51.4 巡」这种荒谬值。
根因：同一巡会重复刷多条 `手牌更新`（每次 UI 刷新都记一条），
实测 279 条 hand-update 对应只有 4 局 ≈ 18 摸牌/局。

v2 改用 `📥 [雀魂] 摸牌:` 事件当时间轴 —— 一局几次摸牌就是几巡。

口径：
  · 只用 replay 的 `手牌更新: 13张 ...`（纯门清，无副露）
  · 向听用独立实现 `_shanten_ref`，不用引擎自己的函数
  · 剩余巡数 = 本局总摸牌数 − 首次进入 st<=1 时的摸牌序号

用法: python _shan1_runway.py [YYYYMMDD]
"""
import collections
import glob
import json
import re
import sys

sys.path.insert(0, '.workbuddy/tools')
sys.stdout.reconfigure(encoding='utf-8')
from _shanten_ref import parse  # noqa: E402

DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'

# 直接内联向听实现（不 import _uk_at_1shan，避免它跑自己的 main）
_UK = {}


def _cnt(ids):
    c = [0] * 34
    for i in ids:
        c[i] += 1
    return c


def _std_sh(c):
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
            c[i] -= 3
            dfs(i, m + 1, t, pair)
            c[i] += 3
        if suit < 3 and i % 9 <= 6 and c[i + 1] and c[i + 2]:
            c[i] -= 1
            c[i + 1] -= 1
            c[i + 2] -= 1
            dfs(i, m + 1, t, pair)
            c[i] += 1
            c[i + 1] += 1
            c[i + 2] += 1
        if c[i] >= 2 and not pair:
            c[i] -= 2
            dfs(i, m, t, True)
            c[i] += 2
        if c[i] >= 2:
            c[i] -= 2
            dfs(i, m, t + 1, pair)
            c[i] += 2
        if suit < 3 and i % 9 <= 7 and c[i + 1]:
            c[i] -= 1
            c[i + 1] -= 1
            dfs(i, m, t + 1, pair)
            c[i] += 1
            c[i + 1] += 1
        if suit < 3 and i % 9 <= 6 and c[i + 2]:
            c[i] -= 1
            c[i + 2] -= 1
            dfs(i, m, t + 1, pair)
            c[i] += 1
            c[i + 2] += 1
        c[i] -= 1
        dfs(i, m, t, pair)
        c[i] += 1

    dfs(0, 0, 0, False)
    return best[0]


def sh13(ids):
    k = tuple(sorted(ids))
    if k in _UK:
        return _UK[k]
    c = _cnt(ids)
    st = _std_sh(c)
    pairs = sum(1 for x in c if x >= 2)
    kinds = sum(1 for x in c if x)
    st = min(st, 6 - pairs + max(0, 7 - kinds))
    y = [0, 8, 9, 17, 18, 26] + list(range(27, 34))
    kk = sum(1 for i in y if c[i])
    pp = 1 if any(c[i] >= 2 for i in y) else 0
    st = min(st, 13 - kk - pp)
    _UK[k] = st
    return st


RE_H = re.compile(r'手牌更新: 13张 (.*?) \(回合=')


def pick_best_files():
    best = {}
    for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
        d = json.load(open(p, encoding='utf-8'))
        if d.get('final_rank') is None:
            continue
        k = (d.get('session_start') or '')[:19]
        if k not in best or d.get('total_events', 0) > best[k][1].get(
                'total_events', 0):
            best[k] = (p, d)
    return best


rounds = []
for k, (p, d) in pick_best_files().items():
    cur = None
    draw_no = 0
    for e in d['events']:
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            cur = dict(marks=[], meld=0, win=0, draws=0)
            rounds.append(cur)
            draw_no = 0
            continue
        if cur is None:
            continue
        if '📥 [雀魂] 摸牌:' in m:
            draw_no += 1
            cur['draws'] = draw_no
        mm = RE_H.search(m)
        if mm:
            try:
                ids = parse(mm.group(1))
                if len(ids) == 13:
                    cur['marks'].append((draw_no, sh13(ids)))
            except Exception:
                pass
        if re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m):
            cur['meld'] += 1
        if re.search(r'🎉 我(荣和|自摸)', m):
            cur['win'] = 1

print('=' * 78)
print('1 向听的手还剩几次摸牌（%s，纯门清局）' % DAY)
print('=' * 78)

runway = []
reached_flags = []
for r in rounds:
    if r['meld'] > 0:
        continue
    marks = r['marks']
    if not marks or r['draws'] <= 0:
        continue
    idx = None
    for i, (dn, st) in enumerate(marks):
        if st <= 1:
            idx = i
            break
    if idx is None:
        continue
    dn0 = marks[idx][0]
    left = r['draws'] - dn0
    reached = any(st == 0 for dn, st in marks[idx:])
    runway.append(left)
    reached_flags.append(1 if reached else 0)

if not runway:
    print('无样本')
    sys.exit(0)


def desc(v, name):
    v = sorted(v)
    n = len(v)
    if not n:
        return
    print('  %-14s n=%3d  均 %4.1f 巡 | 中位 %2d | P25 %2d | P75 %2d | 最大 %2d'
          % (name, n, sum(v) / n, v[n // 2], v[n // 4],
             v[n * 3 // 4], v[-1]))


print()
print('  剩余摸牌次数：')
desc(runway, '全部')
desc([x for x, f in zip(runway, reached_flags) if f], '后来到听牌')
desc([x for x, f in zip(runway, reached_flags) if not f], '一直没到听')

print()
b = collections.Counter()
for x in runway:
    if x <= 1:
        b['0~1 巡'] += 1
    elif x <= 3:
        b['2~3 巡'] += 1
    elif x <= 6:
        b['4~6 巡'] += 1
    else:
        b['7+ 巡'] += 1
for k2 in ('0~1 巡', '2~3 巡', '4~6 巡', '7+ 巡'):
    if b[k2]:
        print('      %-8s %3d (%.0f%%)'
              % (k2, b[k2], 100.0 * b[k2] / len(runway)))

print()
print('  到听率：%.0f%%（%d/%d）'
      % (100.0 * sum(reached_flags) / len(runway),
         sum(reached_flags), len(runway)))

print()
print('  剩余巡数 → 到听率：')
for lo, hi, lab in ((0, 1, '0~1 巡'), (2, 3, '2~3 巡'),
                    (4, 6, '4~6 巡'), (7, 99, '7+ 巡')):
    idxs = [i for i, x in enumerate(runway) if lo <= x <= hi]
    if idxs:
        hit = sum(reached_flags[i] for i in idxs)
        print('      %-8s n=%3d  到听 %3.0f%%'
              % (lab, len(idxs), 100.0 * hit / len(idxs)))
