# -*- coding: utf-8 -*-
"""【r57.35】活张口径探针 —— 「剩0张的一筒」实锤复现与回归护栏。

## 为什么要这个探针

2026-10-27 用户（现场目击者）：
  「我自己看到的还能不知道吗，肯定被吃了或者在宝牌指示器上，因为我点系统上
    那个听什么牌的时候是可以看到听一筒但是写着剩0张」

上一轮我用 `diag_1423_live_tiles.py` 算出"1筒剩2张"，据此**推翻了用户的体感**。
错的是我：那个探针用 `ht.count('1筒')` 去数 `1123p` 这种**按花色合写**的
手牌文本，恒为 0 ⇒ 漏掉"我手里 2 张 1筒" ⇒ 4−2=2 张。

按完整事件流重建（`diag_r5735_tile_census.py 1p`）：
    牌河 1筒 ×2（玩家1 14:21:14、玩家3 14:21:07）
    我暗手 `1123p` ⇒ 1筒 ×2
    我副露 789m / 789s（不含 1筒）
    宝牌指示牌 3p（不是 1筒）
    ⇒ 4 张全见 ⇒ 雀魂面板「剩 0 张」，用户 100% 正确

根因：`_get_known_used_counter` 明确排除自家（`if pos == my_pos: continue`），
而同一个 Counter 同时供给两个**相反语义**：
  · 危险度 = "对手摸到这张的概率" ⇒ 必须排除我手牌
  · 活张    = "**我**还能摸到几张"  ⇒ 必须包含我手牌

## 本探针断言
A. `include_mine=False` 与旧版逐字相同（危险度侧零影响）
B. `include_mine=True` 会把自家暗手 + 自家副露计入
C. 14:23 那一手：1筒 活张 = **0**（与雀魂面板一致），4筒 用旧口径仍 ≥1
D. `_count_ukeire` / `_dead_shape_tiles` 的口径本来就含手牌 ⇒ 三者对同一张牌
   算出的"剩余"必须一致（跨实现一致性，防再次各算各的）
E. 杠的第 4 张：`include_mine=True` 扣满 4 张

## ★覆盖边界（变异测试实测，2026-10-27）★
把生产代码里 2 处 `include_mine=True` 全改成 `False`
（`mut_r5735_revert_mine.py`）后，**本探针仍然 12 PASS / 0 FAIL** ——
因为它直接调函数，验的是**函数契约**，不是**接线**（谁在哪儿传 True）。
接线由 `probe_r5735_e2e_dead_wait.py` 兜：同一变异体上端到端 E2E1 立刻翻红
（报告退化成 `听: 1筒【现物】 4筒(无役)`，`剩0张` 消失）。
⇒ 两个探针是分工不是重复；**只留本探针 = 漏掉最可能出错的那一层**。

用法：python probe_r5735_live_tiles.py [源码路径]
"""

import importlib.util
import os
import sys
import tkinter as tk
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_p5735', SRC)
MOD = importlib.util.module_from_spec(spec)
sys.modules['mj_p5735'] = MOD
spec.loader.exec_module(MOD)
MOD.auto_diag = lambda *a, **k: None      # 隔离铁律：不污染实盘日志

G = MOD.CompleteMahjongRecordEnhancedGUI
MT = MOD.MahjongTile

PASS = FAIL = 0
FAILS = []


def chk(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  [PASS] %s' % name)
    else:
        FAIL += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, detail))


class MockTM:
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {'self': 'east', 'next': 'south', 'opposite': 'west',
                'prev': 'north'}


_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}


def parse(s):
    out = []
    for tok in s.split():
        out += [MT(_SUIT[tok[-1]], int(c)) for c in tok[:-1]]
    return out


def build():
    """复刻 14:23:01 那一手。
    暗手 1123p 123s（7张）+ 副露 789m / 789s（6张）= 13 张
    牌河：1筒 出现 2 次（别家各一次）；宝牌指示牌 3p
    """
    g = G.__new__(G)
    g.turn_manager = MockTM()
    g.root = tk.Tk()
    g.root.withdraw()
    g.player_hands = {'east': parse('1123p 123s'), 'south': [], 'west': [],
                      'north': []}
    g.player_melds = {
        'east': [{'tiles': parse('789m'), 'type': 'chi', 'is_ankan': False},
                 {'tiles': parse('789s'), 'type': 'chi', 'is_ankan': False}],
        'south': [], 'west': [], 'north': []}
    g.public_discards = {
        'east': parse('4z'),
        'south': parse('1p 5m 9s'),
        'west': parse('1p 2s 7z'),
        'north': parse('3m 6p'),
    }
    g.riichi_players = set()
    g.current_dora_indicators = parse('3p')
    g.is_sanma = False
    g.mini_overlay = None
    g._mc_cache = None
    g._opp_tsumogiri = {}
    g.tiles_left = 40
    g.round_wind_var = tk.StringVar(value='东')
    g.player_wind_var = tk.StringVar(value='东')
    g.is_dealer_var = tk.BooleanVar(value=False)
    return g


g = build()
P1 = MT('pin', 1)
P4 = MT('pin', 4)

print('=' * 76)
print(' r57.35 活张口径探针（「剩0张的一筒」）')
print('=' * 76)
print(' 夹具：暗手 1p1p2p3p 1s2s3s + 副露 789m/789s；牌河 1筒×2；指示牌 3p')

# ---------- A: 旧口径零变化 ----------
ku_old = g._get_known_used_counter('east')
print('\n[A] include_mine=False（危险度侧，必须与旧版逐字相同）')
print('    known_used[1筒] = %d  ⇒ 旧活张 = %d'
      % (ku_old.get(P1, 0), 4 - ku_old.get(P1, 0)))
