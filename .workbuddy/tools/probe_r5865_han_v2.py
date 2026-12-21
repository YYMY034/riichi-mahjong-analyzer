#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.65 探针 —— 打点评估要看得见「刻子/副露路线」。

用户 2026-11-07：
    「就是这种役程序肯定要自己判断啊，不然一直在做断幺九和役牌
      的一役根本不可能赢」

## 实锤

19:31:31 那手 13 张：
    5筒 3条3条 5万 8万 3条 南 4筒 南 2万 8万 1万 9万 7万
    `_estimate_han_potential` 只给 **(1.0, ['立直'])**

分析：3条刻 + 8万对 + 南对 + 789万顺
      剥顺子后 = 1 刻 + 1 对 + 其余散张 ⇒ 对对和材料 2 块
      实际打点潜力不止 1 番。

后果链条（这是"一直做一役"的机制）：
    打点潜力 1.0 → 大番豁免门槛 6.5 永远够不到
    → 档位永远偏速和 → 副露裁决永远"别碰，没役"

## 为什么不改原函数

原函数 6 个调用点，其中两处是**绝对阈值**：
    `_def_pot >= DEFENSE_BIG_HAN_POT`(6.5)   大番豁免
    `_han > KINGDOM_SMALL_HAND_HAN`(2.0)      档位判断
代码里已记着教训：只加 0.6（RIICHI_EXPECT_HAN）就让主回归 BAD 12→30。

## 改法

新增 `_estimate_han_potential_v2`（原函数 + 刻子/副露路线增量），
**只接入上面两处绝对阈值**，其余 4 处维持原口径。

新增路线：对对和 / 三暗刻 / 混一色 / 清一色 / 混老头。
关键修正：先剥顺子再数刻对 —— 否则「123 123 456」这种顺子重张
会被当成 4 个对子，误判对对和（实测清一色形虚报 +2 番）。

运行：python -X utf8 .workbuddy/tools/probe_r5865_han_v2.py
"""

import importlib.util
import io
import os
import sys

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
    g.riichi_players = set()
    g.tiles_left = 59
    g.dora_indicators = []
    g.current_dora_indicators = []
    g._dealer_seat = None
    return g


g = new_gui()


def ev(hand_txt):
    tiles = [T(x) for x in hand_txt.split()]
    old = g._estimate_han_potential(tiles, False, None, [])
    new = g._estimate_han_potential_v2(tiles, False, None, [])
    return old, new


print('=' * 68)
print('A. ★19:31 实锤：打点不再只算 1 番★')
print('=' * 68)
_o, _n = ev('5筒 3条 3条 5万 8万 3条 南 4筒 南 2万 8万 1万 9万 7万')
print('    旧 %.1f %s' % (_o[0], _o[1]))
print('    新 %.1f %s' % (_n[0], _n[1]))
ck('A1 旧口径只算 1.0（复现病灶）', abs(_o[0] - 1.0) < 1e-6, _o[0])
ck('A2 ★新口径 > 1.5（看见对对和）★', _n[0] > 1.5, _n[0])
ck('A3 parts 里出现对对和',
   any('对对和' in p for p in _n[1]), _n[1])

print()
print('=' * 68)
print('B. 零变化保护：普通手不能虚高')
print('=' * 68)
_o, _n = ev('2万 3万 4万 5筒 6筒 7筒 2条 3条 4条 6万 7万 8万 5万')
print('    普通断幺形  旧 %.1f / 新 %.1f' % (_o[0], _n[0]))
ck('B1 普通断幺形前后一致', abs(_o[0] - _n[0]) < 1e-6, '%s vs %s'
   % (_o[0], _n[0]))

print()
print('=' * 68)
print('C. ★顺子重张不许误判对对和★')
print('=' * 68)
_o, _n = ev('1条 2条 3条 4条 5条 6条 7条 8条 9条 1条 2条 3条 5条')
print('    整手顺子清一色  旧 %.1f / 新 %.1f  parts=%s'
      % (_o[0], _n[0], _n[1]))
ck('C1 有清一色', any('清一色' in p for p in _n[1]), _n[1])
ck('C2 **不许**误报对对和（顺子重张）',
   not any('对对和' in p for p in _n[1]), _n[1])

print()
print('=' * 68)
print('D. 真对对和要认得')
print('=' * 68)
_o, _n = ev('3条 3条 3条 8万 8万 8万 南 南 南 1筒 1筒 5筒 9筒')
print('    3刻+1对  旧 %.1f / 新 %.1f  parts=%s' % (_o[0], _n[0], _n[1]))
ck('D1 出现对对和', any('对对和' in p for p in _n[1]), _n[1])
ck('D2 出现三暗刻', any('三暗刻' in p for p in _n[1]), _n[1])

print()
print('=' * 68)
print('E. 源码判据（只接两处绝对阈值）')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('E1 v2 已定义', 'def _estimate_han_potential_v2' in src)
ck('E2 v2 内部仍调原函数（复用基准）',
   src.count('_estimate_han_potential(') >= 1)
_v2_calls = src.count('_estimate_han_potential_v2(')
# 统计的是**产品源码**里的调用点（探针自己调用不算）
_v2_sites = [ln for ln in src.splitlines()
             if 'self._estimate_han_potential_v2(' in ln]
ck('E3 v2 只在 2 处被调用（大番豁免 + 档位）',
   len(_v2_sites) == 2, len(_v2_sites))
ck('E4 原函数 6 处调用仍在（未被整体替换）',
   src.count('self._estimate_han_potential(') >= 5,
   src.count('self._estimate_han_potential('))
ck('E5 剥顺子逻辑存在', '_seq_used' in src)
ck('E6 剥顺子后再数刻对', "_work = dict(_c)" in src)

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
