#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.75 探针 —— 补齐 平和 / 一杯口 / 二杯口 / 字一色（含全字早退修复）。

用户 2026-11-08：「还有很多役种呢」

## 补齐前的实测（`_evaluate_big_yaku_strength`）

    平和（全顺子）      路线分 2.95  routes=[]    ← 最常见 1 番，完全没认
    一杯口（两组同顺）   路线分 2.95  routes=[]    ← 没认（可升二杯口）
    字一色（全字）      路线分 **0.00** routes=[] ← 役满，完全没认
    混一色 / 纯全带     9.75 / 12.00 已认（本次不动）

## 根因（字一色）

函数开头有：
    numbered = [t for t in tiles if t.suit != 'honor']
    if not numbered:
        return 0.0, []          ← 全字牌直接返回 0
⇒ 字一色 / 混老头 / 小四喜 / 大四喜 **全部拿 0 分**。

## 补齐后

    平和          4.75   ['平和']
    一杯口        6.25   ['平和','一杯口']
    二杯口        7.95   ['二杯口','七对子']
    字一色       12.00   ['三暗刻','混老头','字一色','役牌(白对子)']
    普通断幺形    5.00   []  ← 零变化

## 一个必须收窄的地方

补齐后 probe_r5647 A2 那手「234万 78万 567筒 567条 889条」
（= 典型平和形）水位变高，从 ✅推荐立直 降成 ⚠️谨慎立直 —— **红了 3 条**。
但平和只 1 番，为它推迟立直不值得（立直+平和=2 番，直接立就拿到）。
⇒ `big_hand` 判据加白名单：平和/一杯口/断幺九这类小役不触发「先做一手」。

运行：python -X utf8 .workbuddy/tools/probe_r5875_more_yaku.py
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


g = mk()


def ev(h):
    return g._evaluate_big_yaku_strength([T(x) for x in h.split()], False)


print('=' * 68)
print('A. ★平和★')
print('=' * 68)
_r = ev('1万 2万 3万 4筒 5筒 6筒 7条 8条 9条 2万 3万 4万 5筒')
print('    全顺子：路线分 %.2f  %s' % (_r[0], _r[1]))
ck('A1 routes 出现平和', any('平和' in x for x in _r[1]), _r[1])
ck('A2 分值提升（旧 2.95 ⇒ 现 >= 4.5）', _r[0] >= 4.5, _r[0])

print()
print('=' * 68)
print('B. ★一杯口 / 二杯口★')
print('=' * 68)
_r = ev('1万 2万 3万 1万 2万 3万 5筒 6筒 7筒 2条 3条 4条 9条')
print('    两组同顺：路线分 %.2f  %s' % (_r[0], _r[1]))
ck('B1 routes 出现一杯口', any('一杯口' in x for x in _r[1]), _r[1])

_r = ev('1万 2万 3万 1万 2万 3万 5筒 6筒 7筒 5筒 6筒 7筒 9条')
print('    四组同顺：路线分 %.2f  %s' % (_r[0], _r[1]))
ck('B2 routes 出现二杯口', any('二杯口' in x for x in _r[1]), _r[1])
ck('B3 二杯口分高于一杯口', _r[0] > 6.25, _r[0])

print()
print('=' * 68)
print('C. ★字一色（修全字早退）★')
print('=' * 68)
_r = ev('东 东 东 南 南 南 西 西 西 北 北 白 白')
print('    全字：路线分 %.2f  %s' % (_r[0], _r[1]))
ck('C1 routes 出现字一色', any('字一色' in x for x in _r[1]), _r[1])
ck('C2 ★不再是 0.00★', _r[0] > 0, _r[0])
ck('C3 分值与役满量级相称（>=8）', _r[0] >= 8.0, _r[0])

_r2 = ev('东 东 南 南 西 西 北 北 白 白 发 发 中')
ck('C4 全字对子手也能识别', any('字一色' in x for x in _r2[1]), _r2[1])

print()
print('=' * 68)
print('D. 零变化保护')
print('=' * 68)
_r = ev('2万 3万 4万 5筒 6筒 7筒 2条 3条 4条 6万 7万 8万 5万')
print('    普通断幺形：路线分 %.2f  %s' % (_r[0], _r[1]))
ck('D1 普通牌 routes 仍为空', not _r[1], _r[1])
ck('D2 分值维持 5.00 未被抬高', abs(_r[0] - 5.0) < 1e-6, _r[0])

print()
print('=' * 68)
print('E. ★小役不触发「先做一手」（probe_r5647 红过 3 条）★')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('E1 big_hand 有 _big_routes 白名单',
   '_big_routes' in src)
ck('E2 平和/一杯口/断幺九在白名单里',
   "_SMALL_ROUTES = ('平和', '一杯口', '断幺九')" in src)
ck('E3 判据改用 _big_routes',
   'if _pot >= _eff_pot and _big_routes:' in src)

print()
print('=' * 68)
print('F. 源码判据')
print('=' * 68)
ck('F1 平和方法存在', "routes.append('平和')" in src)
ck('F2 一杯口/二杯口存在',
   "routes.append('一杯口')" in src and "routes.append('二杯口')" in src)
ck('F3 字一色存在', "routes.append('字一色')" in src)
ck('F4 全字早退已删除',
   'if not numbered:\n            return 0.0, []' not in src)

print()
print('=' * 68)
print('G. ★剩余役满（r58.76）★')
print('=' * 68)
_r = ev('东 东 东 南 南 南 西 西 西 北 北 北 白')
print('    四风刻：%.2f  %s' % (_r[0], _r[1]))
ck('G1 大四喜', any('大四喜' in x for x in _r[1]), _r[1])

_r = ev('东 东 东 南 南 南 西 西 西 北 北 白 白')
print('    三风刻+一对：%.2f  %s' % (_r[0], _r[1]))
ck('G2 小四喜', any('小四喜' in x for x in _r[1]), _r[1])

_r = ev('1万 1万 1万 9万 9万 9万 1筒 1筒 1筒 9筒 9筒 9条 9条')
print('    全幺九刻：%.2f  %s' % (_r[0], _r[1]))
ck('G3 清老头（>=1 个含"清老头"的路线）',
   any('清老头' in x for x in _r[1]), _r[1])

_r = ev('2条 3条 4条 6条 8条 2条 3条 4条 发 发 发 6条 8条')
print('    绿一色：%.2f  %s' % (_r[0], _r[1]))
ck('G4 绿一色', any('绿一色' in x for x in _r[1]), _r[1])

_r = ev('1万 1万 1万 2万 3万 4万 5万 6万 7万 8万 9万 9万 9万')
print('    九莲形：%.2f  %s' % (_r[0], _r[1]))
ck('G5 九莲宝灯', any('九莲宝灯' in x for x in _r[1]), _r[1])

_r = ev('2万 3万 4万 5筒 6筒 7筒 2条 3条 4条 6万 7万 8万 5万')
ck('G6 普通牌仍零变化（5.00 / 空 routes）',
   abs(_r[0] - 5.0) < 1e-6 and not _r[1], '%.2f %s' % (_r[0], _r[1]))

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
