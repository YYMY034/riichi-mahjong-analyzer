# -*- coding: utf-8 -*-
"""r58.12 诊断探针：大番档把「振听死听」顶成了 Top1

用户原话（2026-11-02 17:20，吃 6条 之后被服务器代打 6万）：
    "刚刚振听6条不该吃的，这样振听了，你还以为我胡了"

现场（`logs/auto_debug_20261102.log`）：
```
[17:19:57.218] [AUTO] 排程自动吃（epoch=661）｜✅推荐 可吃: 6条 → 6条7条8条
[17:19:58.222] [AUTO] 自动吃已注入（seq=65281 index=0）
[17:19:59.322] [HAND] 进张护栏手牌：西 西 1万 2万 3万 4万 5万 6万
[17:19:59.322] [UKEIRE] 进张护栏：Top1 西 → 1万（进张 2 → 11，少 82%）
[17:19:59.324] [WAIT] 待牌和率重排：西（和率 52% × 花色冷度 1.13，1 种待牌）
                      顶替 1万（73%），全体和率极差 33.0pp｜打后役 有役 vs 有役
                      ｜大番 7.50 vs 5.25
```
（5 秒没人打牌 ⇒ 服务器替用户打 6万 ⇒ 6万 进河 ⇒ 「振听标注: 3万 6万(振听)」）

手牌还原（吃 6条 之后的 8 张暗手 + 2 组副露）：
    暗手 `西 西 1万 2万 3万 4万 5万 6万`
    副露 【中中中】【6条7条8条】
   · 打 `西` ⇒ `西 123456m` ⇒ 听 **西单骑**；**西 是我 17:16:12 自己打过的**
     ⇒ 整手振听 ⇒ 只能自摸（和率 52% 已经是振听后的数）
   · 打 `1万` ⇒ `西西 23456m` ⇒ 听 **4万/7万** 两面、**活待**（和率 73%、进张 11）

链条：
  ① 进张护栏已经纠正过：`Top1 西 → 1万（进张 2 → 11）`
  ② 待牌和率重排又把它翻回去 —— 因为 r58.8 的排序 key 是
     `(役, 危险档, **大番档**, 和率)`，**没有「振听」这一档**。
     打西 大番 7.50 > 打1万 5.25，差 2.25 ≥ `WAIT_RERANK_BIG_GAP`(1.0)
     ⇒ 打西 拿 `_bcls=0`、打1万 拿 `_bcls=1` ⇒ 大番档压过和率档。

这就是纪律 #31 的重演：r58.8 给本函数加了「大番」维度，但**没把「振听」
列进排序 key**。而 r58.1 已经承认振听必须把和率腰斩 —— 上一档绕过了它。

断言：
  A1 打西 ⇒ 待牌 = {西}，整手振听（西在我河里）
  A2 打1万 ⇒ 待牌 = {4万, 7万}，不振听
  A3 现状复现：重排后 Top1 = 西（振听死听）
  A4 打西 的和率 < 打1万 的和率（r58.1 已打折，但压不过大番档）
  A5 大番档确实把打西 判成 0 档、打1万 判成 1 档
  D1 修复后：Top1 = 1万（活待两面）
  D2 修复后：打西 的 `_wait_fcl` = 1、打1万 = 0（振听档在位）
  E1 唯一不振听候选活张 <= `WAIT_RERANK_FURI_MIN_LIVE` 时不强行让位

用法: python probe_r5812_wait_furi_cls.py [源码路径]
"""
import importlib.util
import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_p5812', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_p5812'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None

G = CUR.CompleteMahjongRecordEnhancedGUI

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


def hz(v):
    return MT('honor', v)


class MockTM:
    def __init__(self):
        self.wind_names = {'east': '东', 'south': '南',
                           'west': '西', 'north': '北'}
        self.player_wind = '东'

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {'self': 'east', 'next': 'south',
                'opposite': 'west', 'prev': 'north'}


# 我河（17:15~17:19 的注入出牌记录）。两张关键：西（17:16:12）、9条（17:18:39）
MY_RIVER = (parse('2m 9m 3s 8m 1p 2p 1s 2s 4s')
            + [hz(3), hz(5), hz(2), hz(6)] + parse('9s'))

# 吃后暗手 8 张 + 2 组副露
HAND = parse('123456m') + [hz(3), hz(3)]
PON = [hz(7), hz(7), hz(7)]          # 中中中
CHI = parse('678s')                  # 6条7条8条
MELDS = [{'tiles': list(PON), 'type': 'pon', 'from': 'west'},
         {'tiles': list(CHI), 'type': 'chi', 'from': 'north'}]
MELD_TILES = list(PON) + list(CHI)


def new_gui(big_map=None):
    g = G.__new__(G)
    g.turn_manager = MockTM()
    g.root = tk.Tk()
    g.root.withdraw()
    g.player_hands = {'east': list(HAND), 'south': [], 'west': [], 'north': []}
    g.player_melds = {'east': [dict(m) for m in MELDS],
                      'south': [], 'west': [], 'north': []}
    g.public_discards = {'east': list(MY_RIVER),
                         'south': [], 'west': [], 'north': []}
    g.round_wind_var = tk.StringVar(value='东')
    g.player_wind_var = tk.StringVar(value='东')
    g.is_dealer_var = tk.BooleanVar(value=False)
    g.current_dora_indicators = []
    g.is_sanma = False
    g.mini_overlay = None
    g.riichi_players = set()
    g._is_my_turn = True
    g.tiles_left = 30
    g._mc_cache = {}
    g._server_tingpais = []
    g._my_zhenting = False
    g.root.after = lambda ms, f=None, *a: (f(*a) if f else None)

    # 危险度全 0：本探针只测「振听档 vs 大番档」，别让危险档掺进来
    def _d0(r, riichi_now=False):
        return 0

    g._danger_of_result = _d0
    G._danger_of_result = staticmethod(_d0)
    g._wait_suit_cold = lambda pos: {}
    if big_map is not None:
        # 打桩：按 eq 里剩几张「西」区分（打西 ⇒ 1 张 / 打1万 ⇒ 2 张）
        def _fake_big(eq, closed):
            _nw = sum(1 for t in eq
                      if (t.suit, t.value) == ('honor', 3))
            return (big_map['one'] if _nw <= 1 else big_map['two'], 0.0)

        g._evaluate_big_yaku_strength = _fake_big
    return g


def mk_results():
    # 原序：西 在前（进张护栏之前的上游 Top1）
    return [
        {'tile': hz(3), 'total_score': 10.0, 'yaku_reach_after': 2},
        {'tile': MT('man', 1), 'total_score': 12.0, 'yaku_reach_after': 2},
    ]


def waits_after(g, drop):
    """打掉 drop 之后的待牌（13 张等效口径 = 7 张暗手 + 6 张副露）"""
    h = list(HAND)
    for i, t in enumerate(h):
        if (t.suit, t.value) == (drop.suit, drop.value):
            h.pop(i)
            break
    return g._find_winning_tiles(h + list(MELD_TILES),
                                 locked_groups=[list(PON), list(CHI)])


print('\n[0] 夹具自检：两种切法的待牌')
g = new_gui()
_w_west = sorted((t.suit, t.value) for t in (waits_after(g, hz(3)) or []))
_w_m1 = sorted((t.suit, t.value) for t in (waits_after(g, MT('man', 1)) or []))
print('     打西  ⇒ 待牌 %s' % (_w_west,))
print('     打1万 ⇒ 待牌 %s' % (_w_m1,))
_river_k = set((t.suit, t.value) for t in MY_RIVER)
ck('A1 打西 ⇒ 待牌只有 西 且整手振听',
   _w_west == [('honor', 3)] and bool(_river_k & set(_w_west)),
   '待牌 %s' % (_w_west,))
ck('A2 打1万 ⇒ 待牌三面 1万/4万/7万（比打西 的 1 种宽得多）',
   _w_m1 == [('man', 1), ('man', 4), ('man', 7)],
   '待牌 %s' % (_w_m1,))
