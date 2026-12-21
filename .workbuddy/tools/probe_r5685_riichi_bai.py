# -*- coding: utf-8 -*-
"""r56.85 探针：复现 10-21 11:00:11 "说要立直却没立" 那一手

用户原话："你看看日志吧，就是有一局这样了，我自己出的白立直的"
日志实锤（auto_debug_20261021.log + 工作日志_20261021_120200.txt）：
  11:00:10 📡 服务器允许的操作: 打牌、立直
  11:00:10 🀄 手牌更新: 14张 23478m 067p 567s 115z (回合=True)
  11:00:11 🧠 智能分析完成 - 推荐: 白｜💡 可做三色同顺
  11:00:12 已排队出牌请求（seq=65279 tile=5z moqie=False reach=False）  ← 没立直！
  11:00:15 🀄 [雀魂] 玩家2副露: 555z   ← 打出的白被碰成刻子

本探针用真实引擎跑 `_evaluate_riichi`，回答：
  ① 这一手到底返回什么 state/verdict（当前源码）
  ② `_evaluate_big_yaku_strength` 的三色同顺潜力是否 >= 6.5（⑩ big_hand 守门）
  ③ `_max_danger_of_tile(白)` / `_riichi_declare_wait_rank(白)` 是否会拦（⑥.5/⑥.5b）
  ④ 切到 `_server_operations={'types':[1]}`（权限帧到达前的竞态）结果是否不同
"""
import importlib
import io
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

    class MockTM:
        def get_my_position(self):
            return 'east'

        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    inst.turn_manager = MockTM()
    inst.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.round_wind_var = tk.StringVar(value='东')
    inst.player_wind_var = tk.StringVar(value='东')
    inst.is_dealer_var = tk.BooleanVar(value=False)
    inst.riichi_players = set()
    inst.is_sanma = False
    inst._my_zhenting = False
    inst._server_tingpais = []
    inst.current_dora_indicators = []
    # 立直判断链会写的状态
    inst._auto_play_enabled = False
    # 隔离副作用（模块级 auto_diag 是裸名调用）
    try:
        mod.auto_diag = lambda *a, **k: None
    except Exception:
        pass
    inst._update_work_log = lambda *a, **k: None
    return inst


