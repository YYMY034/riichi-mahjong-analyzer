# -*- coding: utf-8 -*-
"""r56.86 探针：10-21 11:00:11 白板危险度的**分对手归因**（真实牌河+真实座位）

背景：r56.85 报告说"⑥.5 守门拦对了（白=8/10 下家）"，但
  ① 那个探针的公共牌河是**空的**（纯先验），且把自风设成'东'；
  ② 真实那一局我是**南**（座位3），庄家东家=玩家2=我的**上家**，
     下家=玩家0(西)，对家=玩家1(北)；
  ③ 白最终被**玩家2（上家/庄家）**碰走（11:00:15 副露 555z），
     本局没有点炮（11:00:45 玩家0 荣和 玩家1 的西）。

本探针用真实舍牌序列重建三家画像，量白板对每家的危险度，
回答"危险度信号到底指没指对人家"。
"""
import importlib
import sys


def build_instance(mod):
    gui_class = None
    for name in dir(mod):
        obj = getattr(mod, name)
        if isinstance(obj, type) and hasattr(obj, '_evaluate_riichi'):
            gui_class = obj
            break
    if gui_class is None:
        raise RuntimeError('找不到含 _evaluate_riichi 的类')
    inst = gui_class.__new__(gui_class)

    import tkinter as tk
    inst.root = tk.Tk()
    inst.root.withdraw()

    # 真实座位：我=南；上家=东(玩家2/庄家)；下家=西(玩家0)；对家=北(玩家1)
    # 实证轮转（11:00:36 我→11:00:37 玩家0；11:00:08 玩家2→11:00:10 我）：
    #   南(我) → 西(玩家0) → 北(玩家1) → 东(玩家2) → 南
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
    inst._my_zhenting = False
    inst._server_tingpais = []
    inst.current_dora_indicators = []
    inst._auto_play_enabled = False
    # 【r57.39】r57.13 起 `_read_opponent_profile` 会读 `_opp_tsumogiri`
    # （手切/摸切标记，Akagi 听牌率表的 tedashi 维度）。本探针用
    # `__new__` 造实例、不跑 `__init__` ⇒ 必须手工补上，否则
    # AttributeError 直接炸掉整个探针（2026-10-28 实测）。
    inst._opp_tsumogiri = {}
    inst._riichi_turn = {}
    try:
        mod.auto_diag = lambda *a, **k: None
    except Exception:
        pass
    inst._update_work_log = lambda *a, **k: None
    return inst


def T(mod, suit, num, is_red=False):
    from mahjong_analyzer_complete import MahjongTile
    return MahjongTile(suit, num, is_red=is_red)


def main():
    sys.path.insert(0, '.')
    mod = importlib.import_module('日麻记牌器增强版')
    inst = build_instance(mod)

    # 11:00:11 时刻的真实舍牌（按时间序）
    # 上家 东 玩家2（庄家，最后碰走白的人）
    east = [T(mod, 'honor', 3), T(mod, 'pin', 6), T(mod, 'man', 2),
            T(mod, 'man', 5), T(mod, 'pin', 2), T(mod, 'man', 9)]
    # 下家 西 玩家0（本局荣和者，早巡碰了 777z）
    west = [T(mod, 'pin', 3), T(mod, 'man', 4), T(mod, 'sou', 2),
            T(mod, 'sou', 7), T(mod, 'sou', 1), T(mod, 'honor', 6)]
    # 对家 北 玩家1（本局点炮者：11:00:44 打西）
    north = [T(mod, 'honor', 7), T(mod, 'pin', 1), T(mod, 'honor', 7),
             T(mod, 'sou', 8), T(mod, 'sou', 8)]
    # 我 南 玩家3
    south = [T(mod, 'man', 1), T(mod, 'sou', 2), T(mod, 'pin', 9),
             T(mod, 'pin', 1), T(mod, 'honor', 6), T(mod, 'sou', 3),
             T(mod, 'sou', 8)]

    inst.public_discards = {'east': east, 'west': west,
                            'north': north, 'south': south}
    # 玩家0（西/下家）10:58:30 碰 777z
    inst.player_melds['west'] = [{'type': 'pon',
                                  'tiles': [T(mod, 'honor', 7)] * 3}]
    # Dora 指示牌 7p（hand A 真实值）
    inst.current_dora_indicators = [T(mod, 'pin', 7)]

    bai = T(mod, 'honor', 5)

    print('=== 11:00:11 三家画像（真实舍牌） ===')
    for pos, cn in (('east', '上家(玩家2/庄家)'), ('west', '下家(玩家0)'),
                    ('north', '对家(玩家1)')):
        prof = inst._read_opponent_profile(pos)
        print('  %-16s 舍牌=%s 副露=%s 早巡副露=%s'
              % (cn, [str(t) for t in prof.get('discards', [])],
                 prof.get('meld_count'), prof.get('meld_early')))

    print('\n=== 白板(5z) 分对手危险度 ===')
    known_ct = inst._get_known_used_counter('south')
    for pos, cn in (('east', '上家(玩家2/庄家)'), ('west', '下家(玩家0)'),
                    ('north', '对家(玩家1)')):
        try:
            prof = inst._read_opponent_profile(pos)
            d = inst._danger_against(bai, prof, known_ct)
            print('  %-16s danger = %s' % (cn, d))
        except Exception as e:
            print('  %-16s 异常 %s %s' % (cn, type(e).__name__, e))

    try:
        dpos, dname, dmax = inst._max_danger_of_tile(bai)
        print('\n  _max_danger_of_tile → max=%s（%s） ⇒ ⑥.5(_dmax>=7) 命中：%s'
              % (dmax, dname or '?', dmax >= 7))
    except Exception as e:
        print('  _max_danger_of_tile 异常:', type(e).__name__, e)

    print('\n=== 对照：实际发生的事 ===')
    print('  11:00:15 白被 玩家2（上家/庄家）碰成 555z  ⇒ 牌确实被要走了')
    print('  11:00:45 玩家0 荣和 玩家1 打的西(3z)        ⇒ 本局无点炮')
    return 0


if __name__ == '__main__':
    sys.exit(main())
