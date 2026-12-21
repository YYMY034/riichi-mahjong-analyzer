# -*- coding: utf-8 -*-
"""放铳审计：我放铳那一刻，手牌是几向听？

判据（只认 events 单源，见 MEMORY 口径铁律）：
  `🎉 玩家N荣和` 前**最后一条** `🃏 [雀魂] 玩家M出牌: X`
  ⇒ 若 M 是我，这局就是我放铳。

为什么重要：
  和了率 20.9% × 点均 6522 = +1363
  放铳率 15.2% × 点均 ~4200 = −638
  被自摸 19.6% × 点均 ~3800 = −745
  ⇒ 净 ≈ 0，正好是「3 位膨胀」的画像（不赢大、不输大、常年居中）。
  若放铳里有一大块是「2 向听以上还硬冲」，那就是押し引き的漏，可直接修。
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
files = sorted(glob.glob('logs/mahjong_session_%s_*_on_close.json' % DAY))
if not files:
    files = sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY))

RE_H14 = re.compile(r'手牌更新: 14张 (.*?) \(回合=')
RE_H13 = re.compile(r'手牌更新: 13张 (.*?) \(回合=')
RE_OUT = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (\S+)')
RE_RON = re.compile(r'🎉 玩家(\d)荣和')
RE_MYMELD = re.compile(r'🤖 自动(吃|碰|大明杠|暗杠)')

stat = collections.Counter()
shans = []
meld_when_dealt = collections.Counter()
for p in files:
    d = json.load(open(p, encoding='utf-8'))
    cur = None
    last_out = None
    my_seat = None
    for e in d.get('events', []):
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            cur = dict(h14=[], h13=[], meld=0, riichi=False)
            last_out = None
            mm = re.search(r'我的座位=(\d)', m)
            if mm:
                my_seat = int(mm.group(1))
            continue
        if cur is None:
            continue
        m14 = RE_H14.search(m)
        if m14:
            cur['h14'].append(m14.group(1))
        m13 = RE_H13.search(m)
        if m13:
            cur['h13'].append(m13.group(1))
        if RE_MYMELD.search(m):
            cur['meld'] += 1
        mo = RE_OUT.search(m)
        if mo:
            last_out = int(mo.group(1))
            continue
        mr = RE_RON.search(m)
        if mr:
            winner = int(mr.group(1))
            if my_seat is not None and last_out is not None \
                    and last_out == my_seat and winner != my_seat:
                stat['我放铳'] += 1
                meld_when_dealt['有副露' if cur['meld'] else '门清'] += 1
                src = cur['h13'][-1] if cur['h13'] else None
                if src:
                    try:
                        ids = parse(src)
                        if len(ids) == 13:
                            shans.append(sh13(ids))
                    except Exception:
                        pass
            else:
                stat['别人互铳'] += 1
            last_out = None

n = stat['我放铳'] + stat['别人互铳']
print('=' * 78)
print('放铳审计（%s，%d 个荣和事件）' % (DAY, n))
print('=' * 78)
if n:
    print('  我放铳 %d (%.1f%%) | 别人互铳 %d'
          % (stat['我放铳'], 100.0 * stat['我放铳'] / n, stat['别人互铳']))
print('  放铳时副露情况：', dict(meld_when_dealt))
if shans:
    shans.sort()
    b = collections.Counter()
    for x in shans:
        b['听牌(0)' if x == 0 else
          '1 向听' if x == 1 else
          '2 向听' if x == 2 else '3 向听+'] += 1
    print('  放铳时我的手牌向听（n=%d，中位 %d）：' % (len(shans), shans[len(shans) // 2]))
    for k in ('听牌(0)', '1 向听', '2 向听', '3 向听+'):
        if b[k]:
            print('        %-9s %3d (%.0f%%)' % (k, b[k], 100.0 * b[k] / len(shans)))
    risky = sum(1 for x in shans if x >= 2)
    print('  ★「2 向听以上还放铳」= %d/%d = %.0f%%  ← 这部分是纯押し引き的漏'
          % (risky, len(shans), 100.0 * risky / len(shans)))
