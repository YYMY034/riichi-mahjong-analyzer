# -*- coding: utf-8 -*-
"""r60.00 探针：早巡大番门槛抬高旋钮（与减免对称，默认 0 = 零行为变化）。"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

src = open(SRC, encoding='utf-8').read()
chk('S1 常量默认 0（零行为变化）',
    "ZSMJ_RIICHI_EARLY_RAISE', '0'" in src
    and mod.RIICHI_EARLY_POT_RAISE == 0.0)
chk('S2 减免常量默认 1.5 不变',
    "ZSMJ_RIICHI_EARLY_RELIEF', '1.5'" in src
    and mod.RIICHI_EARLY_POT_RELIEF == 1.5)
chk('S3 墙阈值常量默认 40 不变',
    "ZSMJ_RIICHI_EARLY_WALL', '40'" in src
    and mod.RIICHI_EARLY_WALL_MIN == 40)
i_rel = src.find('if (RIICHI_EARLY_POT_RELIEF > 0 and _tl_10 >= RIICHI_EARLY_WALL_MIN):')
i_rais = src.find('if (RIICHI_EARLY_POT_RAISE > 0 and _tl_10 >= RIICHI_EARLY_WALL_MIN):')
chk('S4 抬高紧跟减免、同一墙条件',
    0 < i_rel < i_rais < i_rel + 400, (i_rel, i_rais))
chk('S5 抬高是加法且无 max 钳零',
    'max(0.0, _eff_pot - RIICHI_EARLY_POT_RELIEF)' in src[i_rel:i_rais]
    and '_eff_pot + RIICHI_EARLY_POT_RAISE' in src[i_rais:i_rais + 200])

mod.RIICHI_EARLY_POT_RELIEF = 0.0
mod.RIICHI_EARLY_POT_RAISE = 3.5
pot = float(mod.CompleteMahjongRecordEnhancedGUI.RIICHI_BIG_HAND_POT)
tl = 51
gate = pot
if mod.RIICHI_EARLY_POT_RELIEF > 0 and tl >= mod.RIICHI_EARLY_WALL_MIN:
    gate = max(0.0, gate - mod.RIICHI_EARLY_POT_RELIEF)
if mod.RIICHI_EARLY_POT_RAISE > 0 and tl >= mod.RIICHI_EARLY_WALL_MIN:
    gate = gate + mod.RIICHI_EARLY_POT_RAISE
chk('A1 [1] 组合（减免0+抬高3.5）早巡门槛 = 10.0', abs(gate - 10.0) < 1e-9, gate)
chk('A2 9.55 潜力的平和当牌不再被拦', 9.55 < gate)
tl = 30
gate2 = pot
if mod.RIICHI_EARLY_POT_RELIEF > 0 and tl >= mod.RIICHI_EARLY_WALL_MIN:
    gate2 = max(0.0, gate2 - mod.RIICHI_EARLY_POT_RELIEF)
if mod.RIICHI_EARLY_POT_RAISE > 0 and tl >= mod.RIICHI_EARLY_WALL_MIN:
    gate2 = gate2 + mod.RIICHI_EARLY_POT_RAISE
chk('A3 中晚巡（牌山30 < 40）门槛仍 6.5', abs(gate2 - 6.5) < 1e-9, gate2)
mod.RIICHI_EARLY_POT_RELIEF = 1.5
mod.RIICHI_EARLY_POT_RAISE = 0.0
pot2 = 6.5
tl = 51
gate3 = pot2
if mod.RIICHI_EARLY_POT_RELIEF > 0 and tl >= mod.RIICHI_EARLY_WALL_MIN:
    gate3 = max(0.0, gate3 - mod.RIICHI_EARLY_POT_RELIEF)
if mod.RIICHI_EARLY_POT_RAISE > 0 and tl >= mod.RIICHI_EARLY_WALL_MIN:
    gate3 = gate3 + mod.RIICHI_EARLY_POT_RAISE
chk('A4 默认值组合门槛 = 5.0（基线不变）', abs(gate3 - 5.0) < 1e-9, gate3)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
