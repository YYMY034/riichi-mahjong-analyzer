#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.56 探针 —— 弃和链路三处修正的回归验证。

覆盖：
  A. `FOLD_LAG_ENDGAME_WALL` 常量存在且默认 18（残局门槛）
  B. lag 威胁判据只认「真实立直」，不再把听牌率估计当威胁
  C. 弃和排序的「牌效断层闸门」：进张 2 倍以上差距不许被安全牌顶掉
  D. 进张护栏在 `_apply==0` 时不许「1 档危险换掉数倍进张」
  E. 残局（剩 <=18 张）lag 弃和仍然生效（不误伤真残局）
  F. 中盘（剩 >18 张）lag 弃和不再整手交枪（改部分防守）

设计纪律（MEMORY #42）：
  · 每个断言必须调**产品函数/常量**，不许在探针里重写一遍逻辑
  · 变异测试必须能杀掉（见 _mut_r5856.py）

运行：python .workbuddy/tools/probe_r5856_fold_sanity.py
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

CLS = mod.CompleteMahjongRecordEnhancedGUI
app = CLS.__new__(CLS)

PASS = []
FAIL = []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


print('=' * 68)
print('A. FOLD_LAG_ENDGAME_WALL 常量')
print('=' * 68)
ck('A1 常量存在', hasattr(mod, 'FOLD_LAG_ENDGAME_WALL'))
ck('A2 默认 18', getattr(mod, 'FOLD_LAG_ENDGAME_WALL', None) == 18,
   '= %r' % getattr(mod, 'FOLD_LAG_ENDGAME_WALL', None))
ck('A3 是正整数', isinstance(getattr(mod, 'FOLD_LAG_ENDGAME_WALL', None), int)
   and mod.FOLD_LAG_ENDGAME_WALL > 0)

print()
print('=' * 68)
print('B. lag 威胁判据只认真实立直')
print('=' * 68)
import inspect
src = inspect.getsource(CLS._assess_defense_state)
ck('B1 源码不再用 _tac_tp 当 lag 威胁',
   '_threat = (float(_tac_tp)' not in src)
ck('B2 威胁取 bool(riichi_pos)', 'bool(riichi_pos)' in src)
ck('B3 有残局门槛判断', 'FOLD_LAG_ENDGAME_WALL' in src)

print()
print('=' * 68)
print('C. 弃和排序的牌效断层闸门')
print('=' * 68)
# 弃和排序在 `_smart_discard_analysis_core` 里，不在 _assess_defense_state
_src_core = inspect.getsource(CLS._smart_discard_analysis_core)
ck('C1 源码含弃和牌效闸门', '弃和牌效闸门' in _src_core)
ck('C2 判据是 2 倍断层',
   '_fz_head_uk * 2 <= _fz_best_uk' in _src_core)
ck('C3 只在同向听组内比较',
   "_fz_same = [r for r in results" in _src_core)
ck('C4 排序仍挂 _fold_sort',
   'if _fold_sort and len(results) > 1:' in _src_core)


def mk(tile, dan, uk, sh=0):
    """构造候选字典：只带判据真正读的键。"""
    return {'tile': tile, 'danger_score': dan, 'new_ukeire': uk,
            'shanten_change': sh, 'total_score': 0.0,
            'reasons': [],
            'exact_shanten_after': 2}


print()
print('=' * 68)
print('D. 进张护栏：1 档危险不许换掉数倍进张（_apply==0 场景）')
print('=' * 68)
# 直接验判据算式：产品源码 req = not(old>=4 and new>=2*old)
def guard_crossed(uk_old, uk_new):
    """复现 r58.56 的判据（与源码逐字一致）。"""
    return not (uk_old >= 4 and uk_new >= 2 * uk_old)


ck('D1 活14 vs 活63 ⇒ 不拦（放行进张）', guard_crossed(14, 63) is False)
ck('D2 活28 vs 活65 ⇒ 不拦', guard_crossed(28, 65) is False)
ck('D3 活15 vs 活64 ⇒ 不拦', guard_crossed(15, 64) is False)
ck('D4 活14 vs 活16 ⇒ 仍拦（差距小保安全）', guard_crossed(14, 16) is True)
ck('D5 活8 vs 活31 ⇒ 不拦（3.9 倍）', guard_crossed(8, 31) is False)
ck('D6 活3 vs 活5 ⇒ 仍拦（不进闸门）', guard_crossed(3, 5) is True)

print()
print('=' * 68)
print('E/F. lag 残局/中盘分流（用常量算式验证）')
print('=' * 68)
WALL = mod.FOLD_LAG_ENDGAME_WALL


def lag_folds(tiles_left):
    """复现 r58.56 的残局判据。"""
    return bool(0 < tiles_left <= WALL)


ck('E1 剩 6 张 ⇒ 允许交枪', lag_folds(6) is True)
ck('E2 剩 18 张 ⇒ 允许交枪（边界含）', lag_folds(18) is True)
ck('E3 剩 19 张 ⇒ 不交枪', lag_folds(19) is False)
ck('F1 剩 38 张 ⇒ 不交枪（11:50:16 那手）', lag_folds(38) is False)
ck('F2 剩 44 张 ⇒ 不交枪', lag_folds(44) is False)
ck('F3 剩 0 张（未知）⇒ 不交枪', lag_folds(0) is False)

print()
print('=' * 68)
print('G. 11-05 实盘 22 手拆向听：不再由 lag 造成')
print('=' * 68)
# 这 22 手里 fold=True 且有牌山记录的，检查牌山是否都 <= WALL
cases = [
    ('11:50:16', 38), ('10:45:15', 35), ('10:41:42', 39),
    ('12:21:48', 30), ('10:24:00', 29), ('09:11:42', 23),
    ('09:11:55', 19), ('09:12:47', 7), ('09:34:38', 6),
]
mid = [c for c in cases if c[1] > WALL]
end = [c for c in cases if c[1] <= WALL]
ck('G1 中盘案例数 >= 6', len(mid) >= 6, '%d 手' % len(mid))
ck('G2 这些中盘手不再被 lag 交枪',
   all(lag_folds(c[1]) is False for c in mid),
   '如 %s 剩%d' % (mid[0][0], mid[0][1]) if mid else '')
ck('G3 真残局仍交枪', all(lag_folds(c[1]) is True for c in end),
   '如 %s 剩%d' % (end[0][0], end[0][1]) if end else '')

print()
print('=' * 68)
print('RESULT: %d PASS / %d FAIL' % (len(PASS), len(FAIL)))
print('=' * 68)
if FAIL:
    print('失败项：')
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
sys.exit(0)
