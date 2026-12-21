import importlib.util
import inspect
import os
import sys
import types

os.environ['ZSMJ_AKOCHAN'] = '1'

spec = importlib.util.spec_from_file_location(
    'mlog_guiR2', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile

fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, extra)
    if not cond:
        fails.append(name)


class RootStub:
    def __init__(self):
        self.after_calls = []

    def after(self, ms, fn):
        self.after_calls.append((ms, fn))
        return len(self.after_calls)

    def after_cancel(self, aid):
        pass


def cand(tile, danger, sh=2):
    return {'tile': tile, 'danger_score': danger, 'opp_danger': {},
            'threat_opp_danger': {}, 'exact_shanten_after': sh,
            'shanten_after': sh, 'shanten_change': 0, 'new_ukeire': 5}


def take_obj(pending, ask_ans):
    o = GUI.__new__(GUI)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set()
    o._opp_riichi_pos_set = lambda: set()
    o._ako_on = True
    o._ako_pending = pending
    o._ako_kan_verdict = 'unset'
    o._ako_last_event_kind = 'tsumo'
    o._ako_answer = None
    o._ako_timeout_n = 0
    o._fold_mode_now = False
    o._auto_diag_throttle = lambda *a, **k: None
    calls = []

    def ask(ranked=False):
        calls.append(ranked)
        if ranked:
            return ask_ans
        return {'pai': '2p', 'reach': False, 'ranked': None}

    o._ako_ask = ask
    o._ask_calls = calls
    return o


o = take_obj(False, None)
cn = o._ako_take_answer()
check('silent force-ask uses single plain ask', cn == '2筒'
      and o._ask_calls == [False], str(calls := o._ask_calls))

_ranked = [{'moves': [{'type': 'dahai', 'pai': '9p'}], 'score': -13.0}]
o = take_obj(False,
             {'pai': '9p', 'reach': False, 'ranked': _ranked})
cn = o._ako_take_answer()
check('silent force-ask plain ask direct', cn == '2筒'
      and o._ask_calls == [False], str(cn))

o = take_obj(False, None)
o._ako_ask = lambda ranked=False: None
cn = o._ako_take_answer()
check('silent force-ask both fail returns None', cn is None)

o = take_obj(False, None)
_saved = mod.AKO_PENDING_FORCE_ASK
mod.AKO_PENDING_FORCE_ASK = False
try:
    cn = o._ako_take_answer()
finally:
    mod.AKO_PENDING_FORCE_ASK = _saved
check('force flag off keeps silent skip', cn is None)


class KickStub:
    def __init__(self, pm, cand0, hand, ask_pai):
        self._my_riichi_flag = lambda: False
        self._auto_epoch = 100
        self._kick_play_done = None
        self._ako_post_meld_answer = pm
        self._ako_on = True
        self._last_play_candidate = cand0
        self._last_danger_map = None
        self.root = RootStub()
        self.turn_manager = types.SimpleNamespace(
            get_my_position=lambda: 'east')
        self.player_hands = {'east': hand}
        self.fired = []
        self._fire_auto_play = lambda t, e: self.fired.append((t, e))
        self._ako_ask = lambda ranked=False: (
            {'pai': ask_pai, 'reach': False, 'ranked': None}
            if ask_pai else None)


def run_kick(stub):
    GUI._kick_play_after_meld(stub, 3, 100)
    if stub.root.after_calls:
        stub.root.after_calls[-1][1]()
    return stub.fired


hand3 = [MT('sou', 5), MT('man', 3), MT('pin', 3), MT('pin', 4),
         MT('sou', 7)]
cand0 = ('3万', 100, 5, 0.0)

s = KickStub(None, cand0, hand3, '5s')
fired = run_kick(s)
check('postmeld live ask used', fired == [('5条', 100)], str(fired))

s = KickStub(None, cand0, hand3, None)
fired = run_kick(s)
check('postmeld ask fail keeps our candidate', fired == [('3万', 100)],
      str(fired))

s = KickStub({'cn': '5条'}, cand0, hand3, '3m')
fired = run_kick(s)
check('cached postmeld answer unchanged', fired == [('5条', 100)],
      str(fired))

s = KickStub(None, cand0, hand3, '9s')
fired = run_kick(s)
check('postmeld ask tile not in hand falls back', fired == [('3万', 100)],
      str(fired))

check('timeout widened', mod.AKOCHAN_TIMEOUT_S >= 4.0
      and mod.AKOCHAN_WINDOW_S >= 4.5 and mod.AKOCHAN_ASK_MIN_S <= 0.9
      and mod.AKOCHAN_MELD_TIMEOUT_S >= 1.5)

src = inspect.getsource(GUI._ako_take_answer)
check('silent diag wired', '静默无裁决补问' in src)
src2 = inspect.getsource(GUI._kick_play_after_meld)
check('postmeld live ask wired', '补打换问' in src2
      and '_ako_ask(ranked=False)' in src2)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)