import importlib.util
import inspect
import sys
import types

spec = importlib.util.spec_from_file_location(
    'mlog_guiP', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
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

    def after_cancel(self, aid):
        pass


def fire_obj(already=False):
    o = GUI.__new__(GUI)
    o._auto_play_enabled = True
    o._my_riichi_flag = lambda: False
    o._auto_epoch = 66
    o._auto_injected = {'play': 66} if already else {}
    o._auto_in_replay = lambda: False
    o.majsoul_game_state = None
    o._server_operations = {'types': [1]}
    o._last_can_win = False
    o._zhenting_forbidden = []
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
    o.player_hands = {'east': [MT('sou', 5), MT('man', 7), MT('pin', 3),
                            MT('pin', 4), MT('pin', 6)]}
    o._last_drawn_tile = ''
    o._cn_to_code = lambda cn: {
        '5条': '5s', '7万': '7m', '3筒': '3p'}.get(cn)
    o._tile_cn = lambda c: {'5s': '5条', '7m': '7万',
                            '3p': '3筒'}.get(c, c)
    o._auto_mark_injected = lambda k, op_type=None: o._auto_injected.__setitem__(k, 66)
    o.injected = []
    o.majsoul_interceptor = types.SimpleNamespace(
        request_input_operation=lambda code, moqie=False: o.injected.append(code) or 9001)
    o._my_discard_count = lambda: 0
    o._schedule_auto_play_verify = lambda *a, **k: None
    o._update_work_log = lambda s: None
    o._auto_diag_throttle = lambda *a, **k: None
    return o


o = fire_obj(already=True)
GUI._fire_auto_play(o, '7万', 66)
check('already injected this turn returns early', o.injected == [])

o = fire_obj()
GUI._fire_auto_play(o, '5条', 66)
check('normal path still injects once', o.injected == ['5s'])

o = fire_obj()
o._zhenting_forbidden = ['7m', '5s']
o._last_ranked_discards = [
    {'tile': '7万', 'danger_score': 7, 'opp_danger': {},
     'threat_opp_danger': {}},
    {'tile': '5条', 'danger_score': 10, 'opp_danger': {},
     'threat_opp_danger': {}},
]
o.injected = []
GUI._fire_auto_play(o, '7万', 66)
check('all ranked banned falls back to hand tile', o.injected == ['3p'])

o = fire_obj()
o._last_ranked_discards = [
    {'tile': '7万', 'danger_score': 7, 'opp_danger': {},
     'threat_opp_danger': {}},
    {'tile': '5条', 'danger_score': 10, 'opp_danger': {},
     'threat_opp_danger': {}},
]
o._zhenting_forbidden = ['7m', '5s']
alt = o._pick_legal_discard('7m')
check('fallback picks remaining hand tile', alt == ('3筒', '3p'))

o = fire_obj()
o._last_ranked_discards = [
    {'tile': '7万', 'danger_score': 7, 'opp_danger': {},
     'threat_opp_danger': {}},
    {'tile': '5条', 'danger_score': 10, 'opp_danger': {},
     'threat_opp_danger': {}},
]
o._zhenting_forbidden = ['7m']
alt = o._pick_legal_discard('7m')
check('legal ranked tile still preferred', alt == ('5条', '5s'))

o = fire_obj()
o.player_hands = {'east': []}
o._last_ranked_discards = [
    {'tile': '7万', 'danger_score': 7, 'opp_danger': {},
     'threat_opp_danger': {}},
]
o._zhenting_forbidden = ['7m']
alt = o._pick_legal_discard('7m')
check('empty hand remains None', alt is None)

src = inspect.getsource(GUI._fire_auto_play)
check('fire-time dedup guard wired', "_auto_injected_this_turn('play')" in src)
src2 = inspect.getsource(GUI._pick_legal_discard)
check('legal fallback wired', '_danger_of_result' in src2 and 'r67.25' in src2)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)