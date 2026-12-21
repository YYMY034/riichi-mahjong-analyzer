import importlib.util
import sys
import types

spec = importlib.util.spec_from_file_location(
    'mlog_guiL', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.AKOCHAN_LIVE = True
mod.AKOCHAN_MELD_LIVE = True
GUI = mod.CompleteMahjongRecordEnhancedGUI

fails = []


def check(name, cond):
    print(('PASS' if cond else 'FAIL'), name)
    if not cond:
        fails.append(name)


OPS = {'types': [1, 4], 'operations': [
    {'type': 1}, {'type': 4, 'combination': ['9m', '9m', '9m', '9m']}]}
OPS2 = {'types': [1, 4], 'operations': [
    {'type': 1}, {'type': 4, 'combination': ['3p', '3p', '3p', '3p']}]}


class RootStub:
    def __init__(self):
        self.after_calls = []

    def after(self, ms, fn):
        self.after_calls.append((ms, fn))


def make_obj(ops, riichi_seats={1}, riichi_pos={'south'}):
    o = GUI.__new__(GUI)
    o.is_sanma = False
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set(riichi_seats)
    o._opp_riichi_pos_set = lambda: set(riichi_pos)
    o._ako_take_answer = lambda: '9m'
    o._ako_answer = {}
    o._ako_consume_answer = lambda: {'type': 'dahai', 'pai': '9m'}
    o._fold_mode_now = False
    o._auto_play_enabled = True
    o._auto_epoch = 100
    o._server_operations = ops
    o._server_operations_ts = 1000.0
    o._auto_in_replay = lambda: False
    o._auto_injected_this_turn = lambda k: False
    o._auto_play_last = None
    o._gang_land_fail_n = 0
    o._gang_retry_done = set()
    o._ako_gang_vetoed = None
    o._op_signature = lambda op: 'sig-' + str(sorted(
        (x.get('type'), tuple(x.get('combination') or []))
        for x in (op.get('operations') or [])))
    o._my_riichi_flag = lambda: False
    o._last_can_win = False
    o._kyuushu_verdict = None
    o._auto_riichi_pending_epoch = None
    o._meld_failed_epoch = None
    o.player_hands = {'E': ['t'] * 14}
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'E')
    o._auto_diag_throttle = lambda *a, **k: None
    o._auto_no_schedule_log = lambda *a, **k: None
    o.root = RootStub()
    fired = {}
    o._fire_auto_play = lambda tile, e=None, *a, **k: fired.setdefault(
        'play', (tile, e))
    o._fire_auto_meld = lambda t, txt, e=None, p=None, s=None: fired.setdefault(
        'meld', (t, e))
    o._schedule_gang_fallback = lambda tile, e: fired.setdefault(
        'fuse', (tile, e))
    o._fired = fired
    return o


o = make_obj(OPS)
GUI._maybe_auto_gang_my_turn(o, 4)
check('gang veto stores op signature',
      o._ako_gang_vetoed == o._op_signature(OPS))
check('veto arms no meld', 'meld' not in o._fired)

o._auto_epoch = 105
GUI._maybe_auto_play(o, '1m')
check('epoch bump does not break veto flag',
      o._fired.get('play') == ('1m', 105) or len(o.root.after_calls) == 1)
if o._fired.get('play') is None and o.root.after_calls:
    o.root.after_calls[-1][1]()
check('play scheduled despite epoch bump',
      o._fired.get('play') == ('1m', 105) and 'fuse' not in o._fired)

o2 = make_obj(OPS)
GUI._maybe_auto_play(o2, '1m')
check('no veto yields to kan (fuse armed)',
      o2._fired.get('fuse') == ('1m', 100) and 'play' not in o2._fired)

o3 = make_obj(OPS)
GUI._maybe_auto_gang_my_turn(o3, 4)
o3._server_operations = OPS2
GUI._maybe_auto_play(o3, '1m')
check('new ops window re-enables yield',
      o3._fired.get('fuse') == ('1m', 100) and 'play' not in o3._fired)

o4 = make_obj(OPS)
GUI._maybe_auto_gang_my_turn(o4, 4)
GUI._fire_gang_fallback(o4, '1m', 100)
check('fuse honours signature veto', o4._fired.get('play') == ('1m', 100))

o5 = make_obj(OPS)
GUI._fire_gang_fallback(o5, '1m', 100)
check('fuse without veto keeps retry path',
      'play' not in o5._fired and len(o5.root.after_calls) == 1)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)