ck('A2b 打1万 里「1万」也撞河 —— 但那是**刚打出的那张**，'
   '说明「打什么听什么」的振听必须按「打后」状态判',
   ('man', 1) in [k for k in _w_m1], '%s' % (_w_m1,))

print('\n[A] 现场复现（修复前 Top1 = 西 / bcls=[0,1]，现已修）')
g = new_gui(big_map={'one': 7.50, 'two': 5.25})
res = mk_results()
g._apply_wait_quality_rerank(res, list(HAND), 'east',
                            [dict(m) for m in MELDS],
                            known_ct=None, danger_thr=0, riichi_now=False)
top = res[0]
_top_west = ((top.get('tile').suit, top.get('tile').value) == ('honor', 3))
print('     Top1 = %s ｜ rate=%s ｜ bcls=%s'
      % (top.get('tile'), top.get('_wait_rate'),
         [r.get('_wait_bcls') for r in res]))
_rates = {(r['tile'].suit, r['tile'].value): r.get('_wait_rate') for r in res}
ck('A4 打西 的和率 < 打1万（r58.1/r58.13 已按振听打折）',
   (_rates.get(('honor', 3)) or 0) < (_rates.get(('man', 1)) or 0),
   '%s' % (_rates,))

print('\n[D] 修复后：大番档过了「活张」闸门')
ck('D1 修复后 Top1 = 1万（活待两面）', not _top_west,
   '实际 Top1 = %s' % (top.get('tile'),))
_wcs = {(r['tile'].suit, r['tile'].value): r.get('_wait_wc') for r in res}
_fus = {(r['tile'].suit, r['tile'].value): r.get('_wait_furi') for r in res}
print('     活张 = %s ｜ 振听 = %s ｜ bcls = %s'
      % (_wcs, _fus, [r.get('_wait_bcls') for r in res]))
ck('D2 打西 活张远少于 打1万（这就是大番档该让位的原因）',
   (_wcs.get(('honor', 3)) or 0) < (_wcs.get(('man', 1)) or 0),
   '%s' % (_wcs,))
ck('D3 打西 的 `_wait_bcls` 被闸门降成 1（不许再拿 0 档）',
   any(r.get('_wait_bcls') == 1
       and (r['tile'].suit, r['tile'].value) == ('honor', 3) for r in res),
   'bcls=%s' % [r.get('_wait_bcls') for r in res])
ck('D4 「打什么听什么」判成振听（打西 听西、打1万 听1万）',
   _fus.get(('honor', 3)) == 1 and _fus.get(('man', 1)) == 1,
   '%s' % (_fus,))

print('\n[E] 反向：活张差得不多时，大番档必须照常生效（不误伤 r58.8）')
g2 = new_gui(big_map={'one': 7.50, 'two': 5.25})


# 打桩活张：打西 6、打1万 11 ⇒ 6 >= 11*0.5=5 ⇒ 闸门**不该**触发
def _count_stub(self, eq, known=None, **kw):
    kinds = set((t.suit, t.value) for t in eq)
    return 11 if ('man', 1) not in kinds else 6


g2._count_winning_tiles = _count_stub.__get__(g2, G)
res2 = mk_results()
g2._apply_wait_quality_rerank(res2, list(HAND), 'east',
                             [dict(m) for m in MELDS],
                             known_ct=None, danger_thr=0, riichi_now=False)
_t2 = res2[0]
print('     Top1 = %s ｜ 活张 = %s ｜ bcls = %s'
      % (_t2.get('tile'),
         [(r['tile'].suit, r['tile'].value, r.get('_wait_wc')) for r in res2],
         [r.get('_wait_bcls') for r in res2]))
ck('E1 活张 6 vs 11（>= 一半）⇒ 闸门不触发，大番仍把打西 排第一',
   (_t2.get('tile').suit, _t2.get('tile').value) == ('honor', 3),
   'Top1=%s' % (_t2.get('tile'),))

print('\n==== r58.12: %d 项失败 ====' % len(FAILS))
if FAILS:
    for f in FAILS:
        print('  失败: %s' % f)
    sys.exit(1)
print('全部通过')
