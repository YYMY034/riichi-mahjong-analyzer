# -*- coding: utf-8 -*-
"""r56.72 t_rate 修正验证：立直首巡是否还被按 0.38 打折。

背景（源码 `_mc_ron_probability` docstring 记的就是这段）：
  `_mc_state_key()` 含 riichi ⇒ 对方立直让缓存立刻失效；但主线程
  `_mc_get_tables` 返回**旧缓存**，而旧表里 `t_rate` 是立直前口径
  （≈0.38），`is_riichi` 也是 False。修法 = 只按实况立直把 t_rate 覆盖成 1.0，
  `p_ron`（条件待牌份额，与立直无关）保持不动。

四个断言（T1~T4）必须全部有区分度，否则等于没测：
  T1 表说未立直 + 实况立直 ⇒ t_rate 必须按 1.0 算（修复点）
  T2 表说未立直 + 实况未立直 ⇒ 沿用表里的 t_rate（不能把无关场景也改成 1.0）
  T3 表说立直 + 实况立直 ⇒ 沿用 1.0（一致性）
  T4 修复前后比值 == 1/旧 t_rate（数值自洽，不是"看起来变大了"）
  T5 立直场景危险度**不再低于**未立直同牌（修完这个 bug 的最终目的）
"""

import importlib.util
import os
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)

# ⚠️ 源码路径必须可由 argv[1] 覆盖，否则变异测试全部"存活"（假象）：
# 变异体写到 _mut_r5672_M1.py，探针却仍 import 原文件 ⇒ 改坏也没人看。
# r5671 的探针已按此写，本文件首版漏了，实跑 0/6 击杀才发现。
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, '日麻记牌器增强版.py')
spec = importlib.util.spec_from_file_location('zsmj_r5672', SRC)
MOD = importlib.util.module_from_spec(spec)
sys.modules['zsmj_r5672'] = MOD
spec.loader.exec_module(MOD)
MOD.auto_diag = lambda *a, **k: None

GUI = MOD.CompleteMahjongRecordEnhancedGUI
T = MOD.MahjongTile
from wind_analyzer import MahjongTurnManager  # noqa: E402

PASS = FAIL = 0
FAILS = []


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  [PASS] %s' % name)
    else:
        FAIL += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, detail))


def mk(suit, val):
    return T(suit, val)


def make_gui():
    g = GUI.__new__(GUI)
    g.turn_manager = MahjongTurnManager()
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g.player_melds = {}
    g.player_hands = {}
    g.current_dora_indicators = []
    g.is_sanma = False
    g.player_count = 4
    g.riichi_players = set()
    g._riichi_turn = {}
    # 【r57.39】r57.13 起 `_read_opponent_profile` 会读 `_opp_tsumogiri`
    # （手切/摸切标记）。本探针用 `__new__` 造实例、不跑 `__init__`
    # ⇒ 必须手工补，否则 AttributeError 直接炸掉整个探针。
    g._opp_tsumogiri = {}
    g._mc_cache = None
    g._win_tiles_cache = {}
    # ★探针装配必填★ `_riichi_pos_set()` 靠这个把"绝对座位号"(riichi_players
    # 里存的) 换成方位名；不设它 _riichi_pos_set 直接返回空集 ⇒ 画像永远
    # is_riichi=False ⇒ 整个修正点测不到（本人踩过的老坑：先查探针漏设）。
    # 这里沿用 test_majsoul_sync.py 的约定：南=绝对3、我=绝对2。
    g._build_abs_to_relative_seat_map = lambda: {
        0: 'east', 1: 'north', 2: 'west', 3: 'south'}
    g._get_my_abs_seat_num = lambda: 2
    return g


def install_table(g, pos, t_rate, is_riichi, p_ron):
    """直接塞一张缓存表（模拟"建表那一刻"的口径）。"""
    g._mc_cache = {
        'key': ('fake',), 'elapsed': 0.1, 'ts': 0.0,
        'tables': {pos: {'p_ron': p_ron, 'tenpai_rate': 0.9, 'n': 220,
                         'tenpai_n': 200, 'is_riichi': is_riichi,
                         't_rate': t_rate}},
    }


