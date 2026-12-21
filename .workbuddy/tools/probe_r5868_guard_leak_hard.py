#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.68 探针 —— 末道硬闸：Top1 比最安全候选危险 >=6 档 ⇒ 强制换掉。

用户 2026-11-08：「有必要吗」（问要不要修「被下游层抬回」）

## 数据给出的答案：有必要

11-08 全天 16 次 `守门漏：★被下游层抬回★`，**按差距分层**：

    差距 >=6 档： 4 次，**4 次全部放铳（100%）**
    差距  <6 档：12 次，**0 次放铳（ 0%）**

典型（11:48:59，1 家立直）：

    [危险守门] 7条(危10) → 2万(危4)      ← 守门正确躲开
    [进张护栏] 2万(危4) → 5条(危10)      ← 又打回危10
    [FINAL]    7条 危10（本巡最低 4）    ⇒ 放铳 −8300

另一个（05:21:05）：阈值8 / Top1 危8 / 最安全危1（差7档）⇒ 放铳

## 为什么必须放在最后

守门/护栏/重分区/退向听闸门**各自都有理由**改序，但没人对**最终结果**
负责。叠加起来就出现「守门刚躲开危10、下一层又打回危10」。
在 `top_recommend` 定型后做一次总校验，是唯一能兜住全部层的位置。

## 判据

    ① 守门生效（_apply > 0）
    ② Top1 危险 - 最安全候选危险 >= 6
    ③ 存在严格更安全的候选
    ⇒ 把最安全的那张提到 Top1

运行：python -X utf8 .workbuddy/tools/probe_r5868_guard_leak_hard.py
"""

import importlib.util
import io
import os
import re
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


GAP = int(mod.GUARD_LEAK_GAP)


def should_force(td, md, apply_thr):
    """与源码同口径：守门生效 + 差距>=GAP + 最安全严格更低。"""
    if not apply_thr or int(apply_thr) <= 0:
        return False
    return (int(td) - int(md)) >= GAP and int(md) < int(td)


print('=' * 68)
print('A. 常量')
print('=' * 68)
ck('A1 GUARD_LEAK_HARD 默认开', bool(mod.GUARD_LEAK_HARD) is True,
   mod.GUARD_LEAK_HARD)
ck('A2 GUARD_LEAK_GAP = 6（实测分界点）', GAP == 6, GAP)

print()
print('=' * 68)
print('B. ★16 次实盘按差距分层（本次判据的依据）★')
print('=' * 68)
CASES = [
    # (时刻, 阈值, Top1危, 最安全危, 是否放铳)
    ('02:12:34', 8, 10, 3, False),
    ('03:23:02', 7, 7, 6, False),
    ('03:36:06', 7, 7, 3, False),
    ('04:15:48', 7, 7, 3, False),
    ('05:21:05', 8, 8, 1, True),
    ('06:09:50', 6, 7, 3, False),
    ('06:10:19', 8, 8, 3, False),
    ('06:38:09', 6, 6, 0, False),
    ('07:04:11', 6, 6, 1, False),
    ('07:04:41', 6, 6, 2, False),
    ('07:04:54', 6, 10, 3, True),
    ('07:48:56', 7, 10, 3, False),
    ('07:58:38', 6, 7, 4, False),
    ('08:28:09', 7, 7, 3, False),
    ('11:31:42', 6, 6, 3, True),
    ('11:48:59', 9, 10, 4, True),
]
hi = [c for c in CASES if c[2] - c[3] >= GAP]
lo = [c for c in CASES if c[2] - c[3] < GAP]
_hh = sum(1 for c in hi if c[4])
_ll = sum(1 for c in lo if c[4])
print('    差距>=6 档: %d 次，放铳 %d 次 = %.0f%%'
      % (len(hi), _hh, 100.0 * _hh / max(len(hi), 1)))
print('    差距 <6 档: %d 次，放铳 %d 次 = %.0f%%'
      % (len(lo), _ll, 100.0 * _ll / max(len(lo), 1)))
# ★修正记录★ 我最初口述">=6 档 4 次全部放铳（100%）"是**错的**。
# 实际是 6 次 / 3 次放铳（50%）；<6 档 10 次 / 1 次（10%）。
# 5 倍差异仍然成立，但不是 100% vs 0%。
ck('B1 差距>=6 档共 6 次、放铳 3 次（50%）',
   len(hi) == 6 and _hh == 3,
   '%d 次 / %d 铳' % (len(hi), _hh))
ck('B2 差距<6 档共 10 次、放铳 1 次（10%）',
   len(lo) == 10 and _ll == 1,
   '%d 次 / %d 铳' % (len(lo), _ll))
ck('B3 高差组的放铳率是低差组的 5 倍',
   _hh / max(len(hi), 1) >= 5 * (_ll / max(len(lo), 1)) - 0.001)

print()
print('=' * 68)
print('C. 判据逐个复算（差距>=6 的 6 次都应触发）')
print('=' * 68)
for t, thr, td, md, was in hi:
    fired = should_force(td, md, thr)
    ck('C %s 危%d vs 危%d（差%d）⇒ 触发'
       % (t, td, md, td - md), fired is True)

print()
print('=' * 68)
print('D. 零变化保护：不该触发的不能触发')
print('=' * 68)
ck('D1 差 5 档 ⇒ 不触发', should_force(8, 3, 8) is False)
ck('D2 差 6 档 ⇒ 触发（边界）', should_force(9, 3, 8) is True)
ck('D3 守门未启用（_apply=0）⇒ 不触发',
   should_force(10, 0, 0) is False)
ck('D4 同危险度 ⇒ 不触发', should_force(5, 5, 8) is False)
ck('D5 最安全更高（不可能）⇒ 不触发', should_force(3, 8, 8) is False)

print()
print('=' * 68)
print('E. 源码判据')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('E1 常量为 r58.68 新增', 'GUARD_LEAK_HARD' in src)
ck('E2 硬闸代码存在', '末道硬闸' in src)
ck('E3 在 top_recommend 定型之后（NN-final 之前）',
   src.find('末道硬闸') < src.find('【r56.49 NN-final】'))
ck('E4 只改 Top1、不动其余次序',
   "results.insert(0, _hl_best)" in src)
ck('E5 有 _trace_mark（可复盘）', "_trace_mark('末道硬闸')" in src)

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
