#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.77 探针 —— 赤宝保值：打 5 时优先打普通那张，赤宝留手里。

用户 2026-11-08：
    「还有红宝牌呢，同样两个牌要出不是宝牌的那个牌，也可以根据宝牌来截留一下」

## 关键限制（决定了实现位置）

`MahjongTile.is_red` 是 `compare=False`（不参与 eq/hash）：
    普通5筒 == 赤5筒 ⇒ True
    hash 相同
⇒ 牌效/排序/去重全程把两者当同一张（**这是对的**，牌型价值完全相同）。
⇒ 只能在**出牌注入那一刻**决定发哪个 wire 编码：
    普通5 = '5p'    赤5 = '0p'

## 现状缺口

17524 行注释写着「`_resolve_wire_tile` 手切分支就是优先普通 5」，
但**这个方法在全仓根本不存在**（仅这一处提及）⇒ 实际注入时
`_cn_to_code('5p')` 给什么就发什么，很可能发的是赤 5。

## 改法

`_fire_auto_play` 里，`code = self._cn_to_code(tile_cn)` 之后：
    目标牌是 5，且手里**同时**有普通 5 和赤 5 ⇒ 改发普通 5 的编码。
只改编码，不动牌名/排序/其余链路。

## 顺带确认：普通宝牌的保护**早就有了**

`dora_value` 分档（12574 行起）：
    · 手里 >=2 张宝牌          ⇒ 保护降到 1.0（打 1 张还剩）
    · 宝牌对子但拆了结构受损    ⇒ 保护 5.0
    · 手里 1 张宝牌            ⇒ 5.0 × 靠张能力
    · 坎张等宝牌（dora_route）  ⇒ 额外保护
⇒ 只有「赤宝」这一维之前是缺的。

运行：python -X utf8 .workbuddy/tools/probe_r5877_red_dora.py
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

MT = mod.MahjongTile
PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


print('=' * 68)
print('A. is_red 的语义（决定了实现位置）')
print('=' * 68)
_a = MT('pin', 5)
_b = MT('pin', 5, is_red=True)
ck('A1 普通5 的 is_red=False', _a.is_red is False)
ck('A2 赤5   的 is_red=True', _b.is_red is True)
ck('A3 两者 eq 相等（牌型价值相同，排序不该区分）', _a == _b)
ck('A4 hash 相同（去重会合并）', hash(_a) == hash(_b))
print('    ⇒ 只能在"出牌注入"那一刻决定发 5p 还是 0p')

print()
print('=' * 68)
print('B. 编码约定')
print('=' * 68)
_enc = {'man': '5m', 'pin': '5p', 'sou': '5s'}
_red = {'man': '0m', 'pin': '0p', 'sou': '0s'}
print('    普通5: %s' % _enc)
print('    赤  5: %s' % _red)
ck('B1 普通5 与赤5 编码不同（可分）',
   all(_enc[k] != _red[k] for k in _enc))

print()
print('=' * 68)
print('C. 源码判据')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
_i = src.find('赤宝保值：手里 5%s 有普通')
ck('C1 红宝牌保值代码存在', _i > 0)
_j = src.rfind('def _fire_auto_play', 0, _i)
ck('C2 位于 _fire_auto_play 内（出牌注入处）', _j > 0)
_k = src.find('code = self._cn_to_code(tile_cn)', _j)
ck('C3 在 code 计算之后（能改编码）', _j < _k < _i)
ck('C4 同时检查普通5 和赤5 都存在',
   '_plain5 and _red5' in src)
ck('C5 改发普通 5 编码',
   "_plain_code = '5' + {'man': 'm', 'pin': 'p'," in src)
ck('C6 有留痕日志', '赤宝保值：' in src)

print()
print('=' * 68)
print('D. 普通宝牌的保护早就有了（本次不动）')
print('=' * 68)
ck('D1 dora_value 分档存在', 'dora_value = 5.0' in src)
ck('D2 2张宝牌时降保护', 'still_forms_shuntsu' in src)
ck('D3 坎张等宝牌保护存在', 'dora_route' in src)
print('    ⇒ 只有"赤宝"这一维之前缺，本次补上')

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