def main():
    print('=' * 66)
    print('r56.72 t_rate 修正 —— 4 条区分性断言')
    print('=' * 66)

    # ---------------- T1：表说未立直 + 实况立直 ----------------
    g = make_gui()
    g.public_discards['south'] = [mk('pin', 1)]
    g.riichi_players = {3}                       # 南 = abs3 立直
    install_table(g, 'south', t_rate=0.38, is_riichi=False,
                  p_ron={('pin', 5): 0.5})
    prof = g._read_opponent_profile('south')
    check('T1a 画像认出他立直了（前置条件）', prof.get('is_riichi') is True,
          'is_riichi=%r' % prof.get('is_riichi'))
    p = g._mc_ron_probability(mk('pin', 5), prof)
    # 修好后应为 0.5 × 1.0 = 0.5；没修则是 0.5 × 0.38 = 0.19
    check('T1b 表未立直 + 实况立直 ⇒ t_rate 按 1.0（修复点）',
          p is not None and abs(p - 0.5) < 1e-9,
          'p=%r（未修为 0.19）' % p)

    # ---------------- T2：表未立直 + 实况未立直 ----------------
    g2 = make_gui()
    g2.public_discards['south'] = [mk('pin', 1)]
    g2.riichi_players = set()                    # 没人立直
    install_table(g2, 'south', t_rate=0.38, is_riichi=False,
                  p_ron={('pin', 5): 0.5})
    prof2 = g2._read_opponent_profile('south')
    p2 = g2._mc_ron_probability(mk('pin', 5), prof2)
    check('T2 表未立直 + 实况未立直 ⇒ 沿用表内 t_rate（不误伤）',
          p2 is not None and abs(p2 - 0.19) < 1e-9,
          'p=%r（应为 0.5×0.38=0.19）' % p2)

    # ---------------- T3：表说立直 + 实况立直 ----------------
    g3 = make_gui()
    g3.public_discards['south'] = [mk('pin', 1)]
    g3.riichi_players = {3}
    install_table(g3, 'south', t_rate=1.0, is_riichi=True,
                  p_ron={('pin', 5): 0.5})
    prof3 = g3._read_opponent_profile('south')
    p3 = g3._mc_ron_probability(mk('pin', 5), prof3)
    check('T3 表说立直 + 实况立直 ⇒ 仍为 1.0（一致）',
          p3 is not None and abs(p3 - 0.5) < 1e-9, 'p=%r' % p3)

    # ---------------- T4：比值自洽 ----------------
    if p and p2:
        ratio = p / p2
        check('T4 修复前后比值 == 1/0.38 = %.3f（数值自洽）' % (1 / 0.38),
              abs(ratio - 1 / 0.38) < 1e-6, 'ratio=%.4f' % ratio)
    else:
        check('T4 修复前后比值自洽', False, 'p/p2 缺失')

    # ---------------- T5：立直者的危险度不再被压低 ----------------
    # 同一张生张、同一牌河，只差"他立直了没有"——修好后立直那条必须更高。
    # ⚠️ fixture 取值纪律：p_ron 必须选**两臂都不撞 0.32 顶**的值。
    #    用 0.5 时：立直 0.5×1.0×1.9=0.95→封顶 0.32→10；
    #               未立直 0.5×0.38×1.9=0.361→封顶 0.32→10 ⇒ 两臂同分，
    #    这不是源码问题而是把区分度做没了（本人首跑就踩这个）。
    #    取 0.10：立直 0.10×1.0×1.9=0.19→6；未立直 0.0722→2 ⇒ 有区分度。
    _P = 0.10
    ga = make_gui()
    ga.public_discards['south'] = [mk('pin', 1)]
    ga.riichi_players = {3}
    install_table(ga, 'south', t_rate=0.38, is_riichi=False,
                  p_ron={('pin', 5): _P})
    da = ga._danger_against(mk('pin', 5),
                            ga._read_opponent_profile('south'))
    gb = make_gui()
    gb.public_discards['south'] = [mk('pin', 1)]
    gb.riichi_players = set()
    install_table(gb, 'south', t_rate=0.38, is_riichi=False,
                  p_ron={('pin', 5): _P})
    db = gb._danger_against(mk('pin', 5),
                            gb._read_opponent_profile('south'))
    check('T5 同一张牌：立直者危险度 > 未立直（bug 修好后应成立）',
          da > db, '立直=%d 未立直=%d' % (da, db))
    check('T5b 立直侧数值 == 6（0.10×1.0×1.9×33=6.27，不撞顶）',
          da == 6, '立直侧=%d' % da)
    check('T5c 未立直侧数值 == 2（0.10×0.38×1.9×33=2.38 ⇒ 旧口径）',
          db == 2, '未立直侧=%d' % db)


    # ---------------- T6：无表 / 空 p_ron 仍返回 None ----------------
    g6 = make_gui()
    g6.public_discards['south'] = [mk('pin', 1)]
    g6.riichi_players = {3}
    g6._mc_cache = None
    check('T6a 无缓存 ⇒ None（回落启发式，不被本修正劫持）',
          g6._mc_ron_probability(
              mk('pin', 5), g6._read_opponent_profile('south')) is None)
    install_table(g6, 'south', t_rate=0.38, is_riichi=False, p_ron={})
    check('T6b p_ron 空 ⇒ None（r54.4 口径不破）',
          g6._mc_ron_probability(
              mk('pin', 5), g6._read_opponent_profile('south')) is None)

    print('\n结果: %d/%d 通过' % (PASS, PASS + FAIL))
    if FAILS:
        print('失败:', FAILS)
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
