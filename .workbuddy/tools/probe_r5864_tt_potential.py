#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.64 探针 —— 「对对和还差 N 刻」进役路（副露裁决）。

用户 2026-11-07：
    「为什么碰这个南啊，无役了」
    「无役了也不知道去做对对和，这个对对和是有役的吧」
    「我觉得这是可以加速的一种方式，程序要自己判断」

## 实锤 19:31:31（客风南，手中 2 张）

    手牌 5筒 3条3条 5万 8万 3条 南 4筒 南 2万 8万 1万 9万 7万
    碰南后：3条刻 + 南碰 = **2 刻子**，8万对子，7 张散牌

    旧提示：「⚠️ 碰后只有远景役路：【混全带幺九】（仅2张非幺九）」
    —— 只算混全带（要重组整手牌），完全没提对对和（只差 2 个刻子）。

## 根因

    `_open_hand_yaku_routes` 的对对和判据要求 `_singles_t == 0`：
    有散牌 ⇒ 一律不进役路。但**散牌可以摸成对子再碰成刻子**，
    真实门槛是「对子够不够补缺的刻子位」（留一对做雀头）。

## 改法

新增 potential 条目「对对和(还差N组刻子)」，三条同时成立：
    ① `_tt_gap = (4 - 副露刻) - 暗刻` 在 1~2 之间
    ② `_pairs_hand >= _tt_gap - 1`（对子能补位，留一对做将）
    ③ `_singles_t <= _slots * 2`（每个面子位最多 2 张散牌）

裁决侧：文案含「还差…组刻子」⇒ 按 **2 步近路**（⚠️ 谨慎，不给 ✅）。
理由：它靠"摸成对再碰"，比"打掉即成"远一步；自动链只代 ✅ ⇒ 不会
自动碰出去。用户要的是"程序知道这条路"，不是"见到就碰"。

运行：python -X utf8 .workbuddy/tools/probe_r5864_tt_potential.py
"""

import importlib.util
import io
import os
import re
import sys
from collections import Counter

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)

_spec = importlib.util.spec_from_file_location(
    'enh', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

G = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile
HON = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}
SUI = {'万': 'man', '筒': 'pin', '条': 'sou'}

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


def T(n):
    n = n.strip()
    if n in HON:
        return MT('honor', HON[n])
    return MT(SUI[n[-1]], int(n[:-1]))


def new_gui():
    g = G.__new__(G)

    class _TM:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}

        def get_my_position(self):
            return 'east'

    g.turn_manager = _TM()
    g.public_discards = {p: [] for p in ('east', 'south', 'west', 'north')}
    g.player_melds = {p: [] for p in ('east', 'south', 'west', 'north')}
    g.riichi_players = set()
    g.tiles_left = 59
    g.dora_indicators = []
    g.current_dora_indicators = []
    g._kyuushu_seen = False
    g._dealer_seat = None
    return g


def routes_of(g, hand_txt, meld_tiles=('南', '南', '南')):
    tiles = [T(x) for x in hand_txt.split()]
    melds = [{'type': 'pon', 'tiles': [T(m) for m in meld_tiles]}]
    return g._open_hand_yaku_routes(tiles, melds)


def tt_pot(r):
    for name, det in (r.get('potential') or []):
        if '对对和' in str(name):
            return det
    return None


print('=' * 68)
print('A. ★19:31 实锤：碰南后对对和要出现★')
print('=' * 68)
g = new_gui()
_r = routes_of(g, '5筒 3条 3条 3条 8万 4筒 2万 8万 1万 9万 7万')
print('    routes    :', _r.get('routes'))
print('    potential :', _r.get('potential'))
ck('A1 potential 里出现对对和', tt_pot(_r) is not None, tt_pot(_r))
ck('A2 文案写明"还差2组刻子"',
   tt_pot(_r) is not None and '还差2' in str(tt_pot(_r)),
   tt_pot(_r))
ck('A3 不是 routes（不是"已成立"）',
   '对对和' not in (_r.get('routes') or []))

print()
print('=' * 68)
print('B. 边界：不该提的不能提')
print('=' * 68)
_b1 = routes_of(g, '1万 2万 4筒 5筒 7万 9万 8万 8万 1筒 6筒 3条')
print('    gap=3（0刻+1对+9散）:', tt_pot(_b1))
ck('B1 差 3 刻 ⇒ 不提', tt_pot(_b1) is None)

_b2 = routes_of(g, '1万 2万 4筒 5筒 7万 9万 1筒 6筒 3条 3条 3条')
print('    gap=3（1刻+0对+8散）:', tt_pot(_b2))
ck('B2 没有对子补位 ⇒ 不提', tt_pot(_b2) is None)

_b3 = routes_of(g, '1万 2万 4筒 5筒 7万 9万 8万 8万 1筒 3条 3条 3条')
print('    gap=2（1刻+1对+7散）:', tt_pot(_b3))
ck('B3 差 2 刻且有对子 ⇒ 提', tt_pot(_b3) is not None)

print()
print('=' * 68)
print('C. 裁决侧：按 2 步近路（⚠️ 不给 ✅）')
print('=' * 68)
_g = new_gui()
_hand = '5筒 3条 3条 5万 8万 3条 南 4筒 南 2万 8万 1万 9万 7万'
tips = _g._meld_yaku_tips([T(x) for x in _hand.split()], [], T('南'), 'pon')
for t in tips:
    print('    ', t)
_joined = '\n'.join(str(t) for t in tips)
ck('C1 提示里出现对对和', '对对和' in _joined)
# 注意：提示里有一行 `✅ 碰后向听数=1` 那是**向听提示**，不是"推荐碰"。
# 真正的裁决行是 `🔔 ✅推荐 可碰` / `⚠️谨慎 可碰`。
ck('C2 有 ⚠️ 谨慎提示', '⚠️' in _joined)
ck('C3 不是「✅推荐 可碰」的裁决',
   not re.search(r'✅\s*推荐\s*可碰', _joined))
ck('C4 明确写了「只提醒不自动碰」', '只提醒不自动碰' in _joined)

print()
print('=' * 68)
print('D. 源码判据')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('D1 _tt_extra 已定义', '_tt_extra = []' in src)
ck('D2 gap 扣掉暗刻（修正项）', '_tt_gap = int(_need_trips) - int(_trips_hand)'
   in src)
ck('D3 potential 落值存在', "'对对和', f'还差{int(_n)}组刻子" in src)
ck('D4 裁决认"组刻子"为 2 步', "'组刻子' in _d" in src)
ck('D5 原 routes 判据未删（已成立仍进 routes）',
   "routes.append('对对和')" in src)
ck('D6 原 _singles_t==0 仍在（未放松已成立口径）',
   'and _singles_t == 0' in src)

print()
print('=' * 68)
tot = len(PASS) + len(FAIL)
if FAIL:
    print('结果：%d/%d PASS，FAIL=%d' % (len(PASS), tot, len(FAIL)))
    for f in FAIL:
        print('   ✗ %s' % f)
    sys.exit(1)
print('结果：%d/%d 全部 PASS' % (len(PASS), tot))
sys.exit(0)
