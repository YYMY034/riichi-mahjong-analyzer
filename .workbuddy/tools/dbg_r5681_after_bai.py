"""【r56.81 探针】打完 1 张白后，55z 是否还被当"有役"

用法：python dbg_r5681_after_bai.py [源码路径]
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))
spec = importlib.util.spec_from_file_location('mj_dbg_ab', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_dbg_ab'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
MT = CUR.MahjongTile


class MockTM:
    def __init__(self):
        self.wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        self.player_wind = '东'
    def get_my_position(self):
        return 'east'
    def get_relative_positions(self):
        return {}
    def get_current_player(self):
        return 'east'


import tkinter as tk
g = CUR.CompleteMahjongRecordEnhancedGUI.__new__(CUR.CompleteMahjongRecordEnhancedGUI)
g.root = tk.Tk(); g.root.withdraw()
g.turn_manager = MockTM()
g.round_wind_var = tk.StringVar(value='东')
g.player_wind_var = tk.StringVar(value='东')
g.is_dealer_var = tk.BooleanVar(value=False)
g.player_hands = {}
g.player_melds = {}
g.public_discards = []
g.current_dora_indicators = []
g.tiles_left = 60


def parse2(s):
    """'12345s 555z' -> 各字符一张（'555z' = 3 张白）"""
    SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
    out = []
    for grp in s.split():
        su = SUIT[grp[-1]]
        for ch in grp[:-1]:
            out.append(MT(su, int(ch)))
    return out


hidden = parse2('12345s 555z')
melds = [
    {'type': 'chi', 'tiles': [MT('man', 1), MT('man', 2), MT('man', 3)]},
    {'type': 'chi', 'tiles': [MT('man', 4), MT('man', 5), MT('man', 6)]},
]
known = {}
BAI = MT('honor', 5)

print('=' * 74)
print(' 打白前后：役路 / reach / 守护分')
print('=' * 74)

after = list(hidden)
after.remove(BAI)

for label, h in (('打前(555z 3张)', list(hidden)), ('打后(55z 2张)', after)):
    r = g._open_hand_yaku_routes(h, melds, known_used=known)
    reach = g._yaku_reach(h, melds, known_used=known)
    print(f'\n【{label}】 张数={len(h)}')
    print(f"  routes   = {r.get('routes')}")
    print(f"  potential= {r.get('potential')}")
    print(f"  dead     = {r.get('dead')}  shanten={r.get('shanten')}")
    print(f"  reach    = {reach}")

rb = g._yaku_reach(hidden, melds, known_used=known)
ra = g._yaku_reach(after, melds, known_used=known)
print('\n' + '=' * 74)
print(' 评分通道实算')
print('=' * 74)
print(f'  reach before={rb}  after={ra}')
print(f'  _yaku_reach_delta_term = {g._yaku_reach_delta_term(rb, ra)}')
