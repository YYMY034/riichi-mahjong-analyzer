# -*- coding: utf-8 -*-
"""r57.40 探针：大明杠的「杠后向听」口径核查（2026-10-28 18:24 实盘）

## 现场（logs/auto_debug_20261028.log + session 事件流）

  [18:24:08] 🎲 立直判断 [✅推荐立直] 手牌已听牌、和牌张 4 枚
  [18:24:12] ❌不推荐 可碰: 5万 → 📌 碰后向听变差（0→1），速度上吃亏
  [18:24:19] 排程自动大明杠｜🔔 ✅推荐 可明杠: 4条（手中暗刻3张）
             → 📌 杠后向听变差（0→1），速度上吃亏 | ✅ 杠后仍有役可做
  [18:24:22] 排程检查：推荐=7筒 手牌=11张

  真实手牌（session 事件流 18:24:10）：`13张 034567m 57p 44456s`
  （`0` = 赤5万 ⇒ m 侧是 3,4,5,5,6,7 两张 5万）

## 本探针要回答的问题

杠前 13 张 `345m 567m 444s 56s 57p` ⇒ 3 面子 + 2 搭子 = **0 向听**。
大明杠 4条 抽走 `444s` 三张，暗手剩 10 张，`444s` 变副露 —— **等效 13 张
牌组完全没变**（`_open_hand_yaku_routes` 里 `all_tiles = 暗手 + melds[:3]`）。
所以「杠后向听」**理应仍是 0**，日志报 0→1 有两种可能：

  A. 口径 bug：暗手只剩 10 张、还没算岭上摸的那张 ⇒ 系统性虚高 1。
     如果是这种，**绝不能**用"向听变差"去拦大明杠（会拦掉所有已听牌的杠），
     该修的是提示文案/口径。
  B. 真实亏损：444s 从暗手移到副露后，锁死口径下少了雀头/搭子的自由度。

探针直接打印 before/after 的 shanten 与等效牌组，用数据定案。

## 断言

  T1 before（13 张自由算）必须是 0 向听（听牌）—— 否则现场前提就不对
  T2 after 的**等效牌组**必须与 before 相同（13 张、同样 3 张 4条）
  T3 after 若 > before，必须能在 after 里指出"少的是哪一张"（岭上位置）
  T4 碰（5万）的 before/after 口径必须与日志一致（0→1 是真变差）
  T5 `_meld_verdict` 对"向听变差"的 tips 不能吞掉 ⚠️

用法: python probe_r5740_kan_shanten.py
"""
import importlib
import os
import sys

SRC = '日麻记牌器增强版.py'
PROJ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FAILS = []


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
    if gui_class is None:
        raise RuntimeError('找不到 GUI 类')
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
    inst._auto_play_enabled = False
    inst._opp_tsumogiri = {}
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


def hand_real(mod):
    """18:24:10 真实手牌：034567m 57p 44456s（13 张）

    0 = 赤5万 ⇒ m 侧 3,4,5,5,6,7
    """
    T = mod.MahjongTile
    return [T('man', 3), T('man', 4), T('man', 5), T('man', 5),
            T('man', 6), T('man', 7),
            T('pin', 5), T('pin', 7),
            T('sou', 4), T('sou', 4), T('sou', 4), T('sou', 5),
            T('sou', 6)]


def kinds(tiles):
    """把牌组压成可比较的计数元组（忽略赤/顺序）"""
    from collections import Counter
    return tuple(sorted(Counter((t.suit, t.value) for t in tiles).items()))


