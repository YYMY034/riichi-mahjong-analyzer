import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6758', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


def mk():
    o = GUI0.__new__(GUI0)
    o.public_discards = {'east': [], 'west': [], 'north': []}
    o.turn_manager = type('TM', (), {
        'get_my_position': lambda self: 'south'})()
    o._last_public_discard = None
    o._build_known_counter = lambda: {}
    o._read_opponent_profile = lambda pos: pos
    o._danger_against = lambda tile, prof, ct: 5
    return o


print('[A] 最近公开舍牌的记录/失效')
o = mk()
o._note_public_discard('honor', 1, False)
check('A1 对手打出东 ⇒ 记录最近舍牌',
      o._last_public_discard is not None
      and o._last_public_discard[:2] == ('honor', 1), o._last_public_discard)
o._note_public_discard('pin', 3, True)
check('A2 自己出牌 ⇒ 不记录（下次对手摸牌后旧牌不保证安全）',
      o._last_public_discard is None)
o._note_public_discard('honor', 1, False)
o._invalidate_public_discard()
check('A3 对手摸牌/副露/杠/新局 ⇒ 失效',
      o._last_public_discard is None)

print()
print('[B] 危险度钳制：上家刚打出且无人荣和 ⇒ 全桌 0')
o = mk()
o._last_public_discard = ('honor', 1, 0)
d = o._evaluate_tile_danger_by_opponent(MT('honor', 1))
check('B1 东 = 最近舍牌 ⇒ 三家全 0', d == {'east': 0, 'west': 0, 'north': 0}, d)

d = o._evaluate_tile_danger_by_opponent(MT('pin', 3))
check('B2 3筒不是最近舍牌 ⇒ 走原模型（5）',
      d == {'east': 5, 'west': 5, 'north': 5}, d)

o._invalidate_public_discard()
d = o._evaluate_tile_danger_by_opponent(MT('honor', 1))
check('B3 失效后东恢复原模型（5）',
      d == {'east': 5, 'west': 5, 'north': 5}, d)

o = mk()
o._note_public_discard('honor', 1, True)
d = o._evaluate_tile_danger_by_opponent(MT('honor', 1))
check('B4 自己刚打出的牌不算（可能被对手摸牌后利用）',
      d == {'east': 5, 'west': 5, 'north': 5}, d)

print()
print('[C] 接线')
src = open(SRC, encoding='utf-8').read()
check('C1 出牌处理器记录最近舍牌',
      'self._note_public_discard(suit, value, is_my_discard)' in src)
check('C2 对手摸牌失效', "if not tile_val_deal:\n                self._invalidate_public_discard()" in src)
check('C3 副露/杠/新局失效',
      "elif msg_type == 'meld':\n            self._invalidate_public_discard()" in src
      and "elif msg_type == 'gang':\n            self._invalidate_public_discard()" in src
      and "elif msg_type == 'new_round':\n            self._invalidate_public_discard()" in src)
check('C4 钳制在 _evaluate_tile_danger_by_opponent 入口',
      "_lpd = getattr(self, '_last_public_discard', None)" in src
      and src.find('_lpd = getattr(self, \'_last_public_discard\'') < src.find(
          'def _absorb_dealer_seat'))
check('C5 初始化字段存在', 'self._last_public_discard = None' in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