def main():
    sys.path.insert(0, '.')
    mod = importlib.import_module('日麻记牌器增强版')
    from mahjong_analyzer_complete import MahjongTile

    inst = build_instance(mod)

    # 10-21 11:00:10 的真实手牌（14 张，门清）
    hand = [
        MahjongTile('man', 2), MahjongTile('man', 3), MahjongTile('man', 4),
        MahjongTile('man', 7), MahjongTile('man', 8),
        MahjongTile('pin', 5, is_red=True), MahjongTile('pin', 6),
        MahjongTile('pin', 7),
        MahjongTile('sou', 5), MahjongTile('sou', 6), MahjongTile('sou', 7),
        MahjongTile('honor', 1), MahjongTile('honor', 1), MahjongTile('honor', 5),
    ]
    print('手牌:', ' '.join(str(t) for t in hand), '=', len(hand), '张')
    bai = MahjongTile('honor', 5)

    # ④ 先看权限竞态：服务器只给 type=1（权限帧还没到）
    inst._server_operations = {'types': [1]}
    r_noperm = inst._evaluate_riichi(list(hand), [], False, 1, [])
    print('\n=== ④ 竞态：服务器只给打牌(type=1) ===')
    print('  state   =', r_noperm.get('state'))
    print('  verdict =', r_noperm.get('verdict'))
    for x in r_noperm.get('reasons', []):
        print('    -', x[:110])

    # ① 服务器给了 打牌+立直（日志 11:00:10 的真实状态）
    inst._server_operations = {'types': [1, 7]}
    r = inst._evaluate_riichi(list(hand), [], False, 1, [])
    print('\n=== ① 服务器给 打牌+立直(type=1,7)（11:00:10 真实状态）===')
    print('  state        =', r.get('state'))
    print('  verdict      =', r.get('verdict'))
    print('  need_riichi  =', r.get('need_riichi'))
    print('  best_discard =', r.get('best_discard'))
    print('  wait_count   =', r.get('wait_count'))
    print('  yaku_now     =', r.get('yaku_now'))
    print('  yaku_with_riichi =', r.get('yaku_with_riichi'))
    for x in r.get('reasons', []):
        print('    -', x[:110])

    ok = str(r.get('verdict', '')).startswith('✅')
    print('\n  ⇒ 自动立直链会代点吗：', '会（✅）' if ok else '不会（非✅）')

    # ② 三色同顺潜力（⑩ big_hand 守门 _pot >= 6.5）
    try:
        _kp = inst._get_known_used_counter('east')
        pot, routes = inst._evaluate_big_yaku_strength(
            list(hand), False, known_used=_kp)
        print('\n=== ② _evaluate_big_yaku_strength（三色同顺路线）===')
        print('  pot    =', pot)
        print('  routes =', routes)
        print('  ⇒ ⑩ big_hand 守门(_pot>=6.5) 命中：', bool(pot >= 6.5 and routes))
    except Exception as e:
        print('\n=== ② _evaluate_big_yaku_streight 失败:', type(e).__name__, e)

    # ③ 宣言牌白的危险度 / 名次守门
    print('\n=== ③ 宣言牌（白）守门 ===')
    try:
        dpos, dname, dmax = inst._max_danger_of_tile(bai)
        print('  _max_danger_of_tile → 危险度', dmax, '（', dname or '某家', '）',
              '⇒ ⑥.5(_dmax>=7) 命中：', dmax >= 7)
    except Exception as e:
        print('  _max_danger_of_tile 异常:', type(e).__name__, e)
    try:
        wrk, wpos, wname, wri, wdg = inst._riichi_declare_wait_rank(bai)
        print('  _riichi_declare_wait_rank → rank', wrk, '危险度', wdg,
              '⇒ ⑥.5b(Top1) 命中：', wrk == 0)
    except Exception as e:
        print('  _riichi_declare_wait_rank 异常:', type(e).__name__, e)

    # ⑥ 打出白变成 13 张后（报告链 _build_riichi_lines 的状态）
    #    dtile=None ⇒ ⑥.5/⑥.5b 两道守门全部绕过 ⇒ 直接进 ⑥
    print('\n=== ⑥ 打白后 13 张（报告链）===')
    h13 = list(hand)
    h13.remove(bai)
    print('  13张手牌:', ' '.join(str(t) for t in h13))
    for perm in ([1, 7], [1], []):
        inst._server_operations = {'types': perm}
        try:
            r13 = inst._evaluate_riichi(list(h13), [], False, 0, [])
            print('  perm=%-8s → state=%-18s verdict=%s'
                  % (perm, r13.get('state'), r13.get('verdict')))
            for x in r13.get('reasons', [])[:2]:
                print('        -', x[:100])
        except Exception as e:
            print('  perm=%-8s → 异常 %s %s' % (perm, type(e).__name__, e))
    inst._server_operations = {'types': [1, 7]}

    # ⑦ 报告链整体输出（14 张与 13 张各一份）
    print('\n=== ⑦ _build_riichi_lines 实际报告文本 ===')
    inst._server_operations = {'types': [1, 7]}
    txt14 = inst._build_riichi_lines(list(hand), [], False, 1, [])
    print('  [14张·能立直的那一刻]')
    for l in txt14.splitlines():
        print('   ', l[:120])
    inst._server_operations = {'types': [1, 7]}
    txt13 = inst._build_riichi_lines(list(h13), [], False, 0, [])
    print('  [13张·白已打出后]')
    for l in txt13.splitlines():
        print('   ', l[:120])

    # ⑤ 摸东后的真实手牌是 14 张含 115z；日志里"推荐=白"⇒ 打白。
    #    顺带量一下：打白后到底听几张、荣和有没有役
    h13 = list(hand)
    h13.remove(bai)
    try:
        wts = inst._find_winning_tiles(h13)
        print('\n=== ⑤ 打白后的听牌形 ===')
        print('  待牌:', [str(t) for t in wts])
        from mahjong_analyzer_complete import YakuAnalyzer
        for wt in wts:
            h14 = list(h13) + [wt]
            y_now = YakuAnalyzer.analyze_yaku(
                h14, is_menzen=True, is_richi=False,
                round_wind=1, seat_wind=1, is_sanma=False)
            y_now = inst._strip_false_pinfu(h13, wt, y_now)
            print('    和 %s → 役=%s' % (wt, y_now or '无役'))
    except Exception as e:
        print('  听牌计算异常:', type(e).__name__, e)

    return 0


if __name__ == '__main__':
    sys.exit(main())
