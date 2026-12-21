#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.60 探针 —— 国士路线必须「明显领先」才算路线。

用户 2026-11-06：
  问「为啥这局直接把所有万都出了，字牌都还有」
  选「b吧，主要国士太明显也太容易被点炮」

## 实锤

19:37:12 起手 13 张：

    白 东 8条 1筒 北 1筒 5筒 9筒 9条 9条 西 5条 8条

  kinds=7（1筒/9筒/9条/东/西/北/白）
  kok=5  std=5        ← **并列**
  旧判据 `kinds>=7 and kok<=std` ⇒ True ⇒ 国士路线

随后连续打 2万 / 8万 / 9万 / 4万 / 1万 / 2万 —— 万子被清光，字牌全留。

两个"5 向听"含金量不同：
  国士 5 向听：13 种里只有 7 种，还差 6 种**指定牌**，且牌河一眼看出方向
  标准形 5 向听：进张 19~21 张，随便摸搭子都能推进

## 改法（B 案）

  `kok <= std`  ⇒  `kok <= std - KOKUSHI_ROUTE_LEAD`（默认 2）
  兜底 `kok <= KOKUSHI_ROUTE_NEAR`（默认 2）保留：役满就在眼前要做完

运行：python -X utf8 .workbuddy/tools/probe_r5860_kokushi_lead.py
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


def ev(txt, std, seen=False):
    g = GUI.__new__(GUI)
    g._kyuushu_seen = seen
    hand = [T(x) for x in txt.split() if x.strip()]
    return g._evaluate_kyuushu(hand, False, std)


print('=' * 68)
print('A. 常量')
print('=' * 68)
ck('A1 KOKUSHI_ROUTE_LEAD = 2',
   int(mod.KOKUSHI_ROUTE_LEAD) == 2, mod.KOKUSHI_ROUTE_LEAD)
ck('A2 KOKUSHI_ROUTE_NEAR = 2',
   int(mod.KOKUSHI_ROUTE_NEAR) == 2, mod.KOKUSHI_ROUTE_NEAR)

print()
print('=' * 68)
print('B. ★19:37:12 实盘那一手：并列 5 vs 5 不再走国士★')
print('=' * 68)
_i = ev('白 东 8条 1筒 北 1筒 5筒 9筒 9条 9条 西 5条 8条', 3)
print('    kinds=%s kok=%s std=%s' % (
    _i.get('kinds'), _i.get('kokushi_shanten'), _i.get('standard_shanten')))
ck('B1 kinds == 7（复现原局面）', _i.get('kinds') == 7, _i.get('kinds'))
ck('B2 国士 5 向听', _i.get('kokushi_shanten') == 5,
   _i.get('kokushi_shanten'))
ck('B3 标准 5 向听（与国士并列）', _i.get('standard_shanten') == 5,
   _i.get('standard_shanten'))
ck('B4 ★kok_viable = False（不再算路线）★',
   _i.get('kok_viable') is False, _i.get('kok_viable'))
ck('B5 ★kokushi_route = False（万子不会再被清光）★',
   _i.get('kokushi_route') is False, _i.get('kokushi_route'))

print()
print('=' * 68)
print('C. 真国士路线必须保留（不能改过头）')
print('=' * 68)
_c1 = ev('1万 9万 1筒 9筒 1条 9条 东 南 西 北 白 发 中', 0)
ck('C1 13 种全齐 ⇒ route=True', _c1.get('kokushi_route') is True,
   _c1.get('kokushi_route'))
ck('C2 国士 0 向听', _c1.get('kokushi_shanten') == 0,
   _c1.get('kokushi_shanten'))

_c2 = ev('1万 9万 1筒 9筒 1条 9条 东 南 西 北 白 白 2筒', 6)
ck('C3 国士 2 向听 ⇒ 兜底 NEAR 生效，仍是路线',
   _c2.get('kokushi_route') is True,
   'kok=%s std=%s' % (_c2.get('kokushi_shanten'),
                      _c2.get('standard_shanten')))

_c3 = ev('1万 9万 1筒 9筒 1条 9条 东 南 西 北 白 白 2筒 3筒', 7)
ck('C4 国士 3 向听 vs 标准 7 ⇒ 领先 4 档，路线成立',
   _c3.get('kokushi_route') is True,
   'kok=%s std=%s' % (_c3.get('kokushi_shanten'),
                      _c3.get('standard_shanten')))

print()
print('  -- 边界：判据算术（B 案核心：领先 1 档不成立）--')


def _route(kok, std, seen=False, viable=False):
    """与源码同口径的判据算术（用于边界穷举）。"""
    if kok <= int(mod.KOKUSHI_ROUTE_NEAR):
        return True
    if kok <= int(std) - int(mod.KOKUSHI_ROUTE_LEAD):
        return True
    if seen and kok <= std + 1:
        return True
    if viable:
        return True
    return False


ck('C5 5 vs 5（实盘那手）⇒ 不成立', _route(5, 5) is False)
ck('C6 3 vs 4（领先1档）⇒ 不成立', _route(3, 4) is False)
ck('C7 3 vs 5（领先2档）⇒ 成立', _route(3, 5) is True)
ck('C8 2 vs 9（NEAR 兜底）⇒ 成立', _route(2, 9) is True)
ck('C9 4 vs 6（领先2档）⇒ 成立', _route(4, 6) is True)
ck('C10 0 vs 0（已听国士）⇒ 成立', _route(0, 0) is True)

print()
print('=' * 68)
print('D. 源码判据（防止只改一处漏一处）')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read()
ck('D1 `kok <= std` 旧写法已不存在',
   'elif kok <= std:' not in src)
ck('D2 _kv 用 LEAD 收严',
   'int(kok) <= int(std) - int(KOKUSHI_ROUTE_LEAD)' in src)
ck('D3 route 用 LEAD 收严',
   'elif kok <= int(std) - int(KOKUSHI_ROUTE_LEAD):' in src)
ck('D4 route 保留 NEAR 兜底',
   'if kok <= int(KOKUSHI_ROUTE_NEAR):' in src)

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
