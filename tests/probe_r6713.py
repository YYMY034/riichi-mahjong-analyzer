import importlib.util
import sys

spec = importlib.util.spec_from_file_location(
    'mlog_gui4', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI

fails = []


def check(name, cond):
    print(('PASS' if cond else 'FAIL'), name)
    if not cond:
        fails.append(name)


def make_obj(my_seat=0, riichi_seats=None, riichi_pos=None, fold=False):
    o = GUI.__new__(GUI)
    o._get_my_abs_seat_num = lambda: my_seat
    o.riichi_players = set(riichi_seats or [])
    o._opp_riichi_pos_set = lambda: set(riichi_pos or [])
    o._ako_take_answer = lambda: '1s'
    o._ako_answer = {}
    o._fold_mode_now = fold
    return o


def r(tile, sh_after, ds=2, opp=None, sc=None):
    d = {'tile': tile, 'danger_score': ds,
         'opp_danger': dict(opp or {}), 'threat_opp_danger': dict(opp or {}),
         'exact_shanten_after': sh_after, 'shanten_after': sh_after}
    if sc is not None:
        d['shanten_change'] = sc
    return d


o = make_obj(0, set(), set())
top = [r('5m', 0)]
res = [top[0], r('1s', 1)]
ok = o._ako_apply_final(top, res)
check('tenpai-keep veto fires on retreat', ok is False)
check('tenpai-keep veto keeps our tile', top[0]['tile'] == '5m')

o = make_obj(0, set(), set())
top = [r('5m', 0)]
res = [top[0], r('1s', 0)]
ok = o._ako_apply_final(top, res)
check('both keep tenpai takeover ok', ok is True)
check('both keep tenpai picks akochan', top[0]['tile'] == '1s')

o = make_obj(0, set(), set())
top = [r('5m', 1)]
res = [top[0], r('1s', 1)]
ok = o._ako_apply_final(top, res)
check('no tenpai involved no veto', ok is True)

o = make_obj(0, {1}, {'south'})
top = [r('5m', 0, 2, {'south': 2, 'west': 2})]
res = [top[0], r('1s', 1, 3, {'south': 3, 'west': 3})]
ok = o._ako_apply_final(top, res)
check('riichi on field tenpai veto skipped', ok is True)

o = make_obj(0, set(), set())
top = [r('5m', 0)]
top[0]['dead_swap'] = True
res = [top[0], r('1s', 1)]
ok = o._ako_apply_final(top, res)
check('dead_swap exempt from tenpai veto', ok is True)

o = make_obj(0, set(), set())
top = [r('5m', 0)]
top[0]['craft_promote'] = True
res = [top[0], r('1s', 1)]
ok = o._ako_apply_final(top, res)
check('craft_promote exempt from tenpai veto', ok is True)

o = make_obj(0, set(), set(), fold=True)
top = [r('5m', 0)]
res = [top[0], r('1s', 1)]
ok = o._ako_apply_final(top, res)
check('fold mode exempt from tenpai veto', ok is True)

saved = mod.TENPAI_KEEP_NO_RIICHI
mod.TENPAI_KEEP_NO_RIICHI = False
o = make_obj(0, set(), set())
top = [r('5m', 0)]
res = [top[0], r('1s', 1)]
ok = o._ako_apply_final(top, res)
mod.TENPAI_KEEP_NO_RIICHI = True
check('env off restores old takeover', ok is True)

o = make_obj(0, set(), set())
top = [r('5m', 1)]
res = [top[0], r('1s', 2)]
ok = o._ako_apply_final(top, res)
check('non-tenpai retreat now r67.62 veto (no riichi base1)', ok is False)

o = make_obj(0, {1}, {'south'})
top = [r('5m', 0, 2, {'south': 3, 'west': 2})]
res = [top[0], r('1s', 1, 7, {'south': 7, 'west': 10})]
ok = o._ako_apply_final(top, res)
check('r67.10 danger veto still active with riichi', ok is False)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)
