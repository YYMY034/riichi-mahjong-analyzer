import importlib.util
import sys
import types

spec = importlib.util.spec_from_file_location(
    'mlog_guiR', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile

fails = []


def check(name, cond):
    print(('PASS' if cond else 'FAIL'), name)
    if not cond:
        fails.append(name)


def make_obj(ans, fold=False):
    o = GUI.__new__(GUI)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set()
    o._ako_take_answer = lambda: ans
    o._ako_answer = {}
    o._fold_mode_now = fold
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'E')
    o.player_hands = {'E': [MT('pin', 6), MT('sou', 6), MT('pin', 6),
                            MT('sou', 6), MT('pin', 4)]}
    o.player_melds = {'E': [{'tiles': [MT('honor', 4)] * 3, 'type': 'pon'},
                            {'tiles': [MT('pin', 9)] * 3, 'type': 'pon'},
                            {'tiles': [MT('honor', 6)] * 3, 'type': 'pon'}]}
    return o


def d(tile, sh, han):
    return {'tile': tile, 'danger_score': 5, 'opp_danger': {},
            'threat_opp_danger': {}, 'exact_shanten_after': sh,
            'shanten_after': sh, 'shanten_change': 0, 'han_est': han}


o = make_obj('6筒')
top = [d(MT('pin', 4), 0, 1)]
res = [top[0], d(MT('pin', 6), 0, 1)]
ok = o._ako_apply_final(top, res)
check('wait narrowing veto fires (2 kinds vs 1)', ok is False)
check('keeps our wide wait tile', top[0]['tile'] == MT('pin', 4))

o = make_obj('4筒')
top = [d(MT('pin', 6), 0, 1)]
res = [top[0], d(MT('pin', 4), 0, 2)]
ok = o._ako_apply_final(top, res)
check('wait widening allowed', ok is True)

o = make_obj('6筒')
top = [d(MT('pin', 4), 0, 1)]
res = [top[0], d(MT('pin', 6), 0, 3)]
ok = o._ako_apply_final(top, res)
check('narrow but higher han allowed', ok is True)

o = make_obj('6筒', fold=True)
top = [d(MT('pin', 4), 0, 1)]
res = [top[0], d(MT('pin', 6), 0, 1)]
ok = o._ako_apply_final(top, res)
check('fold exempt', ok is True)

o = make_obj('6筒')
top = [d(MT('pin', 4), 1, 1)]
res = [top[0], d(MT('pin', 6), 1, 1)]
ok = o._ako_apply_final(top, res)
check('non-tenpai not governed', ok is True)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)
