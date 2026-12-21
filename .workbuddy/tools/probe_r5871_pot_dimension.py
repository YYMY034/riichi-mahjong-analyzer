#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.71 探针 —— 修量纲混用：路线分不许当番数用。

用户 2026-11-08：
    「终局了还是做这种中一个役牌的一番」

## 病灶

旧代码：`_def_pot = max(_def_pot_r, _def_pot_h)` —— 两个**不同量纲**取 max：

    `_def_pot_r` = **路线分**（清一色10 / 混一色7 / 三色3 / 一气3 …）
    `_def_pot_h` = **番数**  （立直1 + 断幺1 = 2 …）

实测（11-08）一手「万123 筒567 条234 万678 5万」的普通牌：
    路线分 = **5.00**（三色同顺方向）
    番数   = **1.40**（断幺接近 + 立直）
    max    = 5.00 ⇒ 日志写「打点潜力 5.0（路线无/番面立直）」
    ⇒ 一手**最多 3 番**的牌被报成"5.0 番潜力"

## 后果

全天 **320 次「大番豁免」**，其中 **99 次（31%）** 日志是
「路线无 / 番面只有立直」—— 实际 1~2 番，远达不到 6.5 门槛。
这些手被从"该弃和"拉回来继续做牌，结果做不出来。

## 改法

`_def_pot = float(_def_pot_h)` —— **只用番数判门槛**；
路线分只进日志做方向提示（`路线分 %.1f 仅供参考`）。

运行：python -X utf8 .workbuddy/tools/probe_r5871_pot_dimension.py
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

GUI = mod.CompleteMahjongRecordEnhancedGUI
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


def mk():
    g = GUI.__new__(GUI)

    class _TM:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}

        def get_my_position(self):
            return 'east'

    g.turn_manager = _TM()
    g.public_discards = {p: [] for p in ('east', 'south', 'west', 'north')}
    g.player_melds = {p: [] for p in ('east', 'south', 'west', 'north')}
    g.riichi_players = set()
    g.tiles_left = 40
    g.dora_indicators = []
    g.current_dora_indicators = []
    g._kyuushu_seen = False
    g._dealer_seat = None
    g.round_wind_var = None
    g.player_wind_var = None
    return g


print('=' * 68)
print('A. 门槛常量')
print('=' * 68)
ck('A1 DEFENSE_BIG_HAN_POT 仍是 6.5（未改门槛）',
   abs(float(mod.DEFENSE_BIG_HAN_POT) - 6.5) < 1e-9,
   mod.DEFENSE_BIG_HAN_POT)

print()
print('=' * 68)
print('B. ★量纲混用的实证：路线分 5.0 vs 番数 1.4★')
print('=' * 68)
g = mk()
_hand = '1万 2万 3万 5筒 6筒 7筒 2条 3条 4条 6万 7万 8万 5万'
_t = [T(x) for x in _hand.split()]
_r = g._evaluate_big_yaku_strength(_t, False)
_h = g._estimate_han_potential_v2(_t, False, None, [])
print('    手牌：万123 筒567 条234 万678 5万（普通牌）')
print('    路线分 _def_pot_r = %.2f' % _r[0])
print('    番数   _def_pot_h = %.2f  %s' % (_h[0], _h[1]))
ck('B1 路线分明显高于番数（量纲不同）', _r[0] > _h[0] * 1.5,
   '%.2f vs %.2f' % (_r[0], _h[0]))
ck('B2 旧口径 max() 会取到路线分（虚高）',
   max(_r[0], _h[0]) == _r[0])
ck('B3 新口径只用番数 ⇒ 远低于门槛 6.5',
   float(_h[0]) < float(mod.DEFENSE_BIG_HAN_POT), _h[0])

print()
print('=' * 68)
print('C. 源码判据')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
# 注释里会引用旧写法做说明 ⇒ 必须排除注释行再断言
_code_lines = [ln for ln in src.splitlines()
               if not ln.lstrip().startswith('#')]
ck('C1 代码里不再用 max(_def_pot_r, _def_pot_h)',
   not any('max(_def_pot_r, _def_pot_h)' in ln
           for ln in _code_lines))
ck('C2 改为只用番数',
   '_def_pot = float(_def_pot_h' in src)
ck('C3 日志写明"番"并保留路线分作参考',
   '打点潜力 %.1f 番' in src and '路线分 %.1f 仅供参考' in src)
ck('C4 注释记录了量纲混用的实锤',
   '量纲混用' in src or '不同量纲' in src)

print()
print('=' * 68)
print('D. 影响面（来自 11-08 日志）')
print('=' * 68)
print('    全天「大番豁免」320 次')
print('    其中「路线无 / 番面只有立直」99 次 = 31%（虚高）')
print('    ⇒ 修复后这 99 次不再触发豁免，该弃和时正常弃和')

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
