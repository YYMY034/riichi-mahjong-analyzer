import importlib.util
import sys

spec = importlib.util.spec_from_file_location(
    'mlog_guiG', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI

fails = []


def check(name, cond):
    print(('PASS' if cond else 'FAIL'), name)
    if not cond:
        fails.append(name)


def make_obj(riichi_seats=None, riichi_pos=None, fold=False):
    o = GUI.__new__(GUI)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set(riichi_seats or [])
    o._opp_riichi_pos_set = lambda: set(riichi_pos or [])
    o._ako_take_answer = lambda: '1s'
    o._ako_answer = {}
    o._fold_mode_now = fold
    return o


def r(tile, sh_after, uk, sc=0, ds=2):
    return {'tile': tile, 'danger_score': ds, 'opp_danger': {},
            'threat_opp_danger': {}, 'exact_shanten_after': sh_after,
            'shanten_after': sh_after, 'shanten_change': sc,
            'new_ukeire': uk}


o = make_obj({1}, {'south'})
top = [r('5m', 1, 28, 0, ds=7)]
res = [top[0], r('1s', 2, 31, 0, ds=7)]
ok = o._ako_apply_final(top, res)
check('live case veto fires (gain 3 < 4)', ok is False)
check('live case keeps our tile', top[0]['tile'] == '5m')

o = make_obj({1}, {'south'})
top = [r('5m', 1, 28, 0, ds=7)]
res = [top[0], r('1s', 2, 33, 0, ds=7)]
ok = o._ako_apply_final(top, res)
check('big gain retreat allowed', ok is True)

o = make_obj({1}, {'south'})
top = [r('5m', 1, 28, 1, ds=7)]
res = [top[0], r('1s', 2, 31, 1, ds=7)]
ok = o._ako_apply_final(top, res)
check('base tenpai hand not protected', ok is True)

o = make_obj({1}, {'south'})
top = [r('5m', 0, 28, -1, ds=7)]
res = [top[0], r('1s', 1, 31, 0, ds=7)]
ok = o._ako_apply_final(top, res)
check('reach decline vs riichi stays free', ok is True)

o = make_obj(set(), set())
top = [r('5m', 1, 28, 0, ds=7)]
res = [top[0], r('1s', 2, 31, 0, ds=7)]
ok = o._ako_apply_final(top, res)
check('no riichi base1 retreat now r67.62 veto', ok is False)

o = make_obj({1}, {'south'}, fold=True)
top = [r('5m', 1, 28, 0, ds=7)]
res = [top[0], r('1s', 2, 31, 0, ds=7)]
ok = o._ako_apply_final(top, res)
check('fold mode exempt', ok is True)

o = make_obj({1}, {'south'})
top = [r('5m', 1, 28, 0, ds=7)]
top[0]['dead_swap'] = True
res = [top[0], r('1s', 2, 31, 0, ds=7)]
ok = o._ako_apply_final(top, res)
check('dead_swap exempt', ok is True)

o = make_obj({1}, {'south'})
top = [r('5m', 1, 28, 0, ds=7)]
top[0]['craft_promote'] = True
res = [top[0], r('1s', 2, 31, 0, ds=7)]
ok = o._ako_apply_final(top, res)
check('craft_promote exempt', ok is True)

o = make_obj({1}, {'south'})
top = [r('5m', 0, 28, 0, ds=2)]
res = [top[0], r('1s', 1, 31, 0, ds=15)]
ok = o._ako_apply_final(top, res)
check('r67.10 danger veto still fires', ok is False)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)
