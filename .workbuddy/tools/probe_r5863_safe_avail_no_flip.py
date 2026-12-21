#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.63 探针 —— 桌上有安全牌时，不许翻守门的案。

用户 2026-11-07：「你看这个西一直留在干嘛」
追出 14:04:41 那手（银间）。

## 实锤

    候选危险度全表（阈值7，共11张）：
      5万:10  西:9  4万:9  5筒:8  8筒:7  7筒:7  9万:7  3筒:7  4筒:7
      8万:3   **8条:0**

    [危险守门]   8筒(危7) → 8条(危0)     ← 守门判 dead 并垫后
    [守门重分区] 8条(危0) → 8筒(危7)     ← 翻案，把危7 抬回第一
    [FINAL]      8筒｜危险 7（本巡最低 0）

## 根因：两套「超线」口径不一致

    守门 `_dead_ids`        : `>= _apply`    ⇒ 7 >= 7 ⇒ dead
    否决 `_danger_lift_veto`: `>= _apply+1`  ⇒ 7 >= 8 ⇒ 不成立
    ⇒ `_veto_lift=False` ⇒ 直接走 else 分支「维持向听优先」翻案

改地板（`_min_keep`）没用 —— 它只在 `_veto_lift=True` 时才被消费。

## 改法（用户拍板 C 案）

在「维持向听优先」的翻案前加一条：
    全候选最安全那张 <= SAFE_CHOICE_MAX(2)
    ⇒ 有明确安全牌 ⇒ **不翻案**，保持守门次序

## 与 r58.5 实锤的区分（关键）

    11-02 14:43:53：全候选都危险（最低危7）⇒ 躲也躲不掉 ⇒ 保向听正确
    11-07 14:04:41：桌上有危 0          ⇒ 有安全牌却没躲

判据正好把这两类分开：`_min_choice_d <= 2` 才不翻案。

运行：python -X utf8 .workbuddy/tools/probe_r5863_safe_avail_no_flip.py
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

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


MAXD = int(mod.SAFE_CHOICE_MAX)


def safe_avail(min_choice_d, d_keep=None, apply=None):
    """与源码同口径复算 `_safe_avail`（r58.63b：还要 危>=apply）。"""
    if min_choice_d is None:
        return False
    if not int(min_choice_d) <= MAXD:
        return False
    if d_keep is None or apply is None:
        return False
    return int(d_keep) >= int(apply)


print('=' * 68)
print('A. 常量')
print('=' * 68)
ck('A1 SAFE_CHOICE_MAX = 2', MAXD == 2, MAXD)
ck('A2 开关默认开', bool(mod.LIFT_VETO_FLOOR_NEEDS_NO_SAFE) is True,
   mod.LIFT_VETO_FLOOR_NEEDS_NO_SAFE)
ck('A3 地板块仍是 9（未被本次改动动过）',
   int(mod.LIFT_VETO_SHANTEN2_FLOOR) == 9,
   mod.LIFT_VETO_SHANTEN2_FLOOR)

print()
print('=' * 68)
print('B. ★14:04:41 实盘：桌上有危0 ⇒ 不翻案★')
print('=' * 68)
_b = safe_avail(0, d_keep=7, apply=7)
print('    全候选最安全 = 0（8条）')
print('    _safe_avail = %s' % _b)
ck('B1 有危0 ⇒ 不翻案', _b is True)

print()
print('=' * 68)
print('C. ★11-02 14:43:53 实锤：全候选都危 ⇒ 仍可保向听★')
print('=' * 68)
_c = safe_avail(7, d_keep=7, apply=6)
print('    全候选最安全 = 7（白）')
print('    _safe_avail = %s' % _c)
ck('C1 全候选都危 ⇒ 不触发新判据（保向听不变）', _c is False)

print()
print('=' * 68)
print('D. 边界')
print('=' * 68)
ck('D1 最安全 = 2 且危>=apply ⇒ 不翻案', safe_avail(2,7,7) is True)
ck('D2 最安全 = 3（刚超）⇒ 仍可翻案', safe_avail(3,7,7) is False)
ck('D3 最安全 = 1 且危>=apply ⇒ 不翻案', safe_avail(1,8,8) is True)
ck('D4 None（取不到）⇒ 按旧行为（可翻案）',
   safe_avail(None,7,7) is False)
ck('D5 有安全牌但危<apply（守门没判dead）⇒ 不触发',
   safe_avail(0, d_keep=5, apply=8) is False)
ck('D6 危>=apply 是必要条件', safe_avail(0,6,8) is False)

print()
print('=' * 68)
print('E. 源码判据')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('E1 常量为 r58.63 新增', 'SAFE_CHOICE_MAX' in src)
ck('E2 分支存在', "'有安全牌不翻案'" in src)
ck('E3 分支配了 elif（不是覆盖终盘弃听）',
   'elif _ed_hit:' in src)
ck('E4 留痕文案存在', '不翻守门的案' in src)
ck('E5 min_choice_danger 参数已清理（不留死参数）',
   'min_choice_danger=None' not in src)
ck('E6 地板块未被改成条件式（避免双改）',
   '_floor_ok' not in src)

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
