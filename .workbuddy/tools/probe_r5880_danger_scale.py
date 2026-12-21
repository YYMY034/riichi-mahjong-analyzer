#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.80 探针 —— 按 7052 次实测重标定危险度刻度。

用户 2026-11-08：
    「是你根本没有办法正确预测他要的牌，全都没中，这样相当于手里其实是
      安全牌可以打的，但是你给留手里了，当作了废牌」

## 实测（11-01~11-08 全部日志，7052 次 FINAL 决策）

    危险度   决策数   8秒内放铳   实际放铳率
      0      3673       46         **1.3%**
      1       999       17           1.7%
      2       679       29           4.3%
      3       440       30         **6.8%**
      4       297       18           6.1%
      5       244       19           7.8%
      6       144       12           8.3%
      7       504       32         **6.3%**   ← 危7 比危3 还低！
      8        39        5          12.8%
      9        33        7          21.2%

    总体 3.0%

★结论：危 3~7 全部挤在 6~8%，几乎没有区分度★
  真正的危险只有危 8（12.8%）/ 危 9（21.2%），合计只占 **1%** 的决策量。

## 病灶

守门有三处会把阈值往下压：
    · 听牌率 >= FOLD_WARN_TP(85%)  ⇒ 收紧到 **7**
    · 听牌率 >= FOLD_HOT_TP(99%)   ⇒ 收紧到 **6**
    · 终盘（牌山<=12）             ⇒ 收紧到 **6**
今天 1122 次「阈值收紧到 6」+ 1736 次「高危牌垫后」——
**为 6~8% 的风险付退向听/破坏牌面的代价**，正是用户说的
"把能打的牌当废牌留在手里"。

## 改法

    ENDGAME_DANGER_MIN  6 → **7**
    CHASE_LATE_THR     新增 = **8**（热局下限）
    FOLD_WARN_TP 档     7 → **8**

即：危 6/7 不再因"局面热"被整批判 dead。

运行：python -X utf8 .workbuddy/tools/probe_r5880_danger_scale.py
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


print('=' * 68)
print('A. 标定常量')
print('=' * 68)
ck('A1 SAFE_DANGER_THR = 8（基准线不变）',
   int(mod.SAFE_DANGER_THR) == 8, mod.SAFE_DANGER_THR)
ck('A2 ENDGAME_DANGER_MIN 6 → 7',
   int(mod.ENDGAME_DANGER_MIN) == 7, mod.ENDGAME_DANGER_MIN)
ck('A3 CHASE_LATE_THR = 8（热局下限）',
   int(mod.CHASE_LATE_THR) == 8, mod.CHASE_LATE_THR)

print()
print('=' * 68)
print('B. ★实测数据（本改动的全部依据）★')
print('=' * 68)
DATA = [
    (0, 3673, 46), (1, 999, 17), (2, 679, 29), (3, 440, 30),
    (4, 297, 18), (5, 244, 19), (6, 144, 12), (7, 504, 32),
    (8, 39, 5), (9, 33, 7),
]
print('    危险度  决策数   放铳   放铳率')
for d, n, k in DATA:
    print('      %-6d %-7d %-6d %.1f%%' % (d, n, k, 100.0 * k / n))

_r = {d: (100.0 * k / n) for d, n, k in DATA}
ck('B1 危7(6.3%) 与危3(6.8%) 几乎相同',
   abs(_r[7] - _r[3]) < 1.0, '%.1f vs %.1f' % (_r[7], _r[3]))
ck('B2 危7 甚至低于危5(7.8%)', _r[7] < _r[5], '%.1f < %.1f' % (_r[7], _r[5]))
ck('B3 危8/9 才是真危险（>10%）', _r[8] > 10 and _r[9] > 10)
ck('B4 危0 极安全（<2%）', _r[0] < 2.0, _r[0])

print()
print('=' * 68)
print('C. 三处收紧都抬高了')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('C1 听牌率档不再收紧到 7（改为 8）',
   'threshold = min(threshold, 8)' in src)
ck('C2 热局档走 CHASE_LATE_THR（不再是 6）',
   'threshold = min(threshold, CHASE_LATE_THR)' in src)
ck('C3 旧的"阈值收紧到 6/7"写法已不存在',
   'threshold = min(threshold, 6)' not in src
   and 'threshold = min(threshold, 7)' not in src)

print()
print('=' * 68)
print('D. 可回滚')
print('=' * 68)
ck('D1 ENDGAME_DANGER_MIN 走环境变量',
   'ZSMJ_ENDGAME_DANGER' in src)
ck('D2 CHASE_LATE_THR 走环境变量',
   'ZSMJ_HOT_THR' in src)

print()
print('=' * 68)
print('E. 另一件事：r5823 探针的旧期望已同步更新')
print('=' * 68)
_p = os.path.join(ROOT, '.workbuddy', 'tools',
                  'probe_r5823_tenpai_thr_recal.py')
_ps = open(_p, encoding='utf-8').read()
ck('E1 端点期望已改为全 8',
   'cases = [(0, 8), (84, 8), (85, 8), (86, 8), (98, 8), (99, 8), (100, 8)]'
   in _ps)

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