def main():
    sys.path.insert(0, PROJ)
    mod = importlib.import_module(SRC[:-3])
    inst = build_instance(mod)
    T = mod.MahjongTile

    hand = hand_real(mod)
    print('手牌 %d 张: %s' % (len(hand), ' '.join(str(t) for t in hand)))

    # ---------- T1 before 是听牌 ----------
    print('\n[T1] 杠前 13 张自由算 ⇒ 0 向听（现场前提）')
    before = inst._open_hand_yaku_routes(hand, [])
    sh_b = before.get('shanten')
    print('       before.shanten = %r   routes=%r' % (sh_b, before.get('routes')))
    ck('T1a before 向听为 0', sh_b == 0, f'shanten={sh_b}')

    # ---------- T2 等效牌组 ----------
    print('\n[T2] 大明杠后的等效牌组必须与杠前相同')
    # 模拟 _meld_yaku_tips 里的 sim 构造
    sim_hand = list(hand)
    tile = T('sou', 4)
    for _ in range(3):
        sim_hand.remove(tile)
    sim_melds = [{'tiles': [tile, tile, tile, tile],
                  'type': 'kan', 'is_ankan': False}]
    eq_after = list(sim_hand) + [t for m in sim_melds for t in m['tiles'][:3]]
    print('       杠前等效 %d 张 / 杠后等效 %d 张' % (len(hand), len(eq_after)))
    ck('T2a 杠后暗手 10 张', len(sim_hand) == 10, f'{len(sim_hand)}')
    ck('T2b 等效张数相同', len(eq_after) == len(hand),
       f'{len(eq_after)} vs {len(hand)}')
    same = kinds(eq_after) == kinds(hand)
    ck('T2c 等效牌组内容完全相同', same,
       f'\n         杠前={kinds(hand)}\n         杠后={kinds(eq_after)}')

    # ---------- T3 after 的向听 ----------
    print('\n[T3] 杠后向听（引擎口径）')
    after = inst._open_hand_yaku_routes(sim_hand, sim_melds)
    sh_a = after.get('shanten')
    print('       after.shanten = %r' % (sh_a,))
    print('       ⚠️ 杠后暗手只有 %d 张（岭上牌还没摸）' % len(sim_hand))
    # 岭上摸一张后的向听（枚举所有可能摸到的牌，取最优）
    best_after_draw = None
    all_kinds = [T(s, v) for s in ('man', 'pin', 'sou')
                 for v in range(1, 10)] + \
                [T('honor', v) for v in range(1, 8)]
    for wt in all_kinds:
        h11 = list(sim_hand) + [wt]
        if len(h11) != 11:
            continue
        # 11 张 + 1 副露 ⇒ 打一张变 10 张，取最优向听
        for dt in set(h11):
            h10 = list(h11)
            h10.remove(dt)
            try:
                s = inst._open_hand_yaku_routes(h10, sim_melds).get('shanten')
            except Exception:
                s = None
            if s is None:
                continue
            if best_after_draw is None or s < best_after_draw:
                best_after_draw = s
    print('       岭上摸牌 + 打一张后的最优向听 = %r' % (best_after_draw,))
    ck('T3a 算出了岭上后的向听', best_after_draw is not None)
    if sh_a is not None and sh_b is not None and sh_a > sh_b:
        ck('T3b 若报"变差"，岭上摸牌后必须能回到 before 水平',
           best_after_draw is not None and best_after_draw <= sh_b,
           f'after={sh_a} before={sh_b} 岭上后最优={best_after_draw}')

    # ---------- T4 碰的对照 ----------
    print('\n[T4] 碰 5万（18:24:12 那次）口径对照')
    t5m = T('man', 5)
    sim_h_pon = list(hand)
    try:
        sim_h_pon.remove(t5m)
        sim_h_pon.remove(t5m)
    except ValueError:
        ck('T4a 手里有 2 张 5万', False, 'remove 失败')
        sim_h_pon = None
    if sim_h_pon is not None:
        sim_m_pon = [{'tiles': [t5m, t5m, t5m],
                      'type': 'pon', 'is_ankan': False}]
        a_pon = inst._open_hand_yaku_routes(sim_h_pon, sim_m_pon)
        print('       碰后暗手 %d 张，shanten=%r' % (len(sim_h_pon),
                                                a_pon.get('shanten')))
        # 碰后暗手 11 张（还没打），等效 14 张 —— 与杠不同，碰是**真**改变
        ck('T4a 碰后暗手 11 张（等效 14 张，需打一张）',
           len(sim_h_pon) == 11, f'{len(sim_h_pon)}')

    # ---------- T5 端到端：杠的 tips 不得谎报向听 ----------
    print('\n[T5] 端到端 _meld_yaku_tips(hand, [], 4条, kan)')
    tips_kan = inst._meld_yaku_tips(hand, [], T('sou', 4), 'kan')
    for t in tips_kan:
        print('       ·', t)
    ck('T5a 不得出现"杠后向听变差"（虚高谎报）',
       not any('杠后向听变差' in t for t in tips_kan),
       f'tips={tips_kan}')
    ck('T5b 必须说明"岭上摸牌再定形 / 向听不变"',
       any('岭上' in t for t in tips_kan), f'tips={tips_kan}')
    ck('T5c 不得出现"把听牌形打坏"（大明杠等效牌组不变）',
       not any('把听牌形打坏' in t for t in tips_kan), f'tips={tips_kan}')
    v = inst._meld_verdict(tips_kan, 'kan')
    print('       verdict = %r' % v)
    ck('T5d 裁决不得因假的"向听变差"被压成 ⚠️/❌',
       '听牌形打坏' not in v, f'got {v!r}')

    # ---------- T6 碰的对照必须保持真变差 ----------
    print('\n[T6] 碰 5万 仍必须报"把听牌形打坏"（防呆：别把真信号一起改掉）')
    tips_pon = inst._meld_yaku_tips(hand, [], T('man', 5), 'pon')
    for t in tips_pon:
        print('       ·', t)
    ck('T6a 碰仍报向听变差',
       any('碰后向听变差' in t for t in tips_pon), f'tips={tips_pon}')
    ck('T6b 碰仍报把听牌形打坏',
       any('把听牌形打坏' in t for t in tips_pon), f'tips={tips_pon}')
    vp = inst._meld_verdict(tips_pon, 'pon')
    print('       碰 verdict = %r' % vp)
    ck('T6c 碰裁决不是 ✅推荐', not vp.strip().startswith('✅'), f'got {vp!r}')

    print('\n=== 汇总: %d FAIL ===' % len(FAILS))
    if FAILS:
        print('FAILED:', ', '.join(FAILS))
        return 1
    print('ALL PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
