# -*- coding: utf-8 -*-
"""2 向听时选「即时进张最大」的切法，会不会把 1 向听做窄？

## 假设（MEMORY 记的核心怀疑）

「为了保向听数把牌型做窄了：选『搭子数够但形状差』的切法，
  进张掉一半，每巡只有 1/3 概率摸到有效牌。」

## 怎么验（v2：直接用真实 14 张手牌，不再枚举摸牌）

对每个 **14 张 2 向听**手牌：
  · 枚举切牌 x → 13 张 H_x（仍是 2 向听）
  · `即时进张` = 能让 H_x 变 1 向听的牌数（引擎"进张护栏"优化的东西）
  · `后续进张` = 摸进这些牌后，那手 1 向听**最好能有多宽**（均值）

判据：
  · argmax(即时) 与 argmax(后续) 经常不同 ⇒ 引擎在 2 向听就选错了，
    1 向听的腰斩是**上游传下来的**
  · 两者基本一致 ⇒ 问题不在 2 向听选牌

用法: python _wide_shape.py [YYYYMMDD] [样本上限]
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
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else 40

_C = {}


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
    if k in _C:
        return _C[k]
    c = _cnt(ids)
    st = _std_sh(c)
    pairs = sum(1 for x in c if x >= 2)
    kinds = sum(1 for x in c if x)
    st = min(st, 6 - pairs + max(0, 7 - kinds))
    y = [0, 8, 9, 17, 18, 26] + list(range(27, 34))
    kk = sum(1 for i in y if c[i])
    pp = 1 if any(c[i] >= 2 for i in y) else 0
    st = min(st, 13 - kk - pp)
    _C[k] = st
    return st


def uk13(ids):
    k = ('u',) + tuple(sorted(ids))
    if k in _C:
        return _C[k]
    st0 = sh13(ids)
    c = _cnt(ids)
    tot = 0
    for t in range(34):
        if c[t] >= 4:
            continue
        if sh13(list(ids) + [t]) < st0:
            tot += 4 - c[t]
    _C[k] = tot
    return tot


RE14 = re.compile(r'手牌更新: 14张 (.*?) \(回合=')


def pick_hands():
    best = {}
    for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
        d = json.load(open(p, encoding='utf-8'))
        if d.get('final_rank') is None:
            continue
        k = (d.get('session_start') or '')[:19]
        if k not in best or d.get('total_events', 0) > best[k][1].get(
                'total_events', 0):
            best[k] = (p, d)
    out = []
    for k, (p, d) in best.items():
        cur = None
        for e in d['events']:
            m = (e.get('details') or {}).get('message') or ''
            if '对局初始化' in m:
                cur = dict(meld=0)
                continue
            if cur is None:
                continue
            if re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m):
                cur['meld'] += 1
                continue
            mm = RE14.search(m)
            if mm and cur['meld'] == 0:
                try:
                    ids = parse(mm.group(1))
                    if len(ids) == 14:
                        out.append(ids)
                except Exception:
                    pass
    return out


hands = pick_hands()
print('=' * 78)
print('2 向听选牌：即时进张 vs 后续进张（%s，14张样本 %d）'
      % (DAY, len(hands)))
print('=' * 78)

n2 = 0
same = 0
diff = 0
gap = 0.0
examples = []

for ids in hands:
    if n2 >= LIMIT:
        break
    if sh13(ids) != 2:
        continue
    # 枚举切牌
    opts = []
    seen = set()
    for x in ids:
        if x in seen:
            continue
        seen.add(x)
        h13 = list(ids)
        h13.remove(x)
        if sh13(h13) != 2:
            continue
        u_now = uk13(h13)                 # 2 向听的即时进张
        c13 = _cnt(h13)
        # 摸进每张能变 1 向听的牌 → 那手 1 向听最好的进张
        fut = []
        for t in range(34):
            if c13[t] >= 4:
                continue
            h14 = list(h13) + [t]
            if sh13(h14) != 1:
                continue
            best1 = 0
            s2 = set()
            for y in h14:
                if y in s2:
                    continue
                s2.add(y)
                h13b = list(h14)
                h13b.remove(y)
                if sh13(h13b) == 1:
                    best1 = max(best1, uk13(h13b))
            if best1:
                fut.append(best1)
        f = (sum(fut) / len(fut)) if fut else 0.0
        opts.append((u_now, f, x))
    if len(opts) < 2:
        continue
    n2 += 1
    a = max(opts, key=lambda o: o[0])
    b = max(opts, key=lambda o: o[1])
    if a[2] == b[2]:
        same += 1
    else:
        diff += 1
        gap += (b[1] - a[1])
        if len(examples) < 3:
            examples.append((a, b))

print()
print('  2 向听决策点：%d' % n2)
if n2:
    print('  argmax(即时) == argmax(后续)：%d (%.0f%%)'
          % (same, 100.0 * same / n2))
    print('  两者选**不同**切法：%d (%.0f%%)'
          % (diff, 100.0 * diff / n2))
    if diff:
        print('  选错时后续进张平均少 %.1f 张' % (gap / diff))
print()
for a, b in examples:
    print('  例：即时最优 切%d（即时 %d / 后续 %.1f）  vs  '
          '后续最优 切%d（即时 %d / 后续 %.1f）'
          % (a[2], a[0], a[1], b[2], b[0], b[1]))
