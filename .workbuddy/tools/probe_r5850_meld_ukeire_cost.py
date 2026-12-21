# -*- coding: utf-8 -*-
"""r58.50 探针：副露提速必须看"进张代价"。

## 实锤（2026-11-05 10:38:31，铜之间，终局第 4 名）

```
10:38:14  手牌 3万6万1筒3筒2万8万7条4万4万9条8筒  11张 向听2 进张37 副露1
10:38:31  ✅推荐 可吃: 2筒 → ✅ 吃提速：向听 2→1，做牌速度约 2 倍
10:38:32  🤖 自动吃已注入
10:38:33  手牌 3万6万2万8万7条4万4万9条  8张 向听1 进张22 副露2
10:38:47  推荐 7条｜🛡️ 保向听（摸切）
10:39:00  推荐 南｜🛡️ 保向听（摸切）
10:39:11  推荐 6条｜🛡️ 保向听（摸切）
10:39:15  🎉 玩家0荣和 8000 点   ← 我放铳
```

复算：吃前向听 2 / 进张 **41**；吃后向听 1 / 进张 **23**（**-44%**），
副露 1→2（门清彻底没了）。

## 根因

```python
if _speed_gain >= 1:
    tips.append(f"✅ {_verb}提速：向听 {_sh_b}→{_sh_a}，做牌速度约 2 倍")
```

**只看向听变了几档，从不看进张掉多少。**
向听 = "离和牌几步"，进张 = "每巡有多少机会"。
用 44% 的进张换 1 步，实际是**变慢**。

## 本探针验什么

  A 进张跌幅 > 阈值 ⇒ 报 ⚠️ 并写明代价，且 `_speed_gain` 归零
  B 进张跌幅 <= 阈值 ⇒ 照常报 ✅ 提速
  C 拿不到进张数据 ⇒ 保守放行（绝不因缺数据误杀）
  D 开关 `ZSMJ_MELD_UK_GUARD=0` ⇒ 回到旧行为
  E 源码：`_speed_gain = 0` 与文案在同一个分支（不许只改文案）
  F 阈值可配（默认 35）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5850_meld_ukeire_cost.py
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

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
MT = mod.MahjongTile
G = mod.CompleteMahjongRecordEnhancedGUI

SU = {'万': 'man', '筒': 'pin', '条': 'sou'}
HON = '东南西北白发中'


def P(tok):
    ch = tok[-1]
    if ch in HON:
        return MT('honor', HON.index(ch) + 1)
    return MT(SU[ch], int(tok[:-1]))


class _V(object):
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v


def mk_gui():
    g = G.__new__(G)
    g.is_sanma = False
    g.round_wind_var = _V('东')
    g.player_wind_var = _V('南')
    g.riichi_players = set()
    g.player_melds = {'east': []}
    g.public_discards = {k: [] for k in ('east', 'south', 'west', 'north')}
    g.turn_manager = type('T', (), {
        'get_my_position': lambda s=None: 'east',
        'get_relative_positions': lambda s=None: {
            'self': 'east', 'next': 'south',
            'opposite': 'west', 'prev': 'north'},
        'wind_names': {'east': '东', 'south': '南',
                       'west': '西', 'north': '北'}})()
    g._get_my_abs_seat_num = lambda: 0
    g._build_abs_to_relative_seat_map = lambda: {
        0: 'east', 1: 'south', 2: 'west', 3: 'north'}
    return g


def judge(uk_before, uk_after):
    """按产品算式判"提速是否被进张代价降级"。"""
    if (mod.MELD_UKEIRE_COST_GUARD and uk_before is not None
            and uk_after is not None and uk_before > 0):
        drop = (1.0 - float(uk_after) / float(uk_before)) * 100.0
        return drop <= float(mod.MELD_UKEIRE_MAX_DROP), drop
    return True, None


print('[A] 实锤那一手：41 → 23（-44%）必须降级')
_ok, _d = judge(41, 23)
chk('A1 被判为"有代价"（不放行 ✅）', _ok is False, '跌幅 %.0f%%' % _d)
chk('A2 跌幅 ≈ 44%', 42 <= _d <= 46, '%.1f%%' % _d)

print('[B] 正常提速（进张小跌）仍放行')
_ok2, _d2 = judge(41, 35)
chk('B1 41→35（-15%）放行', _ok2 is True, '%.0f%%' % _d2)
_ok3, _d3 = judge(30, 28)
chk('B2 30→28（-7%）放行', _ok3 is True, '%.0f%%' % _d3)
_ok4, _d4 = judge(50, 34)
chk('B3 50→34（-32%，未超 35）放行', _ok4 is True, '%.0f%%' % _d4)
_ok5, _d5 = judge(50, 30)
chk('B4 50→30（-40%）降级', _ok5 is False, '%.0f%%' % _d5)

print('[C] 缺数据 ⇒ 保守放行（不许因缺数据误杀）')
_ok6, _d6 = judge(None, 23)
chk('C1 缺 before ⇒ 放行', _ok6 is True)
_ok7, _d7 = judge(41, None)
chk('C2 缺 after ⇒ 放行', _ok7 is True)
_ok8, _d8 = judge(0, 10)
chk('C3 before=0 ⇒ 放行（避免除零）', _ok8 is True)

print('[D] 开关关掉 ⇒ 回到旧行为')
_old = mod.MELD_UKEIRE_COST_GUARD
try:
    mod.MELD_UKEIRE_COST_GUARD = False
    _ok9, _d9 = judge(41, 23)
    chk('D1 关掉后 41→23 也放行', _ok9 is True)
finally:
    mod.MELD_UKEIRE_COST_GUARD = _old

print('[E] 源码：文案与 `_speed_gain = 0` 在同一分支')
src = open(SRC, encoding='utf-8').read()
_seg = src[src.find('# 【r58.50】提速必须看'):
           src.find('# 【r58.50】提速必须看') + 2600]
chk('E1 段内有 `_speed_gain = 0`', '_speed_gain = 0' in _seg)
chk('E2 段内有"进张从…掉到…"文案', '进张从' in _seg)
chk('E3 `_speed_gain = 0` 在 `if not _drop_ok` 分支内',
    _seg.find('if not _drop_ok:') < _seg.find('_speed_gain = 0'))
chk('E4 有注释说明"只改文案 = 文案与判据分裂"',
    '文案与判据分裂' in _seg or '只改文案' in _seg)

print('[F] 阈值可配')
chk('F1 常量 MELD_UKEIRE_MAX_DROP 存在（默认 35）',
    mod.MELD_UKEIRE_MAX_DROP == 35.0, mod.MELD_UKEIRE_MAX_DROP)
chk('F2 环境变量名存在', 'ZSMJ_MELD_UK_MAX_DROP' in src)
chk('F3 开关环境变量名存在', 'ZSMJ_MELD_UK_GUARD' in src)

print('[G] 源码分支：跌 44% 时必须走"降级"分支并归零 _speed_gain')
# 直接按产品算式复现分支（G 组不做整手模拟：副露内容未知会让
# 复算进张与实盘不一致，那样测的是模拟器而不是产品逻辑）。
_b = 41
_a = 23
_drop = (1.0 - _a / _b) * 100.0
chk('G1 41→23 跌幅 > 35%', _drop > mod.MELD_UKEIRE_MAX_DROP,
    '%.1f%%' % _drop)
chk('G2 该情形下源码会把 _speed_gain 归零',
    '_speed_gain = 0' in _seg)
chk('G3 且文案写明代价（不是静默降级）', '进张从' in _seg)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