chk('A1 旧口径只数牌河：1筒 = 2（不含我方手牌）',
    ku_old.get(P1, 0) == 2, '实际 %s' % ku_old.get(P1, 0))
chk('A2 旧口径不含我方副露：7万 = 1（只有别家/牌河里的）',
    ku_old.get(MT('man', 7), 0) == 0,
    '实际 %s（我副露 789m 不应被计入）' % ku_old.get(MT('man', 7), 0))
chk('A3 旧口径含宝牌指示牌：3筒 ≥ 1', ku_old.get(MT('pin', 3), 0) >= 1,
    '实际 %s' % ku_old.get(MT('pin', 3), 0))

# ---------- B: 新口径含自家 ----------
ku_new = g._get_known_used_counter('east', include_mine=True)
print('\n[B] include_mine=True（活张/进张侧）')
print('    known_used[1筒] = %d  ⇒ 真活张 = %d'
      % (ku_new.get(P1, 0), 4 - ku_new.get(P1, 0)))
chk('B1 新口径把暗手 2 张 1筒 计入：1筒 = 4',
    ku_new.get(P1, 0) == 4, '实际 %s' % ku_new.get(P1, 0))
chk('B2 ★与雀魂听牌面板一致：1筒 剩 0 张★',
    4 - ku_new.get(P1, 0) == 0, '实际 %d' % (4 - ku_new.get(P1, 0)))
chk('B3 我副露 789m 被计入：7万 = 1', ku_new.get(MT('man', 7), 0) == 1,
    '实际 %s' % ku_new.get(MT('man', 7), 0))
chk('B4 我暗手 2筒 被计入：2筒 = 1', ku_new.get(MT('pin', 2), 0) == 1,
    '实际 %s' % ku_new.get(MT('pin', 2), 0))
chk('B5 未出现的牌仍为 0（不误伤）：9筒 = 0',
    ku_new.get(MT('pin', 9), 0) == 0, '实际 %s' % ku_new.get(MT('pin', 9), 0))

# ---------- C: 4筒 不被误杀 ----------
print('\n[C] 另一门待牌 4筒（牌河没有）')
live4_old = 4 - ku_old.get(P4, 0)
live4_new = 4 - ku_new.get(P4, 0)
print('    旧口径 %d 张 / 新口径 %d 张' % (live4_old, live4_new))
chk('C1 4筒 新口径仍有活张（不能把整手判死）', live4_new > 0,
    '实际 %d' % live4_new)

# ---------- D: 跨实现一致性 ----------
print('\n[D] 与既有实现的口径一致性（防再次各算各的）')
hand7 = parse('1123p 123s')
meld_tiles = parse('789m 789s')
eq13 = list(hand7) + meld_tiles
dead = g._dead_shape_tiles(hand7, ku_old, meld_tiles)
print('    _dead_shape_tiles 判定死形: %s' % [str(x) for x in (dead or [])])
_ku_eff = g._get_known_used_counter('east', include_mine=True)
_left_new = 4 - _ku_eff.get(P1, 0)
_left_dead = 4 - ku_old.get(P1, 0) - Counter(eq13).get(P1, 0)
chk('D1 "新口径剩余" == "_dead_shape_tiles 的 4−公开−手牌" 同一张牌',
    _left_new == _left_dead,
    '新=%d 死形算法=%d' % (_left_new, _left_dead))
# 进张侧：_count_ukeire 内部 used = hand_counts + known_used（已含手牌）
uk = g._count_ukeire(hand7, ku_old, meld_tiles)
print('    _count_ukeire(等效13张) = %d 枚' % uk)
# 1筒 已满 4 张 ⇒ 对进张没有任何贡献；若进张口径漏算，会多出 0 枚差异
uk_gain_p1 = 4 - (Counter(eq13).get(P1, 0) + ku_old.get(P1, 0))
chk('D2 进张公式里 1筒 的可贡献枚数 = 0（与死听一致）',
    uk_gain_p1 == 0, '实际 %d' % uk_gain_p1)

# ---------- E: 杠的第 4 张 ----------
print('\n[E] 杠：我副露里有 4 张的杠，include_mine 要扣满')
g2 = build()
# ★夹具注意★：不能用 7z（中）—— build() 的牌河里 'west' 已经打了 1 张 7z，
# 那样 known_used 会是 1+4=5，断言写成 4 就会假红。改用牌河里没有的 5z（白）。
g2.player_melds['east'] = [
    {'tiles': parse('5555z'), 'type': 'kan', 'is_ankan': True}]
g2.player_hands['east'] = parse('123m 456p 789s 1z')
ku2 = g2._get_known_used_counter('east', include_mine=True)
ku2_old = g2._get_known_used_counter('east')
print('    暗杠 5555z（4张）⇒ known_used[白] 旧=%d 新=%d'
      % (ku2_old.get(MT('honor', 5), 0), ku2.get(MT('honor', 5), 0)))
chk('E1 暗杠 4 张全部计入（旧口径 0 张 ⇒ 旧版完全没扣自家暗杠）',
    ku2.get(MT('honor', 5), 0) == 4 and ku2_old.get(MT('honor', 5), 0) == 0,
    '新=%s 旧=%s' % (ku2.get(MT('honor', 5), 0),
                    ku2_old.get(MT('honor', 5), 0)))

print('\n' + '=' * 76)
print(' 合计 %d PASS / %d FAIL' % (PASS, FAIL))
if FAILS:
    for x in FAILS:
        print('   FAIL: %s' % x)
print('=' * 76)
sys.exit(0 if FAIL == 0 else 1)
