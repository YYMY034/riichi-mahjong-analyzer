# -*- coding: utf-8 -*-
"""r56.82 诊断:S1b(门清多对子碰 3m)after 役路为何 dead。

复刻 test_majsoul_sync.py 组 S 的桩,直接看 _open_hand_yaku_routes
在"碰 3m 之后"给出的 routes/potential,判断 对对和 potential 是否
被 *_evaluate_big_yaku_strength* 的正确性口径挡掉。
"""
import os
import sys
import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
if len(sys.argv) > 1:
    SRC = sys.argv[1]
sys.path.insert(0, ROOT)

spec = importlib.util.spec_from_file_location('zsmj_probe', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MahjongTile = mod.MahjongTile


def mk(s, v):
    return MahjongTile(s, v)


class _Var:
    def __init__(self, v='东'):
        self.v = v

    def get(self):
        return self.v


class _TM:
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
    player_wind = '西'

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {'self': 'east', 'next': 'south',
                'opposite': 'west', 'prev': 'north'}


g = GUI.__new__(GUI)
g.turn_manager = _TM()
g.root = None
g.round_wind_var = _Var('南')
g.player_wind_var = _Var('西')
g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
g.player_count = 4
g.is_sanma = False
g.current_dora_indicators = [mk('man', 1)]
g._get_my_abs_seat_num = lambda: 2
g._build_abs_to_relative_seat_map = (
    lambda: {0: 'west', 1: 'north', 2: 'east', 3: 'south'})

H_A = [mk('man', 3), mk('man', 3), mk('pin', 5), mk('pin', 5),
       mk('sou', 7), mk('sou', 7), mk('honor', 1), mk('honor', 1),
       mk('man', 2), mk('man', 4), mk('man', 6), mk('pin', 8), mk('pin', 9)]

r_before = g._open_hand_yaku_routes(H_A, [])
print('[before pon] routes=%s potential=%s dead=%s shanten=%s'
      % (r_before['routes'], r_before.get('potential'),
         r_before['dead'], r_before.get('shanten')))

# 碰 3m:暗手去掉两张 3m,副露加一组 333m
after_hand = list(H_A)
after_hand.remove(mk('man', 3))
after_hand.remove(mk('man', 3))
after_melds = [{'tiles': [mk('man', 3), mk('man', 3), mk('man', 3)],
                'type': 'pon', 'from': 'west'}]
r_after = g._open_hand_yaku_routes(after_hand, after_melds)
print('[after pon 3m] hand=%d tiles' % len(after_hand))
print('  routes=%s' % (r_after['routes'],))
print('  potential=%s' % (r_after.get('potential'),))
print('  dead=%s shanten=%s yakuhai=%s'
      % (r_after['dead'], r_after.get('shanten'), r_after.get('yakuhai')))

# 直接问 big_yaku 强度评估
try:
    bg = g._evaluate_big_yaku_strength(after_hand, after_melds)
    print('[big_yaku] =%r' % (bg,))
except Exception as e:
    print('[big_yaku] 调用失败: %r' % (e,))