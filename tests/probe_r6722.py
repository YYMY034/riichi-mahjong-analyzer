import importlib.util
import inspect
import sys

spec = importlib.util.spec_from_file_location(
    'mlog_guiM', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI

fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, extra)
    if not cond:
        fails.append(name)


dead = [{'shanten_change': 0, 'new_ukeire': 4.0},
        {'shanten_change': 1, 'new_ukeire': 13}]
live = [{'shanten_change': 0, 'new_ukeire': 8.0},
        {'shanten_change': 1, 'new_ukeire': 20}]

check('dead wait detected', GUI._dead_wait_of(0, dead) is True)
check('live wait not dead', GUI._dead_wait_of(0, live) is False)
check('non-tenpai hand not dead', GUI._dead_wait_of(1, dead) is False)
check('empty results not dead', GUI._dead_wait_of(0, []) is False)
check('none shanten falls back', GUI._dead_wait_of(None, dead) is False)

check('live case veto fires at threshold',
      GUI._danger_lift_veto(8, 5, 8, base_shanten=0, dead_wait_ukeire=4.0) is True)
check('live wait falls back to old gate',
      GUI._danger_lift_veto(8, 5, 8, base_shanten=0, dead_wait_ukeire=8.0) is False)
check('unknown ukeire falls back',
      GUI._danger_lift_veto(8, 5, 8, base_shanten=0, dead_wait_ukeire=None) is False)
check('drop not safe enough',
      GUI._danger_lift_veto(7, 6, 8, base_shanten=0, dead_wait_ukeire=4.0) is False)
check('keep below line',
      GUI._danger_lift_veto(5, 3, 8, base_shanten=0, dead_wait_ukeire=4.0) is False)
check('historical danger9 dead wait still vetoes',
      GUI._danger_lift_veto(9, 5, 8, base_shanten=0, dead_wait_ukeire=4.0) is True)
check('non-tenpai path unchanged',
      GUI._danger_lift_veto(9, 2, 8, base_shanten=1) is True)
check('non-tenpai below line unchanged',
      GUI._danger_lift_veto(8, 2, 8, base_shanten=1) is False)

check('min danger lowered to thr for dead wait',
      GUI._lift_veto_min_danger(0, 8, keep_unique=True,
                                riichi_now={'east'}, dead_wait=True) == 8)
check('min danger unchanged without dead wait',
      GUI._lift_veto_min_danger(0, 8, keep_unique=True,
                                riichi_now={'east'}) == 9)
check('dead wait flag only for tenpai',
      GUI._lift_veto_min_danger(1, 8, dead_wait=True) == 9)
check('dead wait overrides endgame extreme',
      GUI._lift_veto_min_danger(0, 8, tiles_left=5, dead_wait=True) == 8)

veto9 = GUI._danger_lift_veto(8, 5, 9, base_shanten=0, dead_wait_ukeire=4.0)
mk9 = GUI._lift_veto_min_danger(0, 9, keep_unique=True,
                                riichi_now={'east'}, dead_wait=True)
check('relaxed threshold still misses (why relax skip needed)',
      bool(veto9 and 8 >= (mk9 or 99)) is False)

veto8 = GUI._danger_lift_veto(8, 5, 8, base_shanten=0, dead_wait_ukeire=4.0)
mk8 = GUI._lift_veto_min_danger(0, 8, keep_unique=True,
                                riichi_now={'east'}, dead_wait=True)
check('2004 hand vetoes lift after fix',
      bool(veto8 and 8 >= (mk8 or 99)) is True)

veto_live = GUI._danger_lift_veto(8, 5, 8, base_shanten=0, dead_wait_ukeire=8.0)
check('live tenpai still lifted back',
      bool(veto_live and 8 >= (mk8 or 99)) is False)

src = inspect.getsource(GUI._smart_discard_analysis_core)
check('relax skip wired to dead wait probe',
      'self.DEAD_WAIT_VETO' in src
      and 'self._dead_wait_of(base_shanten, results)' in src)
