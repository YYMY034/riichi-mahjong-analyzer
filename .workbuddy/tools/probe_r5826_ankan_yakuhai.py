# -*- coding: utf-8 -*-
"""r58.26 探针：暗杠字牌必须区分「役牌 / 客风」。

## 用户原话（2026-11-03 20:xx）

> 「我这自风北暗杠南没事吗」

## 规则（wikipedia 日麻 / 本项目实测确认）

暗杠那 1 番叫「**暗杠**」，但**字牌刻子本身能不能算役**要看你杠的是哪张：

| 杠的牌 | 前缀 | 有没有役 |
|---|---|---|
| 场风（东场杠东） | ✅ | 有，役牌·场风 |
| 自风（自风北杠北） | ✅ | 有，役牌·自风 |
| 三元（中发白） | ✅ | 有，役牌·三元 |
| **客风（自风北杠南）** | **📌** | **没有**，杠了番数不涨 |

实测（`YakuAnalyzer`，同一牌形只换自风）：

    234m 567m 234p 南南南(杠) 88s
      自风=北 ⇒ []                ← 客风南刻，零役
      自风=南 ⇒ ['役牌·自风']     ← 差一整番

## 旧代码的缺陷

`_kan_self_yaku_tips` 对所有暗杠都写：

    ✅ 推荐暗杠：白拿 1 番宝牌 + 岭上摸牌机会

对客风（自风北杠南）这句话是**错的** —— 玩家会以为赚了 1 番，实际一张番都没多。
而且 `✅` 前缀会进 `_meld_verdict`，等于在鼓励这个不加番的动作。

## 本探针验什么

  A 客风（自风北杠南）  ⇒ 📌 且明确写「不加番」/「客风」
  B 自风（自风南杠南）  ⇒ ✅ 且写「役牌刻」
  C 场风（东场杠东）    ⇒ ✅ 且写「役牌刻」
  D 三元（杠中）        ⇒ ✅ 且写「役牌刻」
  E 数牌（杠 5万）      ⇒ 不出现"客风/役牌刻"字样（无役牌概念）
  F 反向：把自风改回北，A↔B 必须翻转（证明判据真的读场风/自风）
  G 源码里不许再出现"所有暗杠都白拿 1 番"的旧文案

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5826_ankan_yakuhai.py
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


class V:
    def __init__(s, v=''):
        s.v = v

    def get(s):
        return s.v


def mk(roundw, seatw):
    g = GUI.__new__(GUI)
    g.is_sanma = False
    g.round_wind_var = V(roundw)
    g.player_wind_var = V(seatw)
    g.riichi_players = set()
    g.player_melds = {}
    g.public_discards = {}
    g._get_my_abs_seat_num = lambda: 0
    g._is_my_seat_confirmed = lambda: True
    return g


# 3 向听左右 + 某一门牌 4 张（保证"向听不退"⇒ 走 ✅/📌 分支而不是 ⚠️拆形）
def hand_with(tile):
    base = [T('man', 1), T('man', 4), T('man', 7),
            T('pin', 1), T('pin', 4), T('pin', 7),
            T('sou', 1), T('sou', 4), T('sou', 7)]
    return base + [tile] * 4


def tips_of(roundw, seatw, tile):
    g = mk(roundw, seatw)
    return ' | '.join(g._kan_self_yaku_tips(hand_with(tile), [], tile, 'ankan'))


print('[A] 客风（自风=北、场风=东，杠南）')
tA = tips_of('东', '北', T('honor', 2))
chk('A1 前缀是 📌（不是 ✅）', tA.startswith('📌'), tA[:40])
chk('A2 明确写出「不加番」', '不加番' in tA, '')
chk('A3 明确写出「客风」', '客风' in tA, '')
chk('A4 不许再出现「白拿 1 番」这种话（会误导）',
    '白拿 1 番' not in tA, tA[:60])

print('\n[B] 自风（自风=南，杠南）')
tB = tips_of('东', '南', T('honor', 2))
chk('B1 前缀是 ✅', tB.startswith('✅'), tB[:40])
chk('B2 写出「役牌刻，本来就有番」', '役牌刻' in tB, '')

print('\n[C] 场风（场风=南、自风=北，杠南）')
tC = tips_of('南', '北', T('honor', 2))
chk('C1 前缀是 ✅（场风也是役牌）', tC.startswith('✅'), tC[:40])
chk('C2 写出「役牌刻」', '役牌刻' in tC, '')

print('\n[D] 三元（杠中）')
tD = tips_of('东', '北', T('honor', 7))
chk('D1 前缀是 ✅（三元是役牌）', tD.startswith('✅'), tD[:40])
chk('D2 写出「役牌刻」', '役牌刻' in tD, '')

print('\n[E] 数牌（杠 5万）—— 无役牌概念，两个标记都不该出现')
tE = tips_of('东', '北', T('man', 5))
chk('E1 不出现「客风」', '客风' not in tE, tE[:50])
chk('E2 不出现「役牌刻」', '役牌刻' not in tE, tE[:50])

print('\n[F] 反向：只改自风，A↔B 必须翻转')
tA2 = tips_of('东', '北', T('honor', 2))
tB2 = tips_of('东', '南', T('honor', 2))
chk('F1 自风=北 ⇒ 📌 / 自风=南 ⇒ ✅（判据真的读场风自风）',
    tA2.startswith('📌') and tB2.startswith('✅'), (tA2[:6], tB2[:6]))
chk('F2 同一张「南」，两种自风下文案必须不同（不是恒真/恒假）',
    tA2 != tB2, '')

print('\n[G] 源码：旧文案已被替换')
src = io.open(SRC, encoding='utf-8').read()
chk('G1 源码里不再有「推荐暗杠：白拿 1 番宝牌」这种无条件文案',
    '✅ 推荐暗杠：白拿 1 番宝牌 + 岭上摸牌机会"\n                            f"（向听不退' not in src
    or '役牌刻' in src, '')
chk('G2 存在客风分支（源码里有「不加番」标记）', '不加番' in src, '')
chk('G3 判据读 round_wind_var 与 player_wind_var',
    "_rw26" in src and "_sw26" in src, '')

# ==============================================================
# H 段：第二条路径（`_analyze_meld_suggestions` 的"手里已 4 张"近似裁决）
# ==============================================================
print('\n[H] 近似裁决路径（手牌里已 4 张）也必须区分客风')


def advice_of(roundw, seatw, hand):
    """真调产品 `_analyze_meld_suggestions`。

    ★注意不是 `_analyze_meld_opportunities`★ —— 暗杠建议在 suggestions 里。
    两个函数名很像，第一版探针挂错了对象，症状是"永远返回空列表"。
    """
    from collections import Counter
    g = mk(roundw, seatw)
    g.turn_manager = type('TM', (), {
        'get_my_position': lambda self=None: 'east',
        'get_relative_positions': lambda self=None: {
            'self': 'east', 'next': 'south',
            'opposite': 'west', 'prev': 'north'},
        'wind_names': {'east': '东', 'south': '南',
                       'west': '西', 'north': '北'},
    })()
    g.player_hands = {'east': list(hand)}
    g.player_melds = {'east': []}
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g._is_my_turn = True
    g._build_abs_to_relative_seat_map = lambda: {
        0: 'east', 1: 'south', 2: 'west', 3: 'north'}
    g._calculate_precise_shanten = lambda hh: 6      # 非听牌 ⇒ 走 ✅ 分支
    try:
        return ' || '.join(
            g._analyze_meld_suggestions(list(hand), Counter(hand), False))
    except Exception as e:
        return 'EXC:%r' % (e,)


def kan_seg(adv):
    for part in adv.split('🔔'):
        if '暗杠' in part:
            return part
    return ''


# ★夹具要保证「南×4」还在★ `hand_with` = 9 张底 + 4 张同牌 = 13 张；
# 直接切 [:12] 会砍掉一张南 ⇒ 只剩 3 张 ⇒ 走不到"已 4 张"分支（假红）。
_h12 = hand_with(T('honor', 2))[:8] + [T('honor', 2)] * 4
_segK = kan_seg(advice_of('东', '北', _h12))     # 客风
_segY = kan_seg(advice_of('东', '南', _h12))     # 自风
chk('H1 客风（自风北杠南）：该条暗杠提示写「不加番」',
    '不加番' in _segK, _segK[:90] or '(空)')
chk('H2 客风那条**不许**写「白拿 1 番」',
    '白拿 1 番' not in _segK, _segK[:90] or '(空)')
chk('H3 自风（自风南杠南）：仍写「白拿 1 番」',
    '白拿 1 番' in _segY, _segY[:90] or '(空)')

print('\n' + '=' * 70)
if FAILS:
    print('  %d FAIL / %d PASS' % (len(FAILS), 20 - len(FAILS)))
    for f in FAILS:
        print('   - ' + f)
    sys.exit(1)
print('  全部 PASS（20 项）')
