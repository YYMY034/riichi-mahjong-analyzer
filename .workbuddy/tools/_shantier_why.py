# -*- coding: utf-8 -*-
"""1 向听为什么进不去：是「牌本身窄」还是「选牌把牌打窄了」？

对每个真实的 14 张 / 1 向听决策点：
  1. 从下一个 13 张状态反推出**引擎实际打出的牌**；
  2. 算打它之后的进张 uk_chosen；
  3. 枚举所有「打完仍保持 1 向听」的切法，取最大进张 uk_max；
  4. 记录 deficit = uk_max - uk_chosen。

判读：
  - deficit 几乎恒为 0 ⇒ 引擎在 1 向听是**最优的**，13.8 张是牌的命，
    要改只能改更上游（2 向听选形 / 副露构造）；
  - deficit 有明显分布 ⇒ 引擎在 1 向听就把牌打窄了，可直接修。

另外统计「到过 1 向听之后的下一步去哪了」：
  留 1 向听 / 进听牌 / 退回 2 向听+ 的比例。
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
    st0 = sh13(ids)
    c = cnt(ids)
    tot = 0
    for t in range(34):
        if c[t] >= 4:
            continue
        if sh13(list(ids) + [t]) < st0:
            tot += 4 - c[t]
    return st0, tot


DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else 400
LEVEL = int(sys.argv[3]) if len(sys.argv) > 3 else 1

best = {}
for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
    d = json.load(open(p, encoding='utf-8'))
    if d.get('final_rank') is None:
        continue
    k = (d.get('session_start') or '')[:19]
    if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
        best[k] = (p, d)

RE_H = re.compile(r'手牌更新: (\d+)张 (.*?) \(回合=')
rows = []
for k in best:
    cur = None
    for e in best[k][1]['events']:
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            cur = dict(seq=[], meld=0, me=0)
            rows.append(cur)
            continue
        if cur is None:
            continue
        mm = RE_H.search(m)
        if mm:
            cur['seq'].append((int(mm.group(1)), mm.group(2)))
        if re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m):
            cur['meld'] += 1
        if re.search(r'🎉 我(荣和|自摸)', m):
            cur['me'] = 1

defs = []          # 每个 1 向听决策点的 deficit
kept_all = [0, 0]  # [退向听数, 保持数]
trans = collections.Counter()   # 到过 1 向听之后的走向
zero_kept = 0      # 明明打完能保持 1 向听，却打退了
chosen_list = []
max_list = []
scan = 0
for r in rows:
    if r['meld'] > 0 or not r['seq']:
        continue
    seq = []
    for n, hs in r['seq']:
        try:
            ids = parse(hs)
        except Exception:
            continue
        if len(ids) == n:
            seq.append((n, ids))
    if len(seq) < 2:
        continue
    prev_st = None
    for i in range(len(seq) - 1):
        n1, h1 = seq[i]
        n2, h2 = seq[i + 1]
        if n1 == 14 and n2 == 13:
            c2 = cnt(h2)
            diff = [x for x in cnt(h1) if cnt(h1)[x] > c2[x]]
            # 精确反推：h1 少一张就是打出的牌
            c1 = cnt(h1)
            cand = [x for x in range(34) if c1[x] - c2[x] == 1]
            if len(cand) != 1:
                continue
            out = cand[0]
            h13 = list(h1)
            h13.remove(out)
            # 只统计「14 张时确实是 1 向听」的决策点
            st14 = min(sh13([y for j, y in enumerate(h1) if j != jj])
                       for jj in range(len(h1)))
            if st14 != LEVEL:
                continue
            if sh13(h13) != LEVEL:
                zero_kept += 1
                kept_all[0] += 1
                continue
            kept_all[1] += 1
            if scan >= LIMIT:
                continue
            scan += 1
            _, uk_c = uk13(h13)
            uk_m = 0
            for x in set(h1):
                hx = list(h1)
                hx.remove(x)
                if sh13(hx) != LEVEL:
                    continue
                _, u = uk13(hx)
                if u > uk_m:
                    uk_m = u
            defs.append(uk_m - uk_c)
            chosen_list.append(uk_c)
            max_list.append(uk_m)

print('=' * 84)
print('%d 向听决策点：引擎实际打的 vs 最大进张切法（%s，纯门清）' % (LEVEL, DAY))
print('=' * 84)
n = len(defs)
if n:
    z = sum(1 for x in defs if x == 0)
    print('  决策点 %d' % n)
    print('  ✅ 选到最大进张        %4d (%.1f%%)' % (z, 100.0 * z / n))
    print('  实际进张 均 %.1f 张 | 可选最大 均 %.1f 张'
          % (sum(chosen_list) / n, sum(max_list) / n))
    print('  平均少 %.2f 张 | 中位少 %d 张'
          % (sum(defs) / n, sorted(defs)[n // 2]))
    b = collections.Counter()
    for x in defs:
        b['0 张（最优）' if x == 0 else
          '1~3 张' if x <= 3 else
          '4~8 张' if x <= 8 else '>8 张（严重打窄）'] += 1
    for k2 in ('0 张（最优）', '1~3 张', '4~8 张', '>8 张（严重打窄）'):
        if b[k2]:
            print('        %-16s %4d (%.0f%%)'
                  % (k2, b[k2], 100.0 * b[k2] / n))
print('  ⚠️ 打完直接退向听的决策点：%d' % zero_kept)
tot = kept_all[0] + kept_all[1]
if tot:
    print('  ★%d 向听退向听率：%d/%d = %.1f%%'
          % (LEVEL, kept_all[0], tot, 100.0 * kept_all[0] / tot))
