import importlib.util
import os
import sys
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6750', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))
MT = mod.MahjongTile


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


def mk(dangers):
    o = GUI0.__new__(GUI0)
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
    o.player_hands = {'east': [
        MT('pin', 7), MT('pin', 6), MT('pin', 8),
        MT('man', 9), MT('man', 8),
        MT('honor', 4), MT('sou', 3), MT('honor', 4),
        MT('man', 5), MT('honor', 4), MT('man', 5),
        MT('sou', 4), MT('sou', 2), MT('pin', 9),
    ]}
    o.player_melds = {'east': []}
    o._evaluate_tile_danger_by_opponent = lambda t: {
        'north': int(dangers.get(str(t), 0))}
    return o


print('[A] 同听换安全宣言牌（12-12 19:44 实牌）')
o = mk({'6筒': 7, '9筒': 2})
bd = MT('pin', 6)
res = o._riichi_safer_decl_tile(bd)
check('A1 6筒(危7) / 9筒(危2) 同一听 ⇒ 换 9筒',
      str(res) == '9筒', str(res))
check('A2 换牌留痕', any('宣言牌换安全' in m for t, m in diags), diags[-2:])

o = mk({'6筒': 7, '9筒': 2})
res = o._riichi_safer_decl_tile(MT('pin', 9))
check('A3 已经是 9筒(危2) ⇒ 不动', str(res) == '9筒', str(res))

o = mk({'6筒': 7, '9筒': 3})
res = o._riichi_safer_decl_tile(MT('pin', 6))
check('A4 替代牌危3 ⇒ 不换（要求 <=2）', str(res) == '6筒', str(res))

o = mk({'6筒': 5, '9筒': 0})
res = o._riichi_safer_decl_tile(MT('pin', 6))
check('A5 原宣言牌危5（<6）⇒ 不折腾', str(res) == '6筒', str(res))

o = mk({'6筒': 9, '9筒': 2})
res = o._riichi_safer_decl_tile(MT('pin', 6))
check('A6 原宣言牌危9 ⇒ 换 9筒', str(res) == '9筒', str(res))

print()
print('[B] 接线')
src = open(SRC, encoding='utf-8').read()
check('B1 立直链在 best_discard 之后调用',
      "bd = self._riichi_safer_decl_tile(bd)" in src)
check('B2 只在同听时换（waits 集合相等）',
      "if _waits(_t) != _wbd:" in src)
check('B3 安全线 <=2、原牌 >=6',
      "_dbd < 6" in src and "_best_d <= 2" in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')