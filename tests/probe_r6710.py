import importlib.util
import sys

spec = importlib.util.spec_from_file_location(
    'mlog_gui', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI


def make_obj(my_seat=0, riichi_seats=None, riichi_pos=None):
    o = GUI.__new__(GUI)
    o._get_my_abs_seat_num = lambda: my_seat
    o.riichi_players = set(riichi_seats or [])
    o._opp_riichi_pos_set = lambda: set(riichi_pos or [])
    o._ako_take_answer = lambda: '1s'
    o._ako_answer = {}
    return o


def r(tile, ds, opp, sc=0):
    return {'tile': tile, 'danger_score': ds, 'opp_danger': dict(opp),
            'threat_opp_danger': dict(opp), 'shanten_change': sc}


fails = []


def check(name, cond):
    print(('PASS' if cond else 'FAIL'), name)
    if not cond:
        fails.append(name)


d = GUI._danger_of_result(r('x', 3, {'south': 5, 'west': 9}), {'south'})
check('danger max over non-riichi', d == 9)
d = GUI._danger_of_result(r('x', 3, {'south': 5, 'west': 9}), set())
check('danger empty riichi includes all', d == 9)
d = GUI._danger_of_result(r('x', 3, {'south': 5, 'west': 9}),
                          {'south', 'west'})
check('danger skip all riichi falls to danger_score', d == 3)

res = [r('a', 11, {'south': 11}), r('b', 3, {'south': 3})]
names = GUI._apply_veto_guard(res, {'south'})
check('veto guard returns real veto names', names == ['a'])
check('veto guard sinks within tier', [x['tile'] for x in res] == ['b', 'a'])

res = [r('a', 11, {'south': 11}), r('b', 3, {'south': 3}),
       r('c', 2, {'south': 2}, 1), r('d', 5, {'south': 5}, 1)]
names = GUI._apply_veto_guard(res, {'south'})
check('veto guard names not list tail', names == ['a'])
check('veto guard cross-tier order kept',
      [x['tile'] for x in res] == ['b', 'a', 'c', 'd'])

res = [r('a', 11, {'south': 11}), r('b', 3, {'south': 3}),
       r('c', 12, {'south': 12}, 1), r('d', 5, {'south': 5}, 1)]
names = GUI._apply_veto_guard(res, {'south'})
check('veto guard two tiers both sink', names == ['a', 'c'])
check('veto guard order two tiers',
      [x['tile'] for x in res] == ['b', 'a', 'd', 'c'])

res = [r('a', 11, {'south': 11}), r('b', 12, {'south': 12})]
names = GUI._apply_veto_guard(res, {'south'})
check('veto guard all-veto tier untouched', names == [])
check('veto guard all-veto order kept',
      [x['tile'] for x in res] == ['a', 'b'])

res = [r('a', 3, {'south': 3})]
names = GUI._apply_veto_guard(res, {'south'})
check('veto guard below threshold noop', names == [])

o = make_obj(0, {1}, {'south'})
top = [r('5m', 2, {'south': 2, 'west': 2})]
res = [top[0], r('1s', 3, {'south': 3, 'west': 10})]
ok = o._ako_apply_final(top, res)
check('veto fires on melded threat (old code missed)', ok is False)
check('veto keeps our tile', top[0]['tile'] == '5m')

o = make_obj(0, {1, 2, 3}, {'south', 'west', 'north'})
top = [r('5m', 6, {'south': 6, 'west': 6, 'north': 6})]
res = [top[0], r('1s', 7, {'south': 7, 'west': 7, 'north': 7})]
ok = o._ako_apply_final(top, res)
check('all-riichi small gap still takeover', ok is True)
check('all-riichi takeover picks akochan tile',
      top[0]['tile'] == '1s')

o = make_obj(0, set(), set())
top = [r('5m', 2, {'west': 10})]
res = [top[0], r('1s', 3, {'west': 3})]
ok = o._ako_apply_final(top, res)
check('no riichi veto gate off', ok is True)

o = make_obj(1, {1}, {'south'})
top = [r('5m', 2, {'south': 2})]
res = [top[0], r('1s', 3, {'south': 3})]
ok = o._ako_apply_final(top, res)
check('my riichi lock skips ako', ok is False)
check('my riichi lock keeps top', top[0]['tile'] == '5m')

o = make_obj(0, {1}, {'south'})
o._kuikae_ban = {'epoch': 0, 'suit': 'sou', 'value': 1}
top = [r('5m', 2, {'south': 2, 'west': 2})]
res = [top[0], r('1s', 3, {'south': 3, 'west': 10})]
ok = o._ako_apply_final(top, res)
check('kuikae ban still respected', ok is False)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)