check('relax skip diag wired', '追分放宽跳过' in src and '_dead_wait_now:' in src)
check('dead wait passed into min danger',
      'dead_wait=_dead_wait_ok' in src)


class RootStub:
    def __init__(self):
        self.after_calls = []

    def after(self, ms, fn):
        self.after_calls.append((ms, fn))


def kick_obj(ako_cn, cand, dangers, riichi=False, dmap=None):
    o = GUI.__new__(GUI)
    o._my_riichi_flag = lambda: riichi
    o._auto_epoch = 429
    o._ako_post_meld_answer = {'cn': ako_cn}
    o._last_play_candidate = cand
    o._kick_play_done = None
    o._last_danger_map = dmap
    o.root = RootStub()
    o.fired = []
    o._fire_auto_play = lambda t, e: o.fired.append((t, e))
    o._max_danger_of_tile = lambda t: ('', '', dangers.get(str(t), 0))
    return o


o = kick_obj('1筒', ('2筒', 429, 8), {'1筒': 8, '2筒': 5})
GUI._kick_play_after_meld(o, 2, 429)
if o.root.after_calls:
    o.root.after_calls[-1][1]()
check('post-meld akochan danger veto uses fresh candidate',
      o.fired == [('2筒', 429)])

o = kick_obj('1筒', ('2筒', 429, 8), {'1筒': 7, '2筒': 5})
GUI._kick_play_after_meld(o, 2, 429)
if o.root.after_calls:
    o.root.after_calls[-1][1]()
check('small danger gap keeps akochan', o.fired == [('1筒', 429)])

o = kick_obj('3筒', ('2筒', 429, 8), {'3筒': 6, '2筒': 5})
GUI._kick_play_after_meld(o, 2, 429)
if o.root.after_calls:
    o.root.after_calls[-1][1]()
check('below safe threshold keeps akochan', o.fired == [('3筒', 429)])

o = kick_obj('1筒', ('2筒', 428, 8), {'1筒': 8, '2筒': 5})
GUI._kick_play_after_meld(o, 2, 429)
if o.root.after_calls:
    o.root.after_calls[-1][1]()
check('stale candidate not used', o.fired == [('1筒', 429)])

o = kick_obj('1筒', None, {'1筒': 8, '2筒': 5})
GUI._kick_play_after_meld(o, 2, 429)
if o.root.after_calls:
    o.root.after_calls[-1][1]()
check('no candidate keeps akochan', o.fired == [('1筒', 429)])

o = kick_obj('1筒', ('1筒', 429, 8), {'1筒': 8})
GUI._kick_play_after_meld(o, 2, 429)
if o.root.after_calls:
    o.root.after_calls[-1][1]()
check('same tile fires once', o.fired == [('1筒', 429)])

o = kick_obj('1筒', ('2筒', 429, 8), {'1筒': 8, '2筒': 5}, riichi=True)
GUI._kick_play_after_meld(o, 2, 429)
check('riichi state skips kick entirely', o.fired == [])

src2 = inspect.getsource(GUI._kick_play_after_meld)
check('post-meld veto wired', '补打安全否决' in src2 and '_max_danger_of_tile' in src2)
check('danger map preferred when fresh',
      '_last_danger_map' in src2)

o = kick_obj('1筒', ('2筒', 429, 8), {'1筒': 0, '2筒': 0},
             dmap=(429, {'1筒': 8, '2筒': 5}))
GUI._kick_play_after_meld(o, 2, 429)
if o.root.after_calls:
    o.root.after_calls[-1][1]()
check('analysis danger map drives veto', o.fired == [('2筒', 429)])

o = kick_obj('1筒', ('2筒', 429, 8), {'1筒': 8, '2筒': 5},
             dmap=(428, {'1筒': 1, '2筒': 0}))
GUI._kick_play_after_meld(o, 2, 429)
if o.root.after_calls:
    o.root.after_calls[-1][1]()
check('stale danger map falls back to live calc', o.fired == [('2筒', 429)])

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)