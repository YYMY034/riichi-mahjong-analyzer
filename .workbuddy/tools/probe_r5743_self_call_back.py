# -*- coding: utf-8 -*-
"""r57.43 探针：副露不许把「自己上一手刚打的牌」叫回来

## 现场（logs/auto_debug_20261028.log，18:47 那一局）

  [18:48:55.345] [UKEIRE] 进张护栏：Top1 中 → 6万（进张 47 → 62，少 24%）
  [18:48:56.356] [PLAY]   注入出牌 6万 → 6m（摸切声明=False）
  [18:49:05.029] [AUTO]   排程自动吃｜✅推荐 可吃: 6万 → 6万7万8万（最优 6万7万8万）
                          → ✅ 吃提速：向听 4→3
  [18:49:06.031] [AUTO]   自动吃已注入（seq=65270 index=0）

9 秒、间隔 1 手，同一张 6万：先被护栏当"该打的牌"打出去（拆了 678万），
9 秒后副露引擎又用 7万8万 把它吃回来（重组 678万）。

净效果 = **白送一次出牌** + 把 678万 锁成副露（丢掉两面待牌自由度）。
两条链路各自都对，合起来是净亏 —— 因为谁都不记得"这牌刚打过"。

用户原话：「然后还打出了6万拆顺子，然后又吃6万，很怪啊…
           我觉得完全是你没优化好，直接塞了两套代码然后互相冲突」

## 修法（r57.43）

1. 出牌注入处记 `_my_recent_discards`（最近 4 张，(epoch, '6万')）。
2. `_is_self_call_back(tile)` 只认**上一手**（中间摸打过别的牌就不算 ——
   那时牌型已经变了，把旧牌叫回来可能是对的）。
3. `_meld_yaku_tips` 在 tips 头部补一条 ⚠️。
4. `_meld_verdict` 把它列进"硬提示"档（与「把听牌形打坏」「待牌变窄」
   「七对子路线作废」同档），压在 ✅ 池之上 ⇒ 自动链不再代点。

## 断言

  F1 `_is_self_call_back` 语义：同名上一手 ⇒ True；别的牌 ⇒ False；空 ⇒ False
  F2 只认上一手：记录里更早有同名牌、但上一手是别的牌 ⇒ False
  F3 `_meld_yaku_tips` 真的产出那条 ⚠️（吃/碰/大明杠 三种）
  F4 `_meld_verdict`：✅池 + 这条 ⚠️ ⇒ ⚠️谨慎（不被 ✅ 吞回）
  F5 反向防呆：没有这条 ⚠️ 时，同样的 ✅池 ⇒ 仍是 ✅推荐（没改坏）
  F6 暗杠/加杠 不受影响（走 `_kan_self_yaku_tips`，不吃这条闸门）
  F7 源码接线：注入处真的写 `_my_recent_discards`

用法: python probe_r5743_self_call_back.py
"""
import importlib
import os
import sys

SRC = '日麻记牌器增强版.py'
PROJ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FAILS = []
HONOR = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}


def ck(name, cond, detail=''):
    if cond:
        print(f'  PASS {name}')
    else:
        print(f'  FAIL {name}  {detail}')
        FAILS.append(name)


def build_instance(mod):
    gui_class = None
    for name in dir(mod):
        obj = getattr(mod, name)
        if isinstance(obj, type) and hasattr(obj, '_open_hand_yaku_routes'):
            gui_class = obj
            break
    inst = gui_class.__new__(gui_class)
    import tkinter as tk
    inst.root = tk.Tk()
    inst.root.withdraw()

    class MockTM:
        def get_my_position(self):
            return 'south'

        def get_relative_positions(self):
            return {'self': 'south', 'next': 'west',
                    'opposite': 'north', 'prev': 'east'}

    inst.turn_manager = MockTM()
    inst.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.round_wind_var = tk.StringVar(value='东')
    inst.player_wind_var = tk.StringVar(value='南')
    inst.is_dealer_var = tk.BooleanVar(value=False)
    inst.riichi_players = set()
    inst.is_sanma = False
    inst.player_count = 4
    inst._my_zhenting = False
    inst._server_tingpais = []
    inst.current_dora_indicators = []
    inst._opp_tsumogiri = {}
    inst._my_recent_discards = []
    inst._riichi_turn = {}
    inst._shanten_cache = {}
    inst._one_step_cache = {}
    inst._win_tiles_cache = {}
    inst._advance_count_cache = {}
    try:
        mod.auto_diag = lambda *a, **k: None
    except Exception:
        pass
    inst._update_work_log = lambda *a, **k: None
    return inst


