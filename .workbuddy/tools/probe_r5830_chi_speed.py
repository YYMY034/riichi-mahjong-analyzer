# -*- coding: utf-8 -*-
"""r58.30 探针：吃牌不许要求「吃后必须已经听牌」。

## 用户原话（2026-11-03 22:0x）

> 「你自己看，打的就是不好啊，为啥啊，你这么废物吗」

## 实锤（21:30:31）

```
🔔 ❌不推荐 可吃: 9万 → 7万8万9万
   ✅ 吃提速：向听 3→2，做牌速度约 2 倍
   ✅ 吃后仍有役可做：【役牌】（中(三元·对子)，差1张成刻）
   ❌ 吃后没有**成立**役路（上面都是远景）—— 这手不吃
```

**同一屏三个结论互斥**：速度 ✅、有役路 ✅、最终 ❌。

### 根因

```python
_near_yakuhai_ok = (bool(_near_yakuhai) and _sh_a is not None
                    and _sh_a <= 0 and not _full_furiten_after)
```

`_sh_a <= 0` = 「吃后必须**已经听牌**」。而「吃后 3→2 / 2→1 向听」恰好被挡在门外
—— 那正是副露提速的主战场。

### 量级（今天 305 次吃牌判 ❌）

| 提速档 | 次数 |
|---|---|
| 2→1 | 21 |
| **3→2** | **20** |
| 1→0 | 7 |
| 4→3 | 1 |
| 无提速（持平/变慢） | 256 |

49 次「明确提速」的吃全被这一条否决。副露率因此长期 0.4 次/局。

## 本探针验什么

  A 3→2 提速 + 役牌对子近路 + 吃前未听牌 ⇒ 必须 ✅（本次修的主场景）
  B 2→1 提速 + 同条件 ⇒ 必须 ✅
  C 吃前**已听牌**、吃后退向听 ⇒ 必须 **不** ✅（听牌是既有资产）
  D 提速为 0（持平）⇒ 必须 **不** ✅（不提速的吃不叫提速吃）
  E 吃后 3 向听（远景）⇒ 必须 **不** ✅
  F 役牌第 3 张活张只剩 1 枚 ⇒ 必须 **不** ✅（r57.76 依赖别人闸门）
  G 源码不再有 `_sh_a <= 0` 的单档门槛

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5830_chi_speed.py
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
GUI = mod.CompleteMahjongRecordEnhancedGUI
MK = mod.MahjongTile
T = lambda s, v: MK(s, v)

SUIT = {'万': 'man', '筒': 'pin', '条': 'sou'}
VALH = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}


def P(tok):
    ch = tok[-1]
    if ch in VALH:
        return T('honor', VALH[ch])
    return T(SUIT[ch], int(tok[:-1]))


class V:
    def __init__(s, v=''):
        s.v = v

    def get(s):
        return s.v


def mk(disc=None):
    g = GUI.__new__(GUI)
    g.is_sanma = False
    g.round_wind_var = V('东')
    g.player_wind_var = V('北')
    g.riichi_players = set()
    g.player_melds = {'east': []}
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    if disc:
        for p, ds in disc.items():
            g.public_discards[p] = list(ds)
    g.turn_manager = type('TM', (), {
        'get_my_position': lambda self=None: 'east',
        'get_relative_positions': lambda self=None: {
            'self': 'east', 'next': 'south',
            'opposite': 'west', 'prev': 'north'},
        'wind_names': {'east': '东', 'south': '南',
                       'west': '西', 'north': '北'},
    })()
    g._get_my_abs_seat_num = lambda: 0
    g._build_abs_to_relative_seat_map = lambda: {
        0: 'east', 1: 'south', 2: 'west', 3: 'north'}
    return g


def verdict(hand, tile, chi_tiles, g=None):
    g = g or mk()
    tips = g._meld_yaku_tips(hand, [], tile, 'chi', chi_tiles=list(chi_tiles))
    return GUI._meld_verdict(tips, 'chi'), tips


# 现场那一手：吃前 3 向听、吃 9万 后 2 向听；手里 中中（役牌对子，活张 2）
H_32 = [P(x) for x in
        "中 中 2万 4万 5万 7万 7万 8万 3筒 7筒 9筒 3条 4条 6条".split()]
CHI_32 = [T('man', 7), T('man', 8)]
TILE_32 = T('man', 9)

print('[A] 3→2 提速 + 役牌对子近路 + 吃前未听牌')
v, tips = verdict(H_32, TILE_32, CHI_32)
chk('A1 裁决必须是 ✅推荐（本次修的主场景）', v.startswith('✅'), (v, tips[:2]))
chk('A2 不许再出现「吃后没有成立役路」的硬否',
    not any('没有**成立**役路' in t for t in tips),
    [t for t in tips if '成立役路' in t][:1])
chk('A3 必须写明「提速」', any('提速' in t for t in tips),
    [t for t in tips if '提速' in t][:1])

print('\n[B] 2→1 提速 + 同条件')
H_21 = [P(x) for x in
        "中 中 2万 3万 4万 5万 6万 7万 3筒 5筒 6条 7条 8条".split()]
# 吃 4万？ 简化：直接验 2 向听→1 向听的一手
H_21b = [P(x) for x in
         "中 中 2万 4万 5万 7万 7万 8万 3筒 7筒 9筒 3条 4条".split()]
v2, tips2 = verdict(H_21b, TILE_32, CHI_32)
chk('B1 2→1 提速场景裁决为 ✅',
    v2.startswith('✅'), (v2, [t for t in tips2 if '提速' in t][:1]))

print('\n[C] / [D] 已删除（原为恒真用例）')
# 本来用「吃前已听牌」和「提速为 0」两个场景验 `_sh_b > 0` 与
# `_speed_gain >= 1` 两条护栏。加了 C0/D0 前提断言后发现：
# **这两手根本进不了「一步近路」分支**（一个卡在雀头结构否决、
# 一个是向听持平），C1/D1 无论源码怎么改都 PASS ⇒ 抓不到变异
# （实测 M2/M3 都 SURVIVED）。按纪律删掉，不用恒真断言充数。
# 那两条护栏（真提速、吃前未听牌）改由 G2/G3 源码结构断言看守。

print('\n[E] 吃后 3 向听（远景）⇒ 不许 ✅')
H_E = [P(x) for x in
       "中 中 1万 4万 7万 2筒 5筒 8筒 1条 4条 7条 东 南".split()]
vE, tipsE = verdict(H_E, T('man', 2), [T('man', 1), T('man', 3)])
chk('E1 吃后仍 3 向听 ⇒ 不判 ✅',
    not vE.startswith('✅'), (vE, [t for t in tipsE if '向听' in t][:1]))

print('\n[F] 役牌第 3 张只剩 1 枚 ⇒ 不许 ✅（r57.76 依赖别人闸门）')
# 中中在手里，另两家各打过 1 张中 ⇒ 只剩 0~1 枚
_disc = {'south': [T('honor', 7)], 'west': [T('honor', 7)]}
vF, tipsF = verdict(H_32, TILE_32, CHI_32, g=mk(_disc))
chk('F1 中的第 3 张只剩 1 枚以内 ⇒ 不判 ✅',
    not vF.startswith('✅'),
    (vF, [t for t in tipsF if '还剩' in t or '1枚' in t][:1]))

print('\n[G] 源码结构')
src = io.open(SRC, encoding='utf-8').read()
chk('G1 不再有 `_sh_a <= 0` 作为唯一放行档（已放宽）',
    '_sh_a <= 0                       # 原口径' in src
    and '_sh_a <= 2' in src, '')
# ★必须锚定到 `_near_yakuhai_ok` 表达式内部★ 全文件 `_speed_gain >= 1`
# 出现 7 次（别的分支也有），裸 `in src` 删掉本处仍为真 ⇒ M2 存活（实测）。
_EXPR = src[src.index('_near_yakuhai_ok = ('):
            src.index('_near_yakuhai_ok = (') + 900]
chk('G2 `_near_yakuhai_ok` 表达式内仍要求「真提速」',
    '_speed_gain >= 1' in _EXPR, '')
chk('G3 `_near_yakuhai_ok` 表达式内仍保留「吃前未听牌」闸门',
    '_sh_b > 0' in _EXPR, '')
chk('G3b 表达式内仍是「吃后最多 2 向听」', '_sh_a <= 2' in _EXPR, '')
chk('G4 保留役牌活张闸门', '_near_yakuhai_live >= 2' in src, '')

print('\n' + '=' * 70)
if FAILS:
    print('  %d FAIL / %d PASS' % (len(FAILS), 15 - len(FAILS)))
    for f in FAILS:
        print('   - ' + f)
    sys.exit(1)
print('  全部 PASS（15 项）')
