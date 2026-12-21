"""【r56.81 诊断】候选评分分项快照 —— 定位"白为何夺冠 / 1筒为何不进候选"

复用 test_all_scenarios.py 的 mock 脚手架，跑真实 _smart_discard_analysis_core，
在 _apply_danger_guard 入口处快照 results（此时已按 total_score 升序排好）。

用法：
    python dbg_r5681_cand_dump.py [源码路径] [场景名]

纪律：源码路径支持 argv[1]；导入后立刻隔离 auto_diag / _update_work_log。
"""

import importlib.util
import os
import sys
import tkinter as tk
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
SCENE = sys.argv[2] if len(sys.argv) > 2 else 's1'

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_dbg_r5681c', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_dbg_r5681c'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None

G = CUR.CompleteMahjongRecordEnhancedGUI
g = G.__new__(G)


class MockTurnManager:
    def __init__(self):
        self.wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        self.player_wind = '东'

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {'self': 'east', 'next': 'south', 'opposite': 'west', 'prev': 'north'}


from mahjong_analyzer_complete import MahjongTile as MT

_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}


def parse(s):
    out = []
    for tok in s.split():
        out += [MT(_SUIT[tok[-1]], int(c)) for c in tok[:-1]]
    return out


def setup_inst(hand, melds, dora=()):
    g.turn_manager = MockTurnManager()
    g.root = tk.Tk()
    g.root.withdraw()
    g.player_hands = {'east': hand, 'south': [], 'west': [], 'north': []}
    g.player_melds = {'east': melds, 'south': [], 'west': [], 'north': []}
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g.round_wind_var = tk.StringVar(value='东')
    g.player_wind_var = tk.StringVar(value='东')
    g.is_dealer_var = tk.BooleanVar(value=False)
    g.current_dora_indicators = list(dora)
    g.is_sanma = False
    g.mini_overlay = None
    g.riichi_players = set()
    g._is_my_turn = True
    g._analysis_thread = None
    g._last_hand_snapshot = None
    g._analysis_loading_active = False
    g.tiles_left = 60
    g.north_tiles_drawn = {0: 0, 1: 0, 2: 0, 3: 0}

    def _sync_after(ms, func=None, *args):
        if func is not None:
            try:
                func(*args)
            except Exception:
                pass
            return 0
        return None

    g.root.after = _sync_after
    g._stop_analysis_loading = lambda: None
    g._update_work_log = lambda msg: None
    g._stop_meld_flash = lambda: None
    g._start_mini_meld_flash = lambda *a, **kw: None
    g.analysis_text = tk.Text(g.root)
    g.rec_text = tk.Text(g.root)
    g.rec_highlight_lbl = tk.Label(g.root)
    g.work_log_text = tk.StringVar()

    # 快照 results
    snap = {}
    orig = g._apply_danger_guard

    def _wrap(results, *a, **kw):
        snap['rows'] = [dict(r) for r in results]
        return orig(results, *a, **kw)

    g._apply_danger_guard = _wrap
    return snap


def dump(title, snap):
    rows = snap.get('rows') or []
    print('=' * 78)
    print(' ' + title)
    print('=' * 78)
    if not rows:
        print('  [无候选]')
        return
    rows = sorted(rows, key=lambda r: r['total_score'])
    hdr = (f"{'牌':<6}{'total':>8}{'dSh':>5}{'yaku':>6}{'big':>6}"
           f"{'han':>6}{'type':>6}{'float':>7}{'safe':>6}{'danger':>7}")
    print(hdr)
    for r in rows:
        print(f"{str(r['tile']):<6}{r['total_score']:>8.2f}"
              f"{r.get('shanten_change', 0):>5}"
              f"{r.get('yaku_impact', 0):>6}"
              f"{r.get('big_yaku', 0):>6.1f}"
              f"{r.get('han_est', 0):>6.2f}"
              f"{r.get('type_value', 0):>6}"
              f"{r.get('float_value', 0):>7}"
              f"{r.get('safety_score', 0):>6}"
              f"{r.get('danger_score', 0):>7}")
    print()
    top = rows[0]
    print(f"  Top1 = {top['tile']}  score={top['total_score']:.2f}")
    print(f"    big_yaku_routes = {top.get('big_yaku_routes')}")
    print(f"    han_parts       = {top.get('han_parts')}")
    print(f"    reasons:")
    for x in (top.get('reasons') or [])[:8]:
        print(f"      - {x}")
    print()


if SCENE == 's1':
    # 12345s 555z（3 白）+ 副露 123m / 456m
    hand = parse('12345s') + [MT('honor', 5)] * 3
    melds = [{'tiles': parse('123m'), 'type': 'chi', 'is_ankan': False},
             {'tiles': parse('456m'), 'type': 'chi', 'is_ankan': False}]
    snap = setup_inst(hand, melds)
    g._smart_discard_analysis_core()
    dump('场景1: 暗手 12345s 555z + 副露 123m/456m（3 白）', snap)
else:
    # 真实手牌（回放 23:25:12）：11 张 1112234p 6688s + 大明杠 2222s
    # 之前误写成 111234p（少一张 2p，只有 10 张 / 10%3=1 非法态）
    hand = parse('1112234p') + parse('6688s')
    melds = [{'tiles': parse('2222s'), 'type': 'kan', 'is_ankan': False}]
    snap = setup_inst(hand, melds)
    g._smart_discard_analysis_core()
    dump('场景2: 暗手 1112234p 6688s + 杠 2222s（真实 11 张 / 3 张 1 筒）', snap)