def H(mod, spec):
    out = []
    for grp in spec.split():
        suit = grp[-1]
        body = grp[:-1]
        smap = {'m': 'man', 'p': 'pin', 's': 'sou'}
        if suit in smap:
            for ch in body:
                out.append(mod.MahjongTile(smap[suit], int(ch)))
        else:
            for ch in body:
                out.append(mod.MahjongTile('honor', HONOR[ch]))
    return out


def main():
    sys.path.insert(0, PROJ)
    mod = importlib.import_module(SRC[:-3])
    inst = build_instance(mod)
    T = mod.MahjongTile

    print('[F1] _is_self_call_back 语义')
    inst._my_recent_discards = []
    ck('F1a 空记录 ⇒ False', inst._is_self_call_back(T('man', 6)) is False)
    inst._my_recent_discards = [(11, '6万')]
    ck('F1b 上一手同名 ⇒ True', inst._is_self_call_back(T('man', 6)) is True,
       'tile=%r' % T('man', 6))
    ck('F1c 别的牌 ⇒ False', inst._is_self_call_back(T('man', 5)) is False)

    print('\n[F2] 只认上一手（更早有同名牌不算）')
    inst._my_recent_discards = [(9, '6万'), (10, '3筒')]
    ck('F2a 上一手是 3筒 ⇒ False', inst._is_self_call_back(T('man', 6)) is False)
    inst._my_recent_discards = [(9, '3筒'), (10, '6万')]
    ck('F2b 上一手是 6万 ⇒ True', inst._is_self_call_back(T('man', 6)) is True)

    print('\n[F3] _meld_yaku_tips 真的产出那条 ⚠️')
    # 暗手 11 张：含 7万8万（吃 6万 用），另有役牌对子 中中
    hand = H(mod, '中中z 78m 34p 6p 2589s')
    print('      暗手 %d 张' % len(hand))
    inst._my_recent_discards = [(11, '6万')]
    for action, extra in (('chi', H(mod, '78m')),
                          ('pon', None),
                          ('kan', None)):
        if action == 'chi':
            tips = inst._meld_yaku_tips(hand, [], T('man', 6), 'chi', extra)
        else:
            # 碰/杠需要手里有 2/3 张 6万
            h2 = list(hand) + [T('man', 6)] * (2 if action == 'pon' else 3)
            tips = inst._meld_yaku_tips(h2, [], T('man', 6), action)
        hit = [t for t in tips if '刚打过又叫回来' in t]
        print('      %-4s tips 条数=%d，命中=%d' % (action, len(tips), len(hit)))
        for t in tips:
            print('        · %s' % t[:70])
        ck('F3 %s 带上了「刚打过又叫回来」' % action, len(hit) == 1)

    print('\n[F4] _meld_verdict：✅池 + 这条 ⚠️ ⇒ ⚠️谨慎')
    tips_mix = ['✅ 吃提速：向听 4→3，做牌速度约 2 倍',
                '✅ 吃后可做【混全带幺九】',
                '⚠️ 这牌（6万）你上一手刚打过又叫回来：等于**白送一次出牌**']
    v = inst._meld_verdict(tips_mix, 'chi')
    print('      裁决 = %r' % v)
    ck('F4 压成 ⚠️谨慎', v == '⚠️谨慎 ', 'got=%r' % v)

    print('\n[F5] 反向防呆：没有这条 ⚠️ 时仍是 ✅推荐')
    tips_ok = ['✅ 吃提速：向听 4→3，做牌速度约 2 倍',
               '✅ 吃后可做【混全带幺九】']
    v2 = inst._meld_verdict(tips_ok, 'chi')
    print('      裁决 = %r' % v2)
    ck('F5 仍是 ✅推荐', v2 == '✅推荐 ', 'got=%r' % v2)

    print('\n[F6] 暗杠/加杠 不受影响')
    inst._my_recent_discards = [(11, '6万')]
    tips_kan = inst._meld_yaku_tips(H(mod, '6666m 123p 45s'), [], T('man', 6),
                                    'ankan')
    hit = [t for t in tips_kan if '刚打过又叫回来' in t]
    print('      ankan tips 条数=%d 命中=%d' % (len(tips_kan), len(hit)))
    ck('F6 暗杠不掺这条闸门', len(hit) == 0)

    print('\n[F7] 源码接线')
    src = open(os.path.join(PROJ, SRC), encoding='utf-8').read()
    ck('F7a 注入处写 _my_recent_discards', '_my_recent_discards = _rec[-4:]' in src)
    ck('F7b 初始化存在', 'self._my_recent_discards = []' in src)
    ck('F7c 裁决链读它', "self._is_self_call_back(tile)" in src)
    ck('F7d verdict 硬提示分支在位',
       "t.startswith('⚠️') and '刚打过又叫回来' in t" in src)

    print('\n==== %s ====' % ('全部通过' if not FAILS
                              else 'FAIL: %d 项 → %s' % (len(FAILS), FAILS)))
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
