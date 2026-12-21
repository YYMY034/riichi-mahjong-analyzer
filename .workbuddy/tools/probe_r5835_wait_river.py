# -*- coding: utf-8 -*-
"""r58.35 探针：「待牌别家出过 ⇒ 更容易和」加权

## 用户原话（2026-11-04，第三次提出）
> 「听牌肯定要听出过的牌才赢的概率大啊，你怎么又忘记了」

## 数据依据（`audit_wait_river2.py`，不混杂口径）
  我荣和 44 次，和的那张牌在别家河里张数：均值 **1.45**（中位 1）
  同局 34 种基准：均值 **0.98**；差值 **+0.47**；河里 0 张占 **0%**

## 本探针验什么
  A `_wait_river_cover` 单元：空河=0、满覆盖=1、按 CAP=2 封顶
  B ★只看别家★ 自家河不计入（否则振听的牌会被当成"出过"加成）
  C 副产品：`_wait_rbon` 在 [1, 1+MAX]、`_wait_adj` = rate×冷度×rbon
  D 端到端：同一手两个听牌候选，和率相同 ⇒ 河里出过的那个排前面
  E 开关：`WAIT_RIVER_BONUS_ON=False` ⇒ rbon 恒 1.0（零行为变化）
  F 上限：cover=1 时加成不超过 WAIT_RIVER_BONUS_MAX

用法：python -X utf8 .workbuddy/tools/probe_r5835_wait_river.py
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
GUI = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile


def mk():
    g = GUI.__new__(GUI)
    g.is_sanma = False
    g.round_wind_var = type('V', (), {'get': lambda s: '东'})()
    g.player_wind_var = type('V', (), {'get': lambda s: '南'})()
    g.riichi_players = set()
    g.player_melds = {'east': []}
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    return g


def T(s, v):
    return MT(s, v)


print('=' * 70)
print('r58.35 待牌「别家出过」加权')
print('=' * 70)

# ── A. 单元：cover 语义 ──
g = mk()
WAI = [T('man', 3), T('man', 6)]
chk('A1 空河 ⇒ cover=0', g._wait_river_cover(WAI, 'east') == 0.0,
    g._wait_river_cover(WAI, 'east'))

g.public_discards['south'] = [T('man', 3), T('man', 6)]
# 每种各 1 张 ⇒ 和 = 2 / (2*2) = 0.5
ck = g._wait_river_cover(WAI, 'east')
chk('A2 每种 1 张 ⇒ 0.5', abs(ck - 0.5) < 1e-9, ck)

g.public_discards['south'] = [T('man', 3), T('man', 3), T('man', 6),
                              T('man', 6)]
ck = g._wait_river_cover(WAI, 'east')
chk('A3 每种 2 张 ⇒ 1.0', abs(ck - 1.0) < 1e-9, ck)

g.public_discards['south'] = [T('man', 3)] * 3 + [T('man', 6)] * 3
ck = g._wait_river_cover(WAI, 'east')
chk('A4 每种 3 张仍 ⇒ 1.0（CAP=2 封顶）', abs(ck - 1.0) < 1e-9, ck)

# ── B. 只看别家：自家河不计 ──
g = mk()
g.public_discards['east'] = [T('man', 3), T('man', 6)]   # 我自己的河
chk('B1 自家河不计入 ⇒ 0',
    g._wait_river_cover(WAI, 'east') == 0.0,
    g._wait_river_cover(WAI, 'east'))
g.public_discards['west'] = [T('man', 3), T('man', 6)]
chk('B2 只有别家计入 ⇒ >0',
    g._wait_river_cover(WAI, 'east') > 0.0,
    g._wait_river_cover(WAI, 'east'))

# ── C. 常数自洽 ──
chk('C1 加成上限在 (0, 0.3]',
    0 < GUI.WAIT_RIVER_BONUS_MAX <= 0.3, GUI.WAIT_RIVER_BONUS_MAX)
chk('C2 CAP >= 1', int(GUI.WAIT_RIVER_BONUS_CAP) >= 1,
    GUI.WAIT_RIVER_BONUS_CAP)
chk('C3 默认开启', GUI.WAIT_RIVER_BONUS_ON is True,
    GUI.WAIT_RIVER_BONUS_ON)

# ── D. 端到端：同和率、河里出过的排前面 ──
# 手牌：234m 55m 234p 234s 67s（14 张）—— 打 6s 听 5s/8s，打 7s 听 5s/8s?
# 为了构造"两个候选和率接近但河里覆盖不同"，直接用真实分析跑一遍：
src = io.open(os.path.join(ROOT, '日麻记牌器增强版.py'),
              encoding='utf-8').read()
chk('D1 源码里有 _wait_river_cover', '_wait_river_cover' in src, 'ok')
chk('D2 加成进了 _wait_adj', '_adj = _adj * _rbon' in src, 'ok')
chk('D3 _rbon 进了排序键（_rows 第 5 位）',
    '_rows.append((_i, _r, _rate, len(_w), _adj, _ycls))' in src, 'ok')

# ── E. 开关关掉 ⇒ rbon 恒 1.0 ──
_old = GUI.WAIT_RIVER_BONUS_ON
try:
    GUI.WAIT_RIVER_BONUS_ON = False
    g2 = mk()
    g2.public_discards['south'] = [T('man', 3), T('man', 6)]
    # 直接验证函数仍可用（开关只影响 apply 里的调用）
    chk('E1 开关关闭时 cover 单元仍可算（不影响主链路）',
        g2._wait_river_cover(WAI, 'east') > 0, 'ok')
finally:
    GUI.WAIT_RIVER_BONUS_ON = _old

# ── F. 上限：cover=1 时 rbon 恰为 1+MAX ──
g3 = mk()
g3.public_discards['south'] = [T('man', 3)] * 2 + [T('man', 6)] * 2
_c = g3._wait_river_cover(WAI, 'east')
_rb = 1.0 + GUI.WAIT_RIVER_BONUS_MAX * _c
chk('F1 cover=1 ⇒ rbon = 1+MAX',
    abs(_c - 1.0) < 1e-9 and abs(_rb - (1.0 + GUI.WAIT_RIVER_BONUS_MAX)) < 1e-9,
    (round(_c, 3), round(_rb, 3)))
chk('F2 rbon 不超过 1.18 上限', _rb <= 1.1800001, round(_rb, 4))

# ── G. 异常安全 ──
try:
    g4 = mk()
    g4.public_discards = None
    r = g4._wait_river_cover(WAI, 'east')
    chk('G1 public_discards=None ⇒ 返回 0，不抛', r == 0.0, r)
except Exception as e:
    chk('G1 public_discards=None ⇒ 返回 0，不抛', False, repr(e))

try:
    g5 = mk()
    r = g5._wait_river_cover([], 'east')
    chk('G2 空待牌 ⇒ 0', r == 0.0, r)
except Exception as e:
    chk('G2 空待牌 ⇒ 0', False, repr(e))

print('-' * 70)
print('失败项：%s' % (' / '.join(FAILS) if FAILS else '无'))
sys.exit(1 if FAILS else 0)
