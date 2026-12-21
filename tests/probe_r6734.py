import inspect
import importlib.util
import os
import sys
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6734', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
_MT = mod.MahjongTile


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


class IC(object):
    def __init__(self):
        self.calls = []

    def request_input_operation(self, code, moqie=False, reach=False):
        self.calls.append((code, moqie, reach))
        return 901


def mk(hand, drawn_name='', drawn_code='', op_types=(1,), tile_cn='5条'):
    hand = list(hand)
    while len(hand) % 3 != 2:
        hand.append(_MT('honor', 5))
    o = GUI0.__new__(GUI0)
    o._auto_play_enabled = True
    o._my_riichi_flag = lambda: False
    o._auto_riichi_pending_epoch = None
    o._auto_epoch = 11
    o._auto_in_replay = lambda: False
    o._auto_injected_this_turn = lambda kind: False
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
    o.player_hands = {'east': hand}
    o._server_operations = {'types': list(op_types)}
    o._last_can_win = False
    o._zhenting_forbidden = []
    o.majsoul_interceptor = IC()
    o._auto_mark_injected = lambda *a, **k: None
    o._my_recent_discards = []
    o._my_discard_count = lambda: 0
    o._schedule_auto_play_verify = lambda *a, **k: None
    o._last_drawn_tile = drawn_name
    o._last_drawn_code = drawn_code
    logs = []
    o._update_work_log = lambda m, *a, **k: logs.append(str(m))
    o.logs = logs
    return o


def plain5_sou():
    return _MT('sou', 5, is_red=False)


def red5_sou():
    return _MT('sou', 5, is_red=True)


print('[A] _discard_is_drawn_copy 身份判定')
def _mk_helper(drawn_code, hand_tiles):
    o = GUI0.__new__(GUI0)
    o._last_drawn_code = drawn_code
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
    o.player_hands = {'east': hand_tiles}
    return o

def _disc(drawn_code, hand_tiles, code):
    o = _mk_helper(drawn_code, hand_tiles)
    return o._discard_is_drawn_copy(code)

_plain = _MT('sou', 5, is_red=False)
_red = _MT('sou', 5, is_red=True)
check('A1 刚摸赤5、普通5在手、打普通5 ⇒ 不是摸切',
      _disc('0s', [_plain, _red], '5s') is False, _disc('0s', [_plain, _red], '5s'))
check('A2 刚摸赤5、普通5在手、打赤5 ⇒ 是摸切（物理上就是刚摸的那张）',
      _disc('0s', [_plain, _red], '0s') is True, _disc('0s', [_plain, _red], '0s'))
check('A3 只有赤5（刚摸）、打赤5 ⇒ 是摸切',
      _disc('0s', [_red], '0s') is True, _disc('0s', [_red], '0s'))
check('A4 刚摸普通5、手里另有赤5、打普通5 ⇒ 是摸切',
      _disc('5s', [_plain, _red], '5s') is True, _disc('5s', [_plain, _red], '5s'))
check('A5 刚摸普通5、打赤5（同形不同张）⇒ 归一化同形视为摸切',
      _disc('5s', [_plain, _red], '0s') is True, _disc('5s', [_plain, _red], '0s'))
check('A6 刚摸3条、打5条 ⇒ 不是摸切',
      _disc('3s', [_plain, _MT('sou', 3)], '5s') is False, _disc('3s', [_plain, _MT('sou', 3)], '5s'))
print()
print('[B] 真 _fire_auto_play：普通5在手、刚摸赤5、推荐打5条')
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))

hand = [_MT('man', 5), _MT('sou', 5, is_red=False), _MT('sou', 7), _MT('sou', 5, is_red=True)]
o = mk(hand, drawn_name='5条', drawn_code='0s')
diags.clear()
o._fire_auto_play('5条', epoch=11)
print(' interceptor calls:', o.majsoul_interceptor.calls)
print(' diags:', [d for d in diags if '注入出牌' in d[1] or '赤宝保值' in d[1]])
check('B1 普通5在手 ⇒ wire=5s 且 moqie=False（核心场景）',
      o.majsoul_interceptor.calls == [('5s', False, False)], o.majsoul_interceptor.calls)

print()
print('[C] 真 _fire_auto_play：只有赤5（刚摸）')
hand2 = [_MT('man', 5), _MT('sou', 7), _MT('sou', 5, is_red=True)]
o = mk(hand2, drawn_name='5条', drawn_code='0s')
o._fire_auto_play('5条', epoch=11)
check('C1 只有赤5（刚摸）、推荐打5 ⇒ moqie=True（wire 按手牌真实形态）',
      len(o.majsoul_interceptor.calls) == 1
      and o.majsoul_interceptor.calls[0][1] is True
      and o.majsoul_interceptor.calls[0][2] is False, o.majsoul_interceptor.calls)

print()
print('[D] 真 _fire_auto_play：刚摸普通5、手里另有赤5')
hand3 = [_MT('sou', 5, is_red=True), _MT('sou', 7), _MT('sou', 5, is_red=False)]
o = mk(hand3, drawn_name='5条', drawn_code='5s')
o._fire_auto_play('5条', epoch=11)
check('D1 刚摸普通5 ⇒ wire=5s 且 moqie=True（推荐打的就是刚摸的普通张）',
      o.majsoul_interceptor.calls == [('5s', True, False)], o.majsoul_interceptor.calls)

print()
print('[E] 普通牌不受影响')
o = mk([_MT('sou', 7)], drawn_name='7条', drawn_code='7s')
o._fire_auto_play('7条', epoch=11)
check('E1 非5摸切照常', o.majsoul_interceptor.calls == [('7s', True, False)], o.majsoul_interceptor.calls)
o = mk([_MT('sou', 7), _MT('sou', 3)], drawn_name='7条', drawn_code='7s')
o._fire_auto_play('3条', epoch=11)
check('E2 非摸切手切照常', o.majsoul_interceptor.calls == [('3s', False, False)], o.majsoul_interceptor.calls)

print()
print('[F] 接线检查')
fire_src = inspect.getsource(GUI0._fire_auto_play)
check('F1 _fire_auto_play 用物理判定（不再拿中文名比对）',
      '_discard_is_drawn_copy(code)' in fire_src and "_last_drawn_tile" not in fire_src.split('_discard_is_drawn_copy(code)')[0][-400:] if '_discard_is_drawn_copy(code)' in fire_src else False)
src_all = open(SRC, encoding='utf-8').read()
check('F2 drawn_code 三个重置点 + 摸牌点写入齐全',
      src_all.count("self._last_drawn_code = ''") >= 3 and "self._last_drawn_code = str(tile_val_deal" in src_all,
      src_all.count("self._last_drawn_code = ''"))
check('F3 本次修复文件含 helper 定义', hasattr(GUI0, '_discard_is_drawn_copy'))

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')