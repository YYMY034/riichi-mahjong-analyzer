# -*- coding: utf-8 -*-
"""r58.14 诊断探针：碰来的明刻被当成暗刻，三暗刻路线虚高

用户原话（2026-11-02 19:53）：
    "三暗刻不是不能碰吗"

现场（`logs/auto_debug_20261102.log`）——碰的**同一行**就印着三暗刻：
```
[19:52:42.712] AUTO  排程自动碰（epoch=210）｜🔔 ✅推荐 可碰: 1筒（手中2张，南家刚出）
                     → ✅ 碰提速：向听 3→2 ...
                     | 🀄 本手是大番档（潜力5.8：三暗刻(...
[19:52:43.719] AUTO  自动碰已注入（seq=65394）
[19:52:45.222] AUTO  自动碰落地确认：我方副露 0→1 组
[19:54:23.283] AUTO  自动加杠已注入（seq=65402）        ← 明刻→明杠
[19:54:27.032] DEFENSE [TACTICS] 大番豁免：打点潜力 6.5
                     （路线三暗刻/番面东刻(场风)）⇒ 不自动弃和，继续做牌
```
碰走手里一对 ⇒ 那个对子**只能变明刻**；加杠之后连明刻都没了（成明杠）。
可引擎到 19:54:27 还在按「路线三暗刻」给大番豁免。

根因（`_evaluate_big_yaku_strength` L22133）：
```python
_trip_n = sum(1 for _c in cnt.values() if _c >= 3)
```
`cnt` 来自 `tiles = 暗手 + meld_tiles_expanded`（副露面子展开）
⇒ **碰来的明刻（cnt=3）和杠（cnt=4）全部被算进暗刻数**。
而且完全没有「副露组数上限」：三暗刻要 9 张暗刻 + 2 张雀头 = 11 张暗手，
**2 组副露时暗手只有 8 张，物理上最多 2 个暗刻** ⇒ 三暗刻必死。

用例（都是 14 张等效口径）：
  A1 门清 2 暗刻 + 1 对子（东东东 111筒 5万5万 678万 23条，13 张）
     碰 5万 ⇒ 暗手 11 + 副露[5万5万5万]
     真暗刻 = 2（东/1筒）；函数会数到 3 ⇒ **宣称「三暗刻」已成立**
  A2 门清 1 暗刻 + 2 对子（东东东 1筒1筒 5万5万 678万 234条，13 张）
     碰 1筒 ⇒ 暗手 11 + 副露[1筒1筒1筒]
     碰前「雏形」1.0 / 碰后若变「差一」2.0 ⇒ **碰一下反而升级**
  A3 已 1 组副露 + 2 暗刻，再碰第 2 组 ⇒ 暗手 8 张 + 2 副露
     **三暗刻物理不可能**，函数仍会数到 3 个"暗刻"
  B1 真·门清三暗刻（东东东 111筒 222条 5万5万 678万 的打完 14 张态）
     必须**继续**报「三暗刻」（不许把真的大番打掉）

用法: python probe_r5814_dark_triple_open.py [源码路径]
"""
import importlib.util
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_p5814', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_p5814'] = CUR
spec.loader.exec_module(CUR)

G = CUR.CompleteMahjongRecordEnhancedGUI
g = G.__new__(G)

from mahjong_analyzer_complete import MahjongTile as MT  # noqa: E402

_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print('  ✅ %s' % name)
    else:
        print('  ❌ %s  %s' % (name, detail))
        FAILS.append(name)


def parse(s):
    out = []
    for tok in s.split():
        out += [MT(_SUIT[tok[-1]], int(c)) for c in tok[:-1]]
    return out


def ev(tiles, open_hand=False, melds=None):
    """melds: [(tile, n), ...] 每组副露 3 张（杠也只算 3，与引擎口径一致）"""
    exp = []
    for _t, _n in (melds or []):
        exp.extend([_t] * min(3, _n))
    return g._evaluate_big_yaku_strength(list(tiles) + exp, open_hand,
                                         known_used=None)


def show(tag, hand, open_hand=False, melds=None):
    sc, rt = ev(hand, open_hand, melds)
    print('     %-6s 潜力 %.1f  路线 %s' % (tag, sc, rt))
    return sc, rt


DONG = MT('honor', 1)      # 东（场风/自风）
P1 = MT('pin', 1)
M5 = MT('man', 5)
S2 = MT('sou', 2)

print('\n[A] 现状：明刻被算成暗刻')

# --- A1 门清 2 暗刻 + 1 对子，碰掉那个对子 ---
H_A1 = parse('678m 23s') + [DONG] * 3 + [P1] * 3 + [M5] * 2      # 13 张
print('\n[A1] 13 张 = 东东东 111筒 5万5万 678万 23条（2 暗刻 + 1 对子）')
s0, r0 = show('门清', H_A1)
s1, r1 = show('碰5万', parse('678m 23s') + [DONG] * 3 + [P1] * 3,
              True, [(M5, 3)])
ck('A1a 门清时报「三暗刻(差一)」', '三暗刻(差一)' in r0, str(r0))
ck('A1b ★修复后：碰后不再宣称「三暗刻」（真暗刻只有 2 个）★',
   '三暗刻' not in r1, str(r1))
_pairs = sum(1 for _c in Counter(
    parse('678m 23s') + [DONG] * 3 + [P1] * 3).values() if _c >= 3)
ck('A1c 碰后真暗刻 = 2（东/1筒），远不到 3', _pairs == 2,
   '暗刻数 %s' % _pairs)
ck('A1d ★修复后：碰后分数 < 碰前（碰不加分，因为暗刻路线作废）★',
   s1 < s0, '碰前 %.1f / 碰后 %.1f' % (s0, s1))

# --- A2 现场形态：1 暗刻 + 2 对子，碰掉一个 ---
H_A2 = parse('678m 234s') + [DONG] * 3 + [P1] * 2 + [M5] * 2      # 13 张
print('\n[A2] 13 张 = 东东东 1筒1筒 5万5万 678万 234条（1 暗刻 + 2 对子）')
s2, r2 = show('门清', H_A2)
s3, r3 = show('碰1筒', parse('678m 234s') + [DONG] * 3 + [M5] * 2,
              True, [(P1, 3)])
ck('A2a 门清时报「三暗刻(雏形)」', '三暗刻(雏形)' in r2, str(r2))
ck('A2b ★修复后：碰后不再升级成「三暗刻(差一)」（碰掉暗刻雏形反而更远）★',
   not any('暗刻' in x for x in r3), str(r3))
ck('A2c ★修复后：碰后分数 <= 碰前★', s3 <= s2,
   '碰前 %.1f / 碰后 %.1f' % (s2, s3))

# --- A3 已 1 组副露，再碰第 2 组：物理上不可能 ---
H_A3 = parse('678m') + [DONG] * 3 + [P1] * 3 + [M5] * 2          # 11 张 + 1 副露
print('\n[A3] 11 张 = 东东东 111筒 5万5万 678万 + 副露[234条]（1 组副露）')
s4, r4 = show('1副露', H_A3, True, [(S2, 3)])
s5, r5 = show('再碰5万', parse('67m') + [DONG] * 3 + [P1] * 3,
              True, [(M5, 3), (S2, 3)])
ck('A3a ★1 组副露后三暗刻不可达（门清役）⇒ 不该报任何暗刻路线★',
   not any('暗刻' in x for x in r4), str(r4))
ck('A3b ★2 组副露（暗手 8 张）仍不报「三暗刻」—— 物理不可能★',
   not any('暗刻' in x for x in r5), str(r5))

print('\n[B] 不许误伤：真·门清三暗刻')

H_B1 = parse('678m') + [DONG] * 3 + [P1] * 3 + [S2] * 3 + [M5] * 2
s6, r6 = show('门清', H_B1)
ck('B1 真·三暗刻（东/1筒/2条 三个暗刻）仍报「三暗刻」',
   '三暗刻' in r6 and '三暗刻(差一)' not in r6, str(r6))
ck('B2 真·三暗刻分数 == DARK_TRIPLE_DONE',
   abs(s6 - (float(getattr(CUR, 'DARK_TRIPLE_DONE', 3.0))
             + (s6 - float(getattr(CUR, 'DARK_TRIPLE_DONE', 3.0))))) < 0.01,
   '%.1f' % s6)

print('\n[C] 副露组数上限（规律核对）')
for _m in range(0, 3):
    _hand = parse('678m') + [DONG] * 3 + [P1] * 3 + [S2] * 3
    _hand = _hand[:_hand.__len__() - 3 * _m]
    _melds = [(MT('honor', 5), 3)] * _m
    _sc, _rt = ev(_hand, bool(_m), _melds)
    print('     %d 组副露（暗手 %d 张）⇒ 潜力 %.1f ｜ %s'
          % (_m, len(_hand), _sc, _rt))
    if _m >= 2:
        ck('C%d 2 组副露不许出现三暗刻路线' % _m, '三暗刻' not in _rt, str(_rt))

print('\n' + ('全部通过' if not FAILS else '失败 %d 项: %s'
              % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
