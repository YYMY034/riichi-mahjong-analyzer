# -*- coding: utf-8 -*-
"""r58.5 探针：2 向听及以上，否决门槛不许随阈值收紧一起漂

用户实锤（2026-11-02 14:44）原话：
    "为什么打出两个6万，不是有四五万吗"

现场（logs/auto_debug_20261102.log，14:43:41 / 14:43:54 连续两巡打 6万）：
```
[14:43:53] 局面高危(最高对手听牌率93%)且未听牌(向听2) ⇒ 守门阈值收紧到 6（原 8）
[14:43:53] 保向听组全是危险牌(白/2条/4万/8万/6筒/5筒/7万)
          且明显超线(危险7 >= 门槛7)，退向听里有安全牌(危险0)
          ⇒ 否决向听优先，保持安全牌打头
[14:43:54] 注入出牌 6万      ← 第二张 6万，456 顺子被拆
[14:43:55] 场况弃和暂缓：…且向听3    ← 打之前是向听 2
```

根因：`_lift_veto_min_danger` 未听牌时返回 `thr + 1`。
阈值 8 ⇒ 门槛 9（合理）；阈值被"局面高危"收紧到 6 ⇒ 门槛 **7**。
同一张危险 7，在阈值 8 下是安全牌，在阈值 6 下成了"明显超线" —— **判据漂移**。

立论缺口：该函数注释只论证了「1→2 向听不算判死刑」，代码却对**所有**
`>=1 向听` 一视同仁，包括 2→3（和率 3% → 0.5%，基本判死刑）。

修法：`base_shanten >= 2` 时门槛不低于 `LIFT_VETO_SHANTEN2_FLOOR`（默认 9）。
阈值正常(8) 时 `thr+1 = 9` ⇒ 与旧口径完全一致，零回归面。

断言：
  A `_lift_veto_min_danger` 纯函数表（2 向听抬到 9 / 1 向听不变 / 听牌不变）
  B 14:43:53 那组的判据组合：旧口径否决、新口径不否决
  C `_danger_lift_veto(7,0,6)` 本身仍是 True（说明改的是门槛，不是改它）
  D `ZSMJ_LIFT_VETO_FLOOR2=0` 回旧口径
  E 默认值 = 9

用法: python probe_r5805_lift_floor2.py
"""
import io
import os
import sys
import importlib.util

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
os.environ.setdefault('ZSMJ_NO_LOCK', '1')
GUI_FILE = os.environ.get('ZSMJ_GUI_FILE') or os.path.join(
    ROOT, '日麻记牌器增强版.py')

