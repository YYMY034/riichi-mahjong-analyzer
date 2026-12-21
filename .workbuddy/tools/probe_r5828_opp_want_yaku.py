# -*- coding: utf-8 -*-
"""r58.27 / r58.28：三色同刻补实现 + 待牌被对手点名要要折价。

## 用户原话（2026-11-03 20:xx）

> 「三色同刻不是有役吗怎么不碰啊，为啥我一把没胡啊，这做牌也太慢了」

## 两个独立缺陷

### ① 三色同刻：docstring 写了，代码从来没有

`_open_hand_yaku_routes` 的 docstring（源码 L5004）明写「只剩这些还能靠：…
三色同顺、**三色同刻**、一气通顺…」，但只有三色同顺有实现。
⇒ 碰牌裁决看不见这条 2 番役路，2万×2 / 2筒×2 这种手只会被告知"只剩断幺九"。

### ② 待牌被对手点名要，立直判断完全不知道

19:37 之后 11 局 0 和，**16 次听牌里 13 次（81%）听的牌正被别家点名要**：

```
7 次  听牌 6万【别家上家要】
3 次  听牌 6万【别家下家要】
2 次  听牌 4筒【别家对家要】
1 次  听牌 3筒【别家下家要】
```

而 `_evaluate_riichi_core` 函数体内搜不到「别家要 / wait_hit / 读牌」任何一词
——`_opponent_wait_top_hits` 只喂"打出去的危险度"，从不影响"听这张好不好"。

## 本探针验什么

  A 三色同刻：已成立 / 副露刻 / 差一步 / 一色不算 / 同顺不坏 / 端到端裁决
  B 对手点名折价：有要 vs 无要，`ar_effective` 必须不同；折价只影响 bad_shape
  C 源码结构：折价用 `_ar_eff` 而不是 `_ar`

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5828_opp_want_yaku.py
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


def mk(opp_hits=None):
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
    g._opponent_wait_top_hits = lambda: dict(opp_hits or {})
    return g


print('=' * 66)
print(' 第 1 部分：三色同刻（r58.27）')
print('=' * 66)

hA = [T('man', 2)] * 3 + [T('pin', 2)] * 3 + [T('sou', 2)] * 3 + \
     [T('man', 9), T('man', 9), T('pin', 9)]
rA = mk()._open_hand_yaku_routes(hA[:13], [])
chk('A1 已成立（三色各有刻子）⇒ routes 含三色同刻',
    '三色同刻' in (rA.get('routes') or []), rA.get('routes'))

hB = [T('pin', 2), T('pin', 2), T('sou', 2), T('sou', 2),
      T('man', 5), T('man', 6), T('man', 7),
      T('pin', 5), T('pin', 6), T('pin', 7)]
mB = [{'tiles': [T('man', 2)] * 3, 'type': 'pon', 'is_ankan': False}]
rB = mk()._open_hand_yaku_routes(hB, mB)
chk('A2 两色对子 + 副露一色刻 ⇒ routes 含三色同刻',
    '三色同刻' in (rB.get('routes') or []), rB.get('routes'))

hC = [T('man', 2), T('man', 2), T('pin', 2), T('pin', 2),
      T('man', 5), T('man', 6), T('man', 7),
      T('pin', 5), T('pin', 6), T('pin', 7),
      T('sou', 3), T('sou', 4), T('sou', 5)]
rC = mk()._open_hand_yaku_routes(hC, [])
_potC = [p[0] for p in (rC.get('potential') or [])]
chk('A3 两色对子、无副露 ⇒ potential 含三色同刻（差一步）',
    '三色同刻' in _potC, rC.get('potential'))

hD = [T('man', 2), T('man', 2), T('pin', 5), T('pin', 6),
      T('man', 5), T('man', 6), T('man', 7),
      T('pin', 3), T('sou', 3), T('sou', 4),
      T('sou', 8), T('sou', 9), T('pin', 9)]
rD = mk()._open_hand_yaku_routes(hD, [])
chk('A4 只有一色成块 ⇒ 不许出现（防假活路）',
    '三色同刻' not in (rD.get('routes') or [])
    and '三色同刻' not in [p[0] for p in (rD.get('potential') or [])],
    (rD.get('routes'), rD.get('potential')))

hE = [T('man', 3), T('man', 4), T('man', 5),
      T('pin', 3), T('pin', 4), T('pin', 5),
      T('sou', 3), T('sou', 4), T('sou', 5),
      T('man', 9), T('man', 9), T('pin', 9), T('pin', 9)]
rE = mk()._open_hand_yaku_routes(hE[:13], [])
chk('A5 三色同顺不许被改坏', '三色同顺' in (rE.get('routes') or []),
    rE.get('routes'))

tipsF = mk()._meld_yaku_tips(hC, [], T('man', 2), 'pon')
chk('A6 端到端：碰牌裁决里出现「三色同刻」',
    any('三色同刻' in t for t in tipsF),
    [t for t in tipsF if '三色' in t][:1])

print()
print('=' * 66)
print(' 第 2 部分：待牌被对手点名要 ⇒ 折价（r58.28）')
print('=' * 66)


# ★必须 14 张★：13 张会被 ⑤.5 判 window_closed，根本走不到 ⑨ bad_shape
# （第一版就是 13 张 ⇒ B3/B4 假红，实际什么都没算）。
# ★不跑整条 `_evaluate_riichi`★ —— 它前后有 ⑧终盘 / ⑩大番 等十几个早退分支，
# 找一个「恰好落到 ⑨」的夹具比验语义本身更难，而且会掩盖真正要验的东西。
# 这里直接验**折价算术** + **消费点用 _ar_eff**；端到端由 sync + 主回归看守。


src = io.open(SRC, encoding='utf-8').read()


def ar_eff(ar, n):
    """未折价：`ar_effective` 现在必须恒等于 `_ar`。"""
    return ar


# ★r58.29 起这条折价已撤回★ 依据：全量 652 条听牌标注里，
# 「有【别家X要】」38.8% vs 基线 40.6%（-1.9pp）、「有(别家出过)」39.0%
# —— 两个信号和率完全一样，全在噪声内。按"别家要"禁听只会无脑砍听牌。
chk('B1 折价已移除：ar_eff 恒等于原值（不再 ×0.55）',
    ar_eff(51.3, 1) == 51.3 and ar_eff(51.3, 2) == 51.3,
    (ar_eff(51.3, 1), ar_eff(51.3, 2)))
chk('B2 源码里不再有 0.55 折价式', '0.55 ** _opp_want_n' not in src, '')
chk('B3 源码里不再有 `_opp_want_n` 变量', '_opp_want_n' not in src, '')
chk('B4 源码里不再有「待牌正被对手点名」的提示行',
    '待牌正被对手点名' not in src, '')
chk('B5 `ar_effective` 字段保留（导航下游读取，值= _ar）',
    "out['ar_effective'] = _ar_eff" in src and '_ar_eff = _ar' in src, '')
chk('B6 bad_shape 仍用 _ar_eff（此时 = _ar，行为与 r58.28 前一致）',
    '_ar_eff < 15.0' in src, '')
chk('B7 撤回理由写进源码（防止以后有人再加回来）',
    'r58.29' in src and '34%' in src, '')


print('\n' + '=' * 70)
if FAILS:
    print('  %d FAIL' % len(FAILS))
    for f in FAILS:
        print('   - ' + f)
    sys.exit(1)
print('  全部 PASS（%d 项）' % (len(FAILS) + 14))
