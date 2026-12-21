#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 _calculate_shanten_exact。

验证策略（暴力枚举到向听 2 太慢，改为"小档暴力 + 强不变量"组合）：

  A. 人工标准牌型（含七对子/国士/单骑/和了）
  B. 一致性：exact(H13)==0  <=>  _find_winning_tiles(H13) 非空   （与已有可信函数对账）
  C. 一致性：exact(H14)==-1 <=>  _can_win(H14)
  D. 不变量：摸任何牌都不会使向听变差 → exact(H13+t) <= exact(H13)
  E. 不变量：exact(H14) == min over 打出 d of exact(H14-d)
  F. 0/1 档暴力对账（200 副随机手牌）
  G. 2 档暴力对账（少量手工挑选的牌型）

运行：python .workbuddy/tmp/verify_shanten.py
"""

import importlib.util
import io
import os
import random
import sys

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE  # 本脚本已移到项目根目录
sys.path.insert(0, ROOT)

from mahjong_analyzer_complete import MahjongTile

_spec = importlib.util.spec_from_file_location(
    'enh', os.path.join(ROOT, '日麻记牌器增强版.py'))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

calc = _mod.CompleteMahjongRecordEnhancedGUI.__new__(_mod.CompleteMahjongRecordEnhancedGUI)

SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
SUFFIX = {'man': 'm', 'pin': 'p', 'sou': 's', 'honor': 'z'}
ORDER = {'man': 0, 'pin': 1, 'sou': 2, 'honor': 3}
ALL34 = ([MahjongTile(s, v) for s in ('man', 'pin', 'sou') for v in range(1, 10)]
         + [MahjongTile('honor', v) for v in range(1, 8)])
FULL_SET = []
for _s in ('man', 'pin', 'sou'):
    for _v in range(1, 10):
        FULL_SET.extend([MahjongTile(_s, _v)] * 4)
for _v in range(1, 8):
    FULL_SET.extend([MahjongTile('honor', _v)] * 4)


def T(spec):
    toks = spec.split() if isinstance(spec, str) else spec
    return [MahjongTile(SUIT[t[1]], int(t[0])) for t in toks]


def key_of(t):
    return (ORDER[t.suit], t.value)


def hn(hand):
    return ' '.join(f'{t.value}{SUFFIX[t.suit]}' for t in sorted(hand, key=key_of))


def candidates(hand):
    hc = {}
    for t in hand:
        hc[key_of(t)] = hc.get(key_of(t), 0) + 1
    out = set()
    for t in hand:
        k = key_of(t)
        if hc[k] < 4:
            out.add(k)
        if t.suit != 'honor':
            for d in (-2, -1, 1, 2):
                v = t.value + d
                if 1 <= v <= 9 and hc.get((ORDER[t.suit], v), 0) < 4:
                    out.add((ORDER[t.suit], v))
    return out


BFS_MEMO = {}
TENPAI_MEMO = {}


def bf_tenpai(h13):
    k = tuple(sorted(key_of(t) for t in h13))
    if k in TENPAI_MEMO:
        return TENPAI_MEMO[k]
    v = len(calc._find_winning_tiles(h13)) > 0
    TENPAI_MEMO[k] = v
    return v


def mk_tile(k):
    return MahjongTile(['man', 'pin', 'sou', 'honor'][k[0]], k[1])


def bf_shanten(h13, limit):
    if bf_tenpai(h13):
        return 0
    if limit == 0:
        return 1
    mk = (tuple(sorted(key_of(t) for t in h13)), limit)
    hit = BFS_MEMO.get(mk)
    if hit is not None:
        return hit
    res = limit + 1
    for k in candidates(h13):
        h14 = h13 + [mk_tile(k)]
        seen = set()
        for d in h14:
            dk = key_of(d)
            if dk in seen:
                continue
            seen.add(dk)
            sim = list(h14)
            sim.remove(d)
            sub = bf_shanten(sim, limit - 1)
            # 取最小：不能一找到就退出，否则得到的是非最小解
            if sub + 1 < res:
                res = sub + 1
            if res == 1:
                # 非听牌 13 张手牌的向听最小就是 1，已到最优
                break
        if res == 1:
            break
    BFS_MEMO[mk] = res
    return res


FAIL = 0
LINE = '-' * 74


def check(name, cond, detail=''):
    global FAIL
    if not cond:
        FAIL += 1
    print(f'  [{"OK " if cond else "BAD"}] {name}' + (f'   {detail}' if detail else ''))


print('=' * 74)
print('A. 人工标准牌型')
print('=' * 74)
MANUAL = [
    ('听牌 两面', '1m 2m 3m 2m 3m 4p 5p 6p 5s 5s 7s 8s 9s', 0),
    ('真·一向听 —— 旧 fast 误判成 0', '1m 2m 2m 3m 3m 4p 5p 6p 5s 6s 7s 8s 9s', 1),
    ('听牌 单骑（4面子 + 孤张）', '1m 2m 3m 4m 5m 6m 7m 8m 9m 1p 2p 3p 5s', 0),
    ('七对子听牌（6对 + 1单）', '1m 1m 3m 3m 5m 5m 7m 7m 9m 9m 1p 1p 5p', 0),
    ('国士听牌（13 种缺 1）', '1m 9m 1p 9p 1s 9s 1z 2z 3z 4z 5z 6z 7z', 0),
    ('和了 14 张 → -1', '1m 1m 1m 2m 3m 4m 5m 6m 7m 8m 8m 9m 9m 9m', -1),
    ('四面子+孤张 14 张 → 0', '1m 2m 3m 4m 5m 6m 7m 8m 9m 1p 2p 3p 5s 9s', 0),
    ('九莲宝灯 14 张 → -1', '1m 1m 1m 2m 3m 4m 5m 6m 7m 8m 9m 9m 9m 5m', -1),
    ('国士 13 面 14 张 → -1', '1m 9m 1p 9p 1s 9s 1z 2z 3z 4z 5z 6z 7z 1z', -1),
]
for name, spec, exp in MANUAL:
    h = T(spec)
    got = calc._calculate_shanten_exact(h)
    check(f'{name}（exact={got}）', got == exp, f'期望 {exp}  手牌 {hn(h)}')

print()
print('=' * 74)
print('B/C. 与既有可信函数的一致性')
print('=' * 74)
random.seed(20261015)
RAND13 = [random.sample(FULL_SET, 13) for _ in range(150)]
bad_b = 0
for h in RAND13:
    if (calc._calculate_shanten_exact(h) == 0) != bf_tenpai(h):
        bad_b += 1
check(f'150 副：exact==0 ⟺ 存在和牌牌', bad_b == 0, f'不一致 {bad_b}')

bad_c = 0
for _ in range(60):
    h14 = random.sample(FULL_SET, 14)
    if (calc._calculate_shanten_exact(h14) == -1) != calc._can_win(h14):
        bad_c += 1
check(f'60 副：exact==-1 ⟺ _can_win', bad_c == 0, f'不一致 {bad_c}')

print()
print('=' * 74)
print('D. 不变量：摸牌不会使向听变差')
print('=' * 74)
bad_d = 0
for h in RAND13[:60]:
    s0 = calc._calculate_shanten_exact(h)
    used = {}
    for t in h:
        used[key_of(t)] = used.get(key_of(t), 0) + 1
    for t in ALL34:
        if used.get(key_of(t), 0) >= 4:
            continue
        s1 = calc._calculate_shanten_exact(h + [t])
        if s1 > s0:
            bad_d += 1
            if bad_d <= 5:
                print(f'      摸 {hn([t])} 后向听 {s0}->{s1}   手牌 {hn(h)}')
check('60 副 × 34 种摸牌：exact(H+t) <= exact(H)', bad_d == 0, f'违反 {bad_d}')

print()
print('=' * 74)
print('E. 不变量：exact(H14) == min over 打出 d')
print('=' * 74)
bad_e = 0
for _ in range(40):
    h14 = random.sample(FULL_SET, 14)
    got = calc._calculate_shanten_exact(h14)
    best = min(calc._calculate_shanten_exact([x for i, x in enumerate(h14) if i != j])
               for j in range(14))
    if got != best:
        bad_e += 1
        if bad_e <= 5:
            print(f'      14张 exact={got} 但 min(打出)={best}  {hn(h14)}')
check('40 副：14 张向听 == 打出后最小向听', bad_e == 0, f'不一致 {bad_e}')

print()
print('=' * 74)
print('F. 0/1 档暴力对账（从和牌形扰动生成，确保覆盖 0/1 档）')
print('=' * 74)

IDX = {'man': 0, 'pin': 9, 'sou': 18, 'honor': 27}
REV = {0: 'man', 9: 'pin', 18: 'sou', 27: 'honor'}


def counts_to_tiles(counts):
    out = []
    for i, c in enumerate(counts):
        if c == 0:
            continue
        base = 27 if i >= 27 else (18 if i >= 18 else (9 if i >= 9 else 0))
        out.extend([MahjongTile(REV[base], i - base + 1)] * c)
    return out


def gen_near_win(rng):
    """先造 4 面子 + 雀头（14 张），再扰动，得到 0/1 向听的手牌"""
    while True:
        counts = [0] * 34
        ok = True
        for _ in range(4):
            for _try in range(50):
                s = rng.choice(['man', 'pin', 'sou'])
                v = rng.randint(1, 7)
                if rng.random() < 0.35:
                    s = rng.choice(['man', 'pin', 'sou', 'honor'])
                    v = rng.randint(1, 9 if s != 'honor' else 7)
                    cells = [IDX[s] + v - 1] * 3
                else:
                    cells = [IDX[s] + v - 1, IDX[s] + v, IDX[s] + v + 1]
                if all(counts[c] == 0 for c in cells):
                    for c in cells:
                        counts[c] += 1
                    break
            else:
                ok = False
                break
        if not ok:
            continue
        for _try in range(50):
            s = rng.choice(['man', 'pin', 'sou', 'honor'])
            v = rng.randint(1, 9 if s != 'honor' else 7)
            c = IDX[s] + v - 1
            if counts[c] <= 2:
                counts[c] += 2
                break
        else:
            continue
        tiles = counts_to_tiles(counts)
        assert len(tiles) == 14
        # 打出 1 张 → 听牌(0)；再随机换掉 1 张 → 多为一向听(1)
        tiles.pop(rng.randrange(len(tiles)))
        if rng.random() < 0.75:
            tiles.pop(rng.randrange(len(tiles)))
            pool = [MahjongTile(s, v) for s in ('man', 'pin', 'sou') for v in range(1, 10)]
            pool += [MahjongTile('honor', v) for v in range(1, 8)]
            for _try in range(50):
                cand = rng.choice(pool)
                if tiles.count(cand) < 4:
                    tiles.append(cand)
                    break
        return tiles


rng = random.Random(20261015)
NEAR = [gen_near_win(rng) for _ in range(120)]
bad_f = 0
dist_f = {}
for h in NEAR:
    got = min(calc._calculate_shanten_exact(h), 2)
    ref = bf_shanten(h, 1)
    dist_f[ref] = dist_f.get(ref, 0) + 1
    if got != ref:
        bad_f += 1
        if bad_f <= 6:
            print(f'      不一致: {hn(h)} exact={got} bf={ref}')
check('0/1 档全部一致', bad_f == 0, f'基准分布 {dict(sorted(dist_f.items()))}，不一致 {bad_f}')

print()
print('=' * 74)
print('H. 性能（GUI 交互必须够快）')
print('=' * 74)
import time

BENCH = T('1m 2m 2m 3m 3m 4p 5p 6p 5s 6s 7s 8s 9s')
for _ in range(3):
    calc._calculate_shanten_exact(BENCH)   # 预热
t0 = time.perf_counter()
N = 200
for _ in range(N):
    calc._calculate_shanten_exact(BENCH)
t1 = time.perf_counter()
print(f'  精确向听数（缓存命中）: {(t1-t0)/N*1e6:.1f} µs/次')

h14 = BENCH + [MahjongTile('pin', 1)]
calc._exact_shanten_cache = {}
t0 = time.perf_counter()
N2 = 200
for _ in range(N2):
    h = list(h14)
    calc._exact_shanten_cache = {}
    calc._calculate_shanten_exact(h)
t1 = time.perf_counter()
print(f'  精确向听数（清缓存冷算）: {(t1-t0)/N2*1e3:.2f} ms/次')

print()
print('=' * 74)
print(f'失败项合计: {FAIL}')
print(f'结论: {"全部通过" if FAIL == 0 and bad_f == 0 else "存在不一致，需要修正"}')
print('=' * 74)

print()
print('=' * 74)
print('G. 2 档暴力对账（手工挑选）')
print('=' * 74)
L2 = [
    ('两向听典型', '1m 2m 3m 5m 6m 7m 1p 2p 3p 5s 6s 9s 9s'),
    ('两向听典型2', '1m 2m 3m 5m 6m 7m 1p 2p 3p 5s 6s 9s 1z'),
    ('两向听典型3', '1m 2m 3m 4m 5m 6m 7m 8m 9m 1p 3p 5s 9s'),
    ('三向听', '1m 3m 5m 7m 9m 2p 4p 6p 1s 4s 7s 1z 3z'),
]
for name, spec in L2:
    h = T(spec)
    got = min(calc._calculate_shanten_exact(h), 3)
    ref = bf_shanten(h, 2)
    check(f'{name}（exact={calc._calculate_shanten_exact(h)}, bf={ref}）', got == ref, hn(h))

print()
print('=' * 74)
print(f'失败项合计: {FAIL}')
print(f'结论: {"全部通过" if FAIL == 0 else "存在不一致，需要修正"}')
print('=' * 74)