spec = importlib.util.spec_from_file_location('zsmj_r585', GUI_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

import bb_sim2  # noqa: E402

app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app

FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print('  ✅ %s' % name)
    else:
        print('  ❌ %s  %s' % (name, detail))
        FAILS.append(name)


M = GUI._lift_veto_min_danger
FLOOR = mod.LIFT_VETO_SHANTEN2_FLOOR

print('=' * 74)
print('r58.5 探针：2 向听及以上的否决门槛')
print('=' * 74)
print('LIFT_VETO_SHANTEN2_FLOOR =', FLOOR,
      '/ SAFE_DANGER_THR =', mod.SAFE_DANGER_THR,
      '/ _EXTREME_VETO =', GUI._EXTREME_VETO)

# ══════════════════════════════════════════════════════════════════
# A 纯函数表
# ══════════════════════════════════════════════════════════════════
print('\n[A] `_lift_veto_min_danger(base_shanten, thr)`')
ck('A1 ★2 向听 + 阈值被收紧到 6 ⇒ 门槛 9（不是 7）★',
   M(2, 6) == 9, 'got %r' % (M(2, 6),))
ck('A2 2 向听 + 阈值 7 ⇒ 门槛 9（不是 8）',
   M(2, 7) == 9, 'got %r' % (M(2, 7),))
ck('A3 2 向听 + 阈值正常 8 ⇒ 门槛 9（与旧口径一致，零回归）',
   M(2, 8) == 9, 'got %r' % (M(2, 8),))
ck('A4 3 向听 + 阈值 6 ⇒ 门槛 9',
   M(3, 6) == 9, 'got %r' % (M(3, 6),))
ck('A5 ★1 向听 + 阈值 6 ⇒ 门槛仍 7（立论"1→2 不算判死刑"保留）★',
   M(1, 6) == 7, 'got %r' % (M(1, 6),))
ck('A6 1 向听 + 阈值 8 ⇒ 门槛 9（旧口径）',
   M(1, 8) == 9, 'got %r' % (M(1, 8),))
ck('A7 已听牌 + 阈值 6 ⇒ 门槛 10（r57.95 口径不变）',
   M(0, 6) == 10, 'got %r' % (M(0, 6),))
ck('A8 已听牌 + 阈值 8 ⇒ 门槛 10',
   M(0, 8) == 10, 'got %r' % (M(0, 8),))
ck('A9 阈值 0（守门没启用）⇒ None',
   M(2, 0) is None, 'got %r' % (M(2, 0),))

# ══════════════════════════════════════════════════════════════════
# B 14:43:53 那组的判据组合
# ══════════════════════════════════════════════════════════════════
print('\n[B] 14:43:53 现场：向听2 / 阈值6 / 保向听组最安全 7 / 退向听有 0')
_D_KEEP, _D_DROP, _THR, _SH = 7, 0, 6, 2

_lift_raw = GUI._danger_lift_veto(_D_KEEP, _D_DROP, _THR)
print('    `_danger_lift_veto(7, 0, 6)` = %r' % (_lift_raw,))
ck('B1 前提：r57.47 的三条判据本身命中（超线1档/对方安全2档/差7档）',
   _lift_raw is True, 'got %r' % (_lift_raw,))

_min_keep = M(_SH, _THR, opp_tenpai=93.0, tiles_left=29)
print('    `_lift_veto_min_danger(2, 6, opp=93, tiles=29)` = %r' % (_min_keep,))
veto_new = bool(_D_KEEP >= _min_keep)
ck('B2 ★新口径：7 >= 9 不成立 ⇒ 不否决（保向听，不拆 456）★',
   veto_new is False, '7 >= %r' % (_min_keep,))

_old_keep = _THR + GUI._LIFT_VETO_OVER          # 旧口径 = 7
veto_old = bool(_D_KEEP >= _old_keep)
ck('B3 旧口径：7 >= 7 成立 ⇒ 否决（病根复现）',
   veto_old is True, '7 >= %r' % (_old_keep,))

# ══════════════════════════════════════════════════════════════════
# C 改的是门槛，不是 `_danger_lift_veto` 本身
# ══════════════════════════════════════════════════════════════════
print('\n[C] 边界：别把 `_danger_lift_veto` 也一起改了')
ck('C1 危险 9 vs 0、阈值 6、2 向听 ⇒ 仍然否决（9 >= 9）',
   bool(9 >= M(2, 6)) is True, '门槛 %r' % (M(2, 6),))
ck('C2 危险 10 vs 0、阈值 8、2 向听 ⇒ 仍然否决',
   bool(10 >= M(2, 8)) is True, '门槛 %r' % (M(2, 8),))
ck('C3 危险 8 vs 0、阈值 6、2 向听 ⇒ 不否决（8 < 9）',
   bool(8 >= M(2, 6)) is False, '门槛 %r' % (M(2, 6),))

# ══════════════════════════════════════════════════════════════════
# D 开关
# ══════════════════════════════════════════════════════════════════
print('\n[D] ZSMJ_LIFT_VETO_FLOOR2=0 ⇒ 回旧口径')
_old = mod.LIFT_VETO_SHANTEN2_FLOOR
try:
    mod.LIFT_VETO_SHANTEN2_FLOOR = 0
    ck('D1 关掉后 2 向听 + 阈值 6 ⇒ 7（旧口径）',
       M(2, 6) == 7, 'got %r' % (M(2, 6),))
finally:
    mod.LIFT_VETO_SHANTEN2_FLOOR = _old

# ══════════════════════════════════════════════════════════════════
# E 默认值
# ══════════════════════════════════════════════════════════════════
print('\n[E] 默认值')
ck('E1 LIFT_VETO_SHANTEN2_FLOOR 默认 9',
   int(mod.LIFT_VETO_SHANTEN2_FLOOR) == 9,
   'got %r' % (mod.LIFT_VETO_SHANTEN2_FLOOR,))
ck('E2 与 SAFE_DANGER_THR+1 一致（阈值没被收紧时零回归）',
   int(mod.LIFT_VETO_SHANTEN2_FLOOR) == int(mod.SAFE_DANGER_THR) + 1,
   '%r vs %r' % (mod.LIFT_VETO_SHANTEN2_FLOOR, mod.SAFE_DANGER_THR + 1))

print()
print('=' * 74)
if FAILS:
    print('结果: %d 项 FAIL —— %s' % (len(FAILS), ', '.join(FAILS)))
else:
    print('结果: 全部 PASS')
print('=' * 74)
sys.exit(1 if FAILS else 0)
