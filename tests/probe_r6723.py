import importlib.util
import inspect
import sys
import types

spec = importlib.util.spec_from_file_location(
    'mlog_guiN', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile

fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, extra)
    if not cond:
        fails.append(name)


def make_obj(my_seat, hand, confirmed):
    o = GUI.__new__(GUI)
    o._get_my_abs_seat_num = lambda: my_seat
    o._is_my_seat_confirmed = lambda: confirmed
    o.turn_manager = types.SimpleNamespace(
        get_my_position=lambda: 'south',
        get_relative_positions=lambda: {
            'prev': 'east', 'next': 'west', 'across': 'north'})
    o.player_hands = {'south': list(hand)}
    o.player_melds = {'south': []}
    o.public_discards = {}
    o.player_count = 4
    o.is_sanma = False
    o._riichi_pos_set = lambda: set()
    o._build_abs_to_relative_seat_map = lambda: {
        0: 'east', 1: 'south', 2: 'west', 3: 'north'}
    o._meld_yaku_tips = lambda h, m, t, a, c=None: ['✅ 碰后确定有役']
    return o


def hand_with(norths):
    rest = [MT('man', 1), MT('man', 2), MT('man', 3),
            MT('pin', 4), MT('pin', 5), MT('pin', 6),
            MT('sou', 7), MT('sou', 8), MT('sou', 9),
            MT('honor', 1), MT('honor', 2), MT('man', 9)]
    return [MT('honor', 4)] * norths + rest


NORTH = MT('honor', 4)

o = make_obj(0, hand_with(2), False)
adv = o._analyze_meld_opportunities(NORTH, 0)
check('unlocked seat with pair still evaluates pon', bool(adv), str(adv)[:80])
check('advice names north pon', any('可碰' in a for a in adv))

o = make_obj(0, hand_with(2), True)
adv = o._analyze_meld_opportunities(NORTH, 0)
check('confirmed seat keeps own-discard skip', adv == [])

o = make_obj(0, hand_with(1), False)
adv = o._analyze_meld_opportunities(NORTH, 0)
check('single copy still skipped', adv == [])

o = make_obj(1, hand_with(2), True)
adv = o._analyze_meld_opportunities(NORTH, 0)
check('normal opponent discard path unchanged', bool(adv))

o = make_obj(0, hand_with(2), True)
adv = o._analyze_meld_opportunities(NORTH, 0, trust_server=True)
check('trust_server path unchanged', bool(adv))

o = make_obj(0, [], False)
adv = o._analyze_meld_opportunities(NORTH, 0)
check('empty hand stays silent', adv == [])

src = inspect.getsource(GUI._analyze_meld_opportunities)
check('weak seat gate wired', '_holds_two' in src and 'r67.23' in src)
src2 = inspect.getsource(GUI._process_majsoul_data)
check('empty eval diagnostic wired', 'meld_eval_empty_r6723' in src2)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)