#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.73 / r58.74 探针 —— 补齐做牌方向识别（七对子4对 / 小三元 / 混老头 / 三暗刻2刻）。

用户 2026-11-08：「牌效就是有问题，打的太差了，一局没赢」
                「其他很多都没识别」

## 实锤一：4 对子的七对子被当"没有路线"（r58.73）

    02:08 手牌 3万 西 9筒 6筒 1万 2万 9筒 西 3条 4条 白 4条 3条
      标准形向听 **2** ｜ 七对子向听 **2**（4 对 + 9 种）—— 并列
      旧：`pairs >= 5` 才进 routes，4 对只给 1.0 分且 routes 为空
      ⇒ 上层当"没有可行路线"，按纯标准形打 ⇒ **拆掉 1万2万 两面搭子**

## 实锤二：三个役种完全没识别（r58.74）

    · 小三元：白对/发对/中对 只被算成三个独立「役牌对子」，
      **没有「小三元」这条 2 番路线**（日麻最常见的高打点形之一）
    · 混老头：`_open_hand_yaku_routes` 里有（L6164），
      但做牌方向评分 `_evaluate_big_yaku_strength` 一直没实现
    · 三暗刻：2 暗刻 + **0 对子**时旧判据要求 `_pair_n >= 1` ⇒ 不认
      （「3条刻 8万刻 筒123 筒567 9条」实锤）

## 改动

    r58.73  `pairs == 4` ⇒ routes 加 '七对子(4对)'（分值不变 1.0）
    r58.74  新增小三元/大三元判据（3对/2刻+1对/3刻）
            新增混老头判据（全幺九字 + 有字牌）
            2 暗刻 + 0 对子 ⇒ '三暗刻(2刻)' 给 1.6 分

运行：python -X utf8 .workbuddy/tools/probe_r5873_yaku_routes.py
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


def ev(hand_txt):
    tl = [T(x) for x in hand_txt.split()]
    return g._evaluate_big_yaku_strength(tl, False)


print('=' * 68)
print('A. ★4 对子的七对子要进 routes（r58.73）★')
print('=' * 68)
_r = ev('3万 西 9筒 6筒 1万 2万 9筒 西 3条 4条 白 4条 3条')
print('    手牌 3万西9筒6筒1万2万9筒西3条4条白4条3条')
print('    路线分 %.2f  routes=%s' % (_r[0], _r[1]))
ck('A1 4 对子 ⇒ routes 出现七对子',
   any('七对子' in x for x in _r[1]), _r[1])
ck('A2 routes 不再为空（不再是"没有路线"）', bool(_r[1]))

print()
print('=' * 68)
print('B. ★小三元 / 大三元（r58.74）★')
print('=' * 68)
_r = ev('白 白 发 发 中 中 1万 2万 3万 5筒 6筒 7筒 9条')
print('    三对三元牌：路线分 %.2f  routes=%s' % (_r[0], _r[1]))
ck('B1 三对三元牌 ⇒ routes 出现小三元',
   any('小三元' in x for x in _r[1]), _r[1])
ck('B2 分值显著提升（旧 1.15 ⇒ 现 >= 8）', _r[0] >= 8.0, _r[0])

_r2 = ev('白 白 白 发 发 发 中 中 中 1万 2万 3万 5筒')
ck('B3 三刻三元牌 ⇒ 大三元',
   any('大三元' in x for x in _r2[1]), _r2[1])

print()
print('=' * 68)
print('C. ★混老头（r58.74）★')
print('=' * 68)
_r = ev('1万 1万 1万 9筒 9筒 9条 东 东 南 南 白 白 中')
print('    全幺九字：路线分 %.2f  routes=%s' % (_r[0], _r[1]))
ck('C1 routes 出现混老头', any('混老头' in x for x in _r[1]), _r[1])

print()
print('=' * 68)
print('D. ★2 暗刻 + 0 对子也要认（r58.74）★')
print('=' * 68)
_r = ev('3条 3条 3条 8万 8万 8万 1筒 2筒 3筒 5筒 6筒 7筒 9条')
print('    2 暗刻 0 对：路线分 %.2f  routes=%s' % (_r[0], _r[1]))
ck('D1 routes 出现三暗刻', any('三暗刻' in x for x in _r[1]), _r[1])
ck('D2 分值提升（旧 1.95 ⇒ 现 >= 3.4）', _r[0] >= 3.4, _r[0])

print()
print('=' * 68)
print('E. 零变化保护：普通牌不许虚高')
print('=' * 68)
_r = ev('2万 3万 4万 5筒 6筒 7筒 2条 3条 4条 6万 7万 8万 5万')
print('    普通断幺形：路线分 %.2f  routes=%s' % (_r[0], _r[1]))
ck('E1 普通牌 routes 仍为空（不虚报）', not _r[1], _r[1])
ck('E2 分值维持 5.00（三色方向），未被抬高',
   abs(_r[0] - 5.0) < 1e-6, _r[0])

print()
print('=' * 68)
print('F. 源码判据')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('F1 七对子4对进 routes', "routes.append('七对子(4对)')" in src)
ck('F2 小三元判据存在', "routes.append('小三元')" in src)
ck('F3 大三元判据存在', "routes.append('大三元')" in src)
ck('F4 混老头加进评分函数', "routes.append('混老头')" in src)
ck('F5 三暗刻2刻分支存在', "routes.append('三暗刻(2刻)')" in src)
ck('F6 用 MahjongTile 构造（不是未定义的 MT）',
   "cnt.get(MahjongTile('honor', _v), 0)" in src)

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
