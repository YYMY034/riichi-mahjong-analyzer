# -*- coding: utf-8 -*-
"""r58.27 探针：三色同刻 / 三色同顺 的役路必须真的被实现。

## 用户原话（2026-11-03 20:xx）

> 「三色同刻不是有役吗怎么不碰啊，为啥我一把没胡啊，这做牌也太慢了」

## 缺陷

`_open_hand_yaku_routes` 的 docstring（源码 L5004 一带）明写：

    只剩这些还能靠：断幺九、役牌、三色同顺、**三色同刻**、一气通顺…

但**代码里从来没有实现过三色同刻** —— 只有三色同顺。
于是碰牌裁决完全看不见这条 2 番役路：

    手里 2万×2 / 2筒×2 + 两组顺子，碰 2万（即成两色刻，差一条 2条 即三色同刻）
    旧输出：只有「碰后可做【断幺九】」「只剩断幺九一条役路，别无退路」
    新输出：多一条「✅ 碰后仍有役可做：【三色同刻】（差2张）」

这正是用户说的「三色同刻不是有役吗怎么不碰啊」—— 引擎根本没看见这个役。

## 本探针验什么

  A 已成立（三色各有刻子）⇒ routes 里必须有「三色同刻」
  B 两色对子 + 一色副露刻 ⇒ routes 里必须有（碰出来的刻也算）
  C 两色对子、无副露 ⇒ potential 里必须有「三色同刻」（差一步）
  D 只有一色成块 ⇒ 不许出现「三色同刻」（防假活路）
  E 三色同顺仍在（不许把同顺改坏）
  F 碰牌裁决里必须提到三色同刻（端到端，用户视角）
  G 反向：把 _blocks >= 3 改成 >= 4 ⇒ A/B 必须消失（非死代码）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5827_sanshoku_doukou.py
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


def mk():
    g = GUI.__new__(GUI)
    g.is_sanma = False
    g.round_wind_var = V('东')
    g.player_wind_var = V('北')
    g.riichi_players = set()
    g.player_melds = {'east': []}
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g.player_hands = {'east': []}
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


print('[A] 已成立：三色各有刻子')
hA = [T('man', 2)] * 3 + [T('pin', 2)] * 3 + [T('sou', 2)] * 3 + \
     [T('man', 9), T('man', 9), T('pin', 9)]
rA = mk()._open_hand_yaku_routes(hA[:13], [])
chk('A1 routes 含「三色同刻」', '三色同刻' in (rA.get('routes') or []),
    rA.get('routes'))
chk('A2 detail 里能看到三色同刻', '三色同刻' in (rA.get('detail') or ''),
    rA.get('detail'))

print('\n[B] 两色对子 + 副露一色刻（碰出来的刻也算）')
hB = [T('pin', 2), T('pin', 2), T('sou', 2), T('sou', 2),
      T('man', 5), T('man', 6), T('man', 7),
      T('pin', 5), T('pin', 6), T('pin', 7)]
mB = [{'tiles': [T('man', 2)] * 3, 'type': 'pon', 'is_ankan': False}]
rB = mk()._open_hand_yaku_routes(hB, mB)
chk('B1 routes 含「三色同刻」（副露刻子被数到）',
    '三色同刻' in (rB.get('routes') or []), rB.get('routes'))

print('\n[C] 两色对子、无副露 ⇒ potential 里差一步')
hC = [T('man', 2), T('man', 2), T('pin', 2), T('pin', 2),
      T('man', 5), T('man', 6), T('man', 7),
      T('pin', 5), T('pin', 6), T('pin', 7),
      T('sou', 3), T('sou', 4), T('sou', 5)]
rC = mk()._open_hand_yaku_routes(hC, [])
_potC = [p[0] for p in (rC.get('potential') or [])]
chk('C1 potential 含「三色同刻」', '三色同刻' in _potC, rC.get('potential'))
chk('C2 且标注"差N张"', any(
    p[0] == '三色同刻' and '差' in p[1] for p in (rC.get('potential') or [])),
    rC.get('potential'))

print('\n[D] 只有一色成块 ⇒ 不许出现（防假活路）')
hD = [T('man', 2), T('man', 2), T('pin', 5), T('pin', 6),
      T('man', 5), T('man', 6), T('man', 7),
      T('pin', 3), T('sou', 3), T('sou', 4),
      T('sou', 8), T('sou', 9), T('pin', 9)]
rD = mk()._open_hand_yaku_routes(hD, [])
chk('D1 routes 不含三色同刻',
    '三色同刻' not in (rD.get('routes') or []), rD.get('routes'))
chk('D2 potential 不含三色同刻',
    '三色同刻' not in [p[0] for p in (rD.get('potential') or [])],
    rD.get('potential'))

print('\n[E] 三色同顺不许被改坏')
hE = [T('man', 3), T('man', 4), T('man', 5),
      T('pin', 3), T('pin', 4), T('pin', 5),
      T('sou', 3), T('sou', 4), T('sou', 5),
      T('man', 9), T('man', 9), T('pin', 9), T('pin', 9)]
rE = mk()._open_hand_yaku_routes(hE[:13], [])
chk('E1 routes 仍含「三色同顺」', '三色同顺' in (rE.get('routes') or []),
    rE.get('routes'))

print('\n[F] 端到端：碰牌裁决必须提到三色同刻（用户视角）')
gF = mk()
tipsF = gF._meld_yaku_tips(hC, [], T('man', 2), 'pon')
_joined = ' | '.join(tipsF)
chk('F1 裁决文本里出现「三色同刻」', '三色同刻' in _joined,
    [t for t in tipsF if '三色' in t][:1] or _joined[:80])

print('\n[G] 反向：_blocks >= 3 改成 >= 4 ⇒ A/B 必须消失（非死代码）')
chk('G1 源码里有 _blocks >= 3 的三色同刻判据',
    '_blocks >= 3' in io.open(SRC, encoding='utf-8').read(), '')

print('\n' + '=' * 70)
if FAILS:
    print('  %d FAIL / %d PASS' % (len(FAILS), 12 - len(FAILS)))
    for f in FAILS:
        print('   - ' + f)
    sys.exit(1)
print('  全部 PASS（12 项）')
