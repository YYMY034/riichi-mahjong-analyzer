"""Q2 诊断：20:04:07 局为何留东南北中 —— 候选评分分项快照

回放 mahjong_session_20261025_220537 20:05:22 的 14 张态：
  235m 78p 55678s 东南北中（自风=西 场风=东 庄家=否）
程序实际打 7筒，保留 4 张字牌。快照 _apply_danger_guard 入口的 results。

纪律：argv[1] 源码路径；导入后隔离 auto_diag；cls.__new__(cls)；Tk 后再建 StringVar。
"""

import importlib.util
import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_dbg_q2', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_dbg_q2'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None

G = CUR.CompleteMahjongRecordEnhancedGUI
g = G.__new__(G)


class MockTurnManager:
    def __init__(self):
        # 自风=西：my_seat=3, dealer=1 → winds[(3-1)%4]=西
        self.wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        self.player_wind = '西'

    def get_my_position(self):
        return 'west'

    def get_relative_positions(self):
        return {'self': 'west', 'next': 'north', 'opposite': 'east', 'prev': 'south'}


from mahjong_analyzer_complete import MahjongTile as MT

_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}


def parse(s):
    out = []
    for tok in s.split():
        out += [MT(_SUIT[tok[-1]], int(c)) for c in tok[:-1]]
    return out


def setup_inst(hand, melds, dora=(), discards=None):
    g.turn_manager = MockTurnManager()
    g.root = tk.Tk()
    g.root.withdraw()
    g.player_hands = {'east': [], 'south': [], 'west': hand, 'north': []}
    g.player_melds = {'east': [], 'south': [], 'west': melds, 'north': []}
    g.public_discards = discards or {'east': [], 'south': [], 'west': [], 'north': []}
    g.round_wind_var = tk.StringVar(value='东')   # 场风=东
    g.player_wind_var = tk.StringVar(value='西')  # 自风=西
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
    # 清掉上一局可能残留的九种九牌状态（模拟新局 reset 已执行）
    g._kyuushu_available = False
    g._kyuushu_seen = False
    g._kyuushu_stamp = 0.0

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

    snap = {}
    orig = g._apply_danger_guard

    def _wrap(results, *a, **kw):
        snap['rows'] = [dict(r) for r in results]
        return orig(results, *a, **kw)

    g._apply_danger_guard = _wrap
    return snap


def dump(title, snap):
    rows = snap.get('rows') or []
    print('=' * 92)
    print(' ' + title)
    print('=' * 92)
    if not rows:
        print('  [无候选]')
        return
    rows = sorted(rows, key=lambda r: r['total_score'])
    hdr = (f"{'牌':<7}{'total':>8}{'dSh':>5}{'uke%':>7}{'yaku':>6}{'big':>6}"
           f"{'han':>6}{'type':>6}{'float':>7}{'safe':>6}{'dgr':>5}{'kokΔ':>6}")
    print(hdr)
    for r in rows:
        print(f"{str(r['tile']):<7}{r['total_score']:>8.2f}"
              f"{r.get('shanten_change', 0):>5}"
              f"{r.get('ukeire_loss_rate', 0):>7.2f}"
              f"{r.get('yaku_impact', 0):>6}"
              f"{r.get('big_yaku', 0):>6.1f}"
              f"{r.get('han_est', 0):>6.2f}"
              f"{r.get('type_value', 0):>6}"
              f"{r.get('float_value', 0):>7}"
              f"{r.get('safety_score', 0):>6}"
              f"{r.get('danger_score', 0):>5}"
              f"{r.get('kok_delta', 0):>6}")
    print()
    top = rows[0]
    print(f"  Top1 = {top['tile']}  score={top['total_score']:.2f}")
    print(f"    reasons:")
    for x in (top.get('reasons') or [])[:8]:
        print(f"      - {x}")
    print()


# 20:05:22 的 14 张态：235m 78p 55678s 东南北中（自风西/场风东）
hand = parse('235m') + parse('78p') + parse('55678s') + parse('1247z')
snap = setup_inst(hand, [])
g._smart_discard_analysis_core()
dump('20:05:22 态: 235m 78p 55678s 东南北中（自风=西 场风=东，程序实际打7筒）', snap)

# 20:05:33 的 14 张态（摸进2万后）：235m 8p 55678s 东南北中 → 实际打8筒
hand2 = parse('235m') + parse('8p') + parse('55678s') + parse('1247z')
snap2 = setup_inst(hand2, [])
g._smart_discard_analysis_core()
dump('20:05:33 态: 235m 8p 55678s 东南北中（实际打8筒）', snap2)

# 20:04:22 的 14 张态（摸进3万后）：23589m 078p 5678s 东南 → 实际打9万
# 078p: 0=赤5筒
hand3 = ([MT('man', 2), MT('man', 3), MT('man', 5), MT('man', 8), MT('man', 9)]
         + [MT('pin', 5), MT('pin', 7), MT('pin', 8)]
         + parse('5678s') + [MT('honor', 1), MT('honor', 2)])
snap3 = setup_inst(hand3, [])
g._smart_discard_analysis_core()
dump('20:04:22 态: 23589m 赤5 78p 5678s 东南（实际打9万）', snap3)
