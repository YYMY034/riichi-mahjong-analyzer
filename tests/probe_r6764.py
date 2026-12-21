import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6764', SRC)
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


def mk(hand, danger=7, op=4, pai='5m', vt=None):
    o = GUI0.__new__(GUI0)
    o.turn_manager = type('TM', (), {'get_my_position': lambda self: 'east'})()
    o.player_hands = {'east': list(hand)}
    o._evaluate_tile_danger_by_opponent = lambda t: {'south': danger, 'west': 1}
    ev = {'pai': pai}
    if vt:
        ev['type'] = vt
    return o, ev


h4 = [MT('man', 5)] * 4 + [MT('pin', 1), MT('pin', 2)]
h3 = [MT('man', 5)] * 3 + [MT('pin', 1), MT('pin', 2)]

print('[A] 4张暗杠牌 + ako 要打这张 + 危险>=6 ⇒ 强制杠')
o, ev = mk(h4)
r = o._ako_kan_force_on_discard(4, ev)
check('A1 5万x4 + ako 改打 5m + 危7 ⇒ 返回(5万,7)',
      r is not None and r[0] == MT('man', 5) and r[1] == 7, r)

o, ev = mk(h3)
check('A2 只有3张 ⇒ 不触发', o._ako_kan_force_on_discard(4, ev) is None)

o, ev = mk(h4, op=6)
check('A3 加杠窗(type=6) ⇒ 不归这条管', o._ako_kan_force_on_discard(6, ev) is None)

o, ev = mk(h4, vt='ankan')
check('A4 ako 本来就要杠 ⇒ 不触发', o._ako_kan_force_on_discard(4, ev) is None)

o, ev = mk(h4, danger=3)
check('A5 这张只危3（安全）⇒ 不强制，允许安全打', o._ako_kan_force_on_discard(4, ev) is None)

o, ev = mk(h4, pai='7m')
check('A6 ako 打的是别的牌 ⇒ 不触发', o._ako_kan_force_on_discard(4, ev) is None)

o, ev = mk(h4)
o._fold_mode_now = True
check('A7 弃和中 ⇒ 不强制杠', o._ako_kan_force_on_discard(4, ev) is None)

_d = mod.AKO_KAN_FORCE_DANGER
mod.AKO_KAN_FORCE_DANGER = 0
o, ev = mk(h4)
check('A8 env=0 关 ⇒ 不触发', o._ako_kan_force_on_discard(4, ev) is None)
mod.AKO_KAN_FORCE_DANGER = _d

print()
print('[B] 接线')
src = open(SRC, encoding='utf-8').read()
check('B1 闸门被调用', '_ako_kan_force_on_discard(' in src)
check('B2 留痕存在', '杠否决但改打的正是第4张' in src)
check('B3 默认阈值 6', getattr(mod, 'AKO_KAN_FORCE_DANGER', None) == 6)
check('B4 只在暗杠(op_type==4)', 'AKO_KAN_FORCE_DANGER <= 0 or int(op_type) != 4' in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
