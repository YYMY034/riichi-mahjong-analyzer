import importlib.util
import sys
import types

spec = importlib.util.spec_from_file_location(
    'mlog_gui2', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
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


class RootStub:
    def __init__(self):
        self.after_calls = []

    def after(self, ms, fn):
        self.after_calls.append((ms, fn))


def make_obj(epoch=5, ops=(1, 6), verdict=None, hand_n=14):
    o = GUI.__new__(GUI)
    o.root = RootStub()
    o._auto_play_enabled = True
    o._auto_epoch = epoch
    o._server_operations = {'types': list(ops)}
    o._server_operations_ts = 1000.0
    o._fold_mode_now = False
    o._auto_in_replay = lambda: False
    o._auto_injected_this_turn = lambda k: False
    o._auto_play_last = None
    o._gang_land_fail_n = 0
    o._gang_retry_done = set()
    o._ako_consume_answer = lambda: verdict
    o._ako_gang_vetoed = None
    o._op_signature = GUI._op_signature
    o._my_riichi_flag = lambda: False
    o._last_can_win = False
    o._kyuushu_verdict = None
    o._auto_riichi_pending_epoch = None
    o._meld_failed_epoch = None
    o.player_hands = {'E': ['t'] * hand_n}
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'E')
    o._auto_diag_throttle = lambda *a, **k: None
    o._auto_no_schedule_log = lambda *a, **k: None
    fired = {}
    o._fire_auto_play = lambda tile, e=None, *a, **k: fired.setdefault(
        'play', (tile, e))
    o._fire_auto_meld = lambda t, txt, e=None, p=None, s=None: fired.setdefault(
        'meld', (t, e))
    o._schedule_gang_fallback = lambda tile, e: fired.setdefault(
        'fuse', (tile, e))
    gang_calls = []
    o._maybe_auto_gang_my_turn = lambda t: gang_calls.append(t)
    o._gang_calls = gang_calls
    o._fired = fired
    return o


verdict_dahai = {'type': 'dahai', 'pai': '1s'}
verdict_kakan = {'type': 'kakan', 'pai': '6p'}

o = make_obj(epoch=5, ops=(1, 6), verdict=verdict_dahai)
GUI._maybe_auto_gang_my_turn(o, 6)
check('gang gate dahai veto sets epoch flag', o._ako_gang_vetoed is not None)
check('gang gate dahai veto schedules nothing',
      'meld' not in o._fired and not o.root.after_calls)

o = make_obj(epoch=5, ops=(1, 6), verdict=verdict_kakan)
GUI._maybe_auto_gang_my_turn(o, 6)
check('gang gate kakan match no veto flag', o._ako_gang_vetoed is None)
check('gang gate kakan match arms meld fire', len(o.root.after_calls) == 1)
o.root.after_calls[0][1]()
check('gang gate meld fired type 6', o._fired.get('meld') == (6, 5))

o = make_obj(epoch=5, ops=(1, 4), verdict=verdict_kakan)
GUI._maybe_auto_gang_my_turn(o, 4)
check('gang gate kakan without perm sets flag', o._ako_gang_vetoed is not None)
check('gang gate kakan without perm schedules nothing',
      'meld' not in o._fired and not o.root.after_calls)

o = make_obj(epoch=5, ops=(1, 6), verdict=None)
GUI._maybe_auto_gang_my_turn(o, 6)
check('gang gate timeout keeps old schedule path',
      o._ako_gang_vetoed is None and len(o.root.after_calls) == 1)
o.root.after_calls[0][1]()
check('gang gate timeout fires meld', o._fired.get('meld') == (6, 5))

o = make_obj(epoch=5, ops=(1, 6), verdict=verdict_dahai)
o._ako_gang_vetoed = GUI._op_signature(o._server_operations)
GUI._maybe_auto_play(o, '1s')
check('play gate vetoed epoch schedules play',
      o._fired.get('play') == ('1s', 5) or len(o.root.after_calls) == 1)
if o.root.after_calls and o._fired.get('play') is None:
    o.root.after_calls[-1][1]()
check('play gate vetoed epoch fires play not fuse',
      o._fired.get('play') == ('1s', 5) and 'fuse' not in o._fired)

o = make_obj(epoch=5, ops=(1, 6), verdict=verdict_dahai)
GUI._maybe_auto_play(o, '1s')
check('play gate no flag yields to kan', o._fired.get('fuse') == ('1s', 5))
check('play gate no flag schedules no play',
      'play' not in o._fired and not o.root.after_calls)

o = make_obj(epoch=5, ops=(1, 6), verdict=verdict_dahai)
o._ako_gang_vetoed = GUI._op_signature(o._server_operations)
GUI._fire_gang_fallback(o, '1s', 5)
check('fuse vetoed epoch fires play directly',
      o._fired.get('play') == ('1s', 5))
check('fuse vetoed epoch no kan retry', not o._gang_calls)

o = make_obj(epoch=5, ops=(1, 6), verdict=verdict_dahai)
GUI._fire_gang_fallback(o, '1s', 5)
check('fuse no flag arms kan retry (old path)',
      'play' not in o._fired and len(o.root.after_calls) == 1)
o.root.after_calls[0][1]()
check('fuse retry calls gang gate', o._gang_calls == [6])

o = make_obj(epoch=5, ops=(1, 6, 8), verdict=verdict_dahai)
o._ako_gang_vetoed = GUI._op_signature(o._server_operations)
GUI._fire_gang_fallback(o, '1s', 5)
check('fuse vetoed but tsumo perm keeps win guard',
      'play' not in o._fired)

o = make_obj(epoch=5, ops=(1, 6), verdict=verdict_dahai, hand_n=13)
o._ako_gang_vetoed = GUI._op_signature(o._server_operations)
GUI._fire_gang_fallback(o, '1s', 5)
check('fuse vetoed but hand size guard holds', 'play' not in o._fired)

o = make_obj(epoch=7, ops=(1, 6), verdict=verdict_dahai)
o._ako_gang_vetoed = GUI._op_signature({'types': [1, 4]})
GUI._fire_gang_fallback(o, '1s', 7)
check('fuse stale veto flag ignored on new window',
      'play' not in o._fired and len(o.root.after_calls) == 1)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)
