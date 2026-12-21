#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.67/r58.68 探针 —— 结果反查 + 分档否决 + 变异器加固。

用户 2026-11-06：「怎么让这些不确定变为确定」

## 三件事

### ① 结果反查（新工具 `decision_outcome_replay.py`）

把「我方每次出牌」与「N 秒内的和牌事件」配对。三天跑出：

    被下游层改回 + 之后点炮，共 10 次：
        守门重分区               5 次
        退向听闸门               2 次   ← 本补丁针对
        NN重排 / 向听硬约束 / 多家立直禁推  3 次

其中两手：`打 3s 危9（最低0）→ 点炮2番` / `打 5z 危7（最低0）→ 点炮6番`。

### ② 退向听闸门的危险差门槛按向听分档

`DANGER_GAP_MIN=4` 的标定来自 2026-11-02 那手，而那是**已听牌**
（注释原文"为 1 档危险把**听牌**拆了"）。
向听 1 时退一档只是损失部分和率，门槛应该是 2。

### ③ 变异器加固

今天产品文件被清空 3 次（0 字节）。根因：旧变异器原地改写产品文件，
靠 `finally` 恢复 —— SIGKILL 时 finally 不执行，`open(SRC,'w')` 已截断。
20 个变异器已加 atexit + 信号 + 落盘备份三重保护。

运行：python -X utf8 .workbuddy/tools/probe_r5867_outcome.py
"""

import importlib.util
import inspect
import io
import os
import sys

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

_spec = importlib.util.spec_from_file_location(
    'enh', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

GUI = mod.CompleteMahjongRecordEnhancedGUI

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


print('=' * 68)
print('A. 退向听闸门：危险差门槛按向听分档')
print('=' * 68)
ck('A1 常量 DANGER_GAP_MIN 仍是 4',
   int(mod.DANGER_GAP_MIN) == 4, mod.DANGER_GAP_MIN)
ck('A2 新常量 DANGER_GAP_MIN_SHANTEN1 存在',
   hasattr(mod, 'DANGER_GAP_MIN_SHANTEN1'))
ck('A3 默认值 2', int(getattr(mod, 'DANGER_GAP_MIN_SHANTEN1', 0)) == 2,
   getattr(mod, 'DANGER_GAP_MIN_SHANTEN1', None))

_sig = inspect.signature(GUI._danger_gap_veto)
ck('A4 签名接受 base_shanten', 'base_shanten' in str(_sig), str(_sig))

print()
print('  -- 11:55:13 那手：白(危7) vs 1筒(危4)，守门线 6，向听 1 --')
_v1 = GUI._danger_gap_veto(7, 4, 6, base_shanten=1)
print('    向听1 ⇒ _danger_gap_veto(7,4,6) = %s' % _v1)
ck('A5 向听 1 时差 3 档 ⇒ 拦住（旧版会放行）', _v1 is True)

print()
print('  -- 听牌档必须保持原值（拆听代价大）--')
_v0 = GUI._danger_gap_veto(7, 4, 6, base_shanten=0)
ck('A6 听牌时差 3 档 ⇒ 不拦（原口径 4）', _v0 is False, _v0)
_v0b = GUI._danger_gap_veto(10, 0, 6, base_shanten=0)
ck('A7 听牌时差 10 档 ⇒ 仍拦（原保护不退化）', _v0b is True)

print()
print('  -- 向听1 的边界 --')
ck('A8 向听1 差 2 档 ⇒ 拦', GUI._danger_gap_veto(7, 5, 6,
                                              base_shanten=1) is True)
ck('A9 向听1 差 1 档 ⇒ 不拦', GUI._danger_gap_veto(7, 6, 6,
                                               base_shanten=1) is False)

print()
print('  -- 向后兼容：不传 base_shanten 时行为不变 --')
ck('A10 不传 ⇒ 用 4（旧口径）',
   GUI._danger_gap_veto(7, 4, 6) is False)
ck('A11 不传 + 差 4 ⇒ 拦',
   GUI._danger_gap_veto(8, 4, 6) is True)

print()
print('  -- 调用点真的传了向听 --')
_src = inspect.getsource(GUI._smart_discard_analysis_core)
ck('A12 调用点传 base_shanten',
   'base_shanten=_sh_now' in _src)

print()
print('=' * 68)
print('B. 结果反查工具在位')
print('=' * 68)
TOOLS = HERE
for _n in ('decision_outcome_replay.py', 'harden_mutators.py'):
    ck('B1 %s 存在' % _n, os.path.exists(os.path.join(TOOLS, _n)))

_txt = io.open(os.path.join(TOOLS, 'decision_outcome_replay.py'),
               encoding='utf-8').read()
ck('B2 反查工具解析 [PLAY] 注入出牌', '注入出牌' in _txt)
ck('B3 反查工具解析 [PLAY] 落地确认', '落地确认' in _txt)
ck('B4 反查工具解析 ⚠被改回', '被改回' in _txt)
ck('B5 反查工具解析 🎉 和牌', '🎉' in _txt)
ck('B6 有"确认点炮"分类', '确认点炮' in _txt)
ck('B7 有"被改回 + 点炮"分类', '被下游层改回' in _txt)

print()
print('=' * 68)
print('C. 变异器加固')
print('=' * 68)
_txt2 = io.open(os.path.join(TOOLS, 'harden_mutators.py'),
                encoding='utf-8').read()
ck('C1 加固工具存在 atexit', 'atexit' in _txt2)
ck('C2 有信号处理', "SIGTERM" in _txt2)
ck('C3 有落盘备份', '.r5868bak' in _txt2)
ck('C4 快照为空时从备份恢复', '从已有备份恢复' in _txt2 or
   '从备份恢复' in _txt2)

# 统计已加固的变异器数
import glob
_n_hard = 0
_n_raw = 0
for f in glob.glob(os.path.join(TOOLS, '_mut_*.py')):
    try:
        s = io.open(f, encoding='utf-8', errors='replace').read()
    except Exception:
        continue
    if 'r58.68-process-guard' in s:
        _n_hard += 1
    elif 'r58.68-DISABLED' in s:
        pass                    # 已标记停用（插入会破坏语法）
    elif 'mkdtemp' not in s and "open(SRC, 'w'" in s:
        _n_raw += 1
print('    已加固 %d 个｜仍未加固 %d 个' % (_n_hard, _n_raw))
ck('C5 至少 20 个变异器已加固', _n_hard >= 20, _n_hard)
ck('C6 没有遗漏的裸写盘变异器', _n_raw == 0, _n_raw)

print()
print('=' * 68)
print('RESULT: %d PASS / %d FAIL' % (len(PASS), len(FAIL)))
print('=' * 68)
if FAIL:
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
sys.exit(0)
