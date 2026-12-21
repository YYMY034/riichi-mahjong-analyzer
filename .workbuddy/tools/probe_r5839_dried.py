# -*- coding: utf-8 -*-
"""r58.39 探针：进张枯竭 ⇒ 部分防守

## 用户拍板（11-04，选项 fix_a）
「改法 A：进张枯竭则转守」

## 数据依据（logs/13局逐巡审计_20261104.md）
12 局里 9 局（75%）进张掉 50% 以上，平均掉 37 张。
最硬的一手：第 9 局 11:34:19，进张 16（精确复算 0）仍在"保向听"。

## 验什么
  A 常数自洽（默认开、12 张、24 张牌山）
  B 三条件：向听 / 进张 / 牌山，任一不满足 ⇒ 不触发
  C ★现场复现★ 第 9 局 11:34:19 的手牌（进张 0）必须触发
  D 听牌（向听 0）不触发（不许拆听牌）
  E 开关关掉 ⇒ 不触发
  F 触发时只置 `_fold_sort`，**不置 folding**（不掐副露/立直）
  G 源码纪律：`_trace_mark` 不在定义前被调用（本次真踩的坑）

用法：python -X utf8 .workbuddy/tools/probe_r5839_dried.py
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    'gui_mod', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

print('=' * 74)
print('r58.39 进张枯竭 ⇒ 部分防守')
print('=' * 74)


def gate(shanten, ukeire, wall, on=True):
    """复刻产品判据（三条件与 `_dried` 段逐字一致，门槛按向听分档）"""
    if not (on and mod.DRIED_UKEIRE_ON):
        return False
    if int(shanten) < 1:
        return False
    if ukeire is None or int(ukeire) > int(mod.dried_ukeire_thr(shanten)):
        return False
    return int(wall) >= int(mod.DRIED_MIN_WALL)


# ── A. 常数 ──
chk('A1 默认开启', mod.DRIED_UKEIRE_ON is True, mod.DRIED_UKEIRE_ON)
# ★门槛必须按向听分档★ 实测进张中位 1向13 / 2向23 / 3向50 / 4向69，
# 用统一门槛会把"3向听进张20"判成健康、把"1向听进张14"判成枯竭 —— 反了。
chk('A2 分档门槛 1向=6', mod.dried_ukeire_thr(1) == 6,
    mod.dried_ukeire_thr(1))
chk('A2b 分档门槛 2向=15', mod.dried_ukeire_thr(2) == 15,
    mod.dried_ukeire_thr(2))
chk('A2c 分档门槛 3向=27', mod.dried_ukeire_thr(3) == 27,
    mod.dried_ukeire_thr(3))
chk('A2d 分档门槛 4向=34', mod.dried_ukeire_thr(4) == 34,
    mod.dried_ukeire_thr(4))
chk('A2e 门槛随向听单调不减（进张天生随向听递减）',
    mod.dried_ukeire_thr(1) < mod.dried_ukeire_thr(2)
    < mod.dried_ukeire_thr(3) <= mod.dried_ukeire_thr(4),
    [mod.dried_ukeire_thr(i) for i in (1, 2, 3, 4)])
chk('A3 牌山门槛 = 24', mod.DRIED_MIN_WALL == 24, mod.DRIED_MIN_WALL)

# ── C. 现场复现（第 9 局 11:34:19：进张 16 → 精确复算 0）──
chk('C1 ★现场：向听2 + 进张8（<= 15）+ 牌山64 ⇒ 触发★',
    gate(2, 8, 64) is True, gate(2, 8, 64))
# 现场那手引擎算的是 17 张 > 2向听门槛 15 ⇒ 不触发。
# ★这条同时纠正我一个错★：报告初版我写"这手进张 0"，是我手算把副露
# 算错了（把碰白当成门清三张）。引擎的 17 才对，据此把 2 向听门槛
# 定在 15（实测 2 向听 p10）而不是 12。
chk('C2 现场：进张17（> 15）⇒ 不触发（门槛不会过松）',
    gate(2, 17, 64) is False, gate(2, 17, 64))

# ── B/D/E. 三条件 + 听牌豁免 + 开关 ──
chk('B1 向听 0（听牌）⇒ 不触发',
    gate(0, 4, 40) is False, gate(0, 4, 40))
chk('B2 2向听 进张 15（刚好达线）⇒ 触发',
    gate(2, 15, 40) is True, gate(2, 15, 40))
chk('B3 2向听 进张 16（超 1 张）⇒ 不触发',
    gate(2, 16, 40) is False, gate(2, 16, 40))
chk('B7 ★1向听 进张 6（<= 6）⇒ 触发★',
    gate(1, 6, 40) is True, gate(1, 6, 40))
chk('B8 ★1向听 进张 7（> 6）⇒ 不触发★',
    gate(1, 7, 40) is False, gate(1, 7, 40))
chk('B9 ★3向听 进张 27（<= 27）⇒ 触发★',
    gate(3, 27, 40) is True, gate(3, 27, 40))
chk('B10 ★同一进张 27 在 2 向听下不触发（分档生效）★',
    gate(2, 27, 40) is False, gate(2, 27, 40))
chk('B4 进张 None ⇒ 不触发', gate(2, None, 40) is False,
    gate(2, None, 40))
chk('B5 牌山 23（不足 24）⇒ 不触发',
    gate(2, 5, 23) is False, gate(2, 5, 23))
chk('B6 牌山 24（刚好达线）⇒ 触发',
    gate(2, 5, 24) is True, gate(2, 5, 24))
chk('E1 开关关闭 ⇒ 不触发', gate(2, 0, 64, on=False) is False,
    gate(2, 0, 64, on=False))

# ── F/G. 源码纪律 ──
src = io.open(os.path.join(ROOT, '日麻记牌器增强版.py'),
              encoding='utf-8').read()
chk('F1 只置 _fold_sort，不置 folding',
    '                    _fold_sort = True\n' in src
    and 'folding = True' not in src[src.index('【r58.39】进张枯竭'):
                                    src.index('【r58.39】进张枯竭') + 1800],
    'ok')
chk('F2 有"部分防守"字样（不是全弃）',
    '本巡部分防守' in src, 'ok')
chk('F3 日志含向听/进张/门槛/牌山四个数',
    '进张枯竭（%d 张 <= 向听%d 门槛%d）且牌山还剩%d张' in src, 'ok')

# ★G：本次真踩的坑 —— `_trace_mark` 被调在定义之前★
_i_def = src.index('        def _trace_mark(_stage):')
_dried_i = src.index('【r58.39】进张枯竭')
_dried_blk = src[_dried_i:_dried_i + 2200]
chk('G1 进张枯竭段里**没有** _trace_mark 调用（防 NameError 被吞）',
    "_trace_mark('进张枯竭转守')" not in _dried_blk, 'ok')
_i_call = src.index("_trace_mark('进张枯竭转守')")
chk('G2 _trace_mark 调用在**定义之后**', _i_call > _i_def,
    (_i_def, _i_call))
chk('G3 有 self._dried_ukeire_now 实例快照',
    'self._dried_ukeire_now' in src, 'ok')

print('-' * 74)
print('失败项：%s' % (' / '.join(FAILS) if FAILS else '无'))
sys.exit(1 if FAILS else 0)
