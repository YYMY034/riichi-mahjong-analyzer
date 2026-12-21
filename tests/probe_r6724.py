import importlib.util
import inspect
import sys
import types

spec = importlib.util.spec_from_file_location(
    'mlog_guiO', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI

fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, extra)
    if not cond:
        fails.append(name)


class FakeTop:
    def get(self, k, d=None):
        tree = {
            'tile': '3m', 'danger_score': self._d,
            'opp_danger': {}, 'threat_opp_danger': {},
            'exact_shanten_after': self._sh, 'shanten_after': self._sh,
            'shanten_change': 0, 'new_ukeire': 10,
            'dead_swap': False, 'craft_promote': False,
        }
        return tree.get(k, d)

    def __init__(self, tile, d, sh=2):
        self._d = d
        self._sh = sh
        self.set = {'tile': tile}

    def __contains__(self, k):
        return k in self.set


def make_obj(ans_cn, riichi, fold=False):
    o = GUI.__new__(GUI)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set(riichi)
    o._opp_riichi_pos_set = lambda: set()
    o._ako_take_answer = lambda: ans_cn
    o._ako_answer = {}
    o._fold_mode_now = fold
    return o


def cand_dict(tile_cn, danger, sh=2):
    return {'tile': tile_cn, 'danger_score': danger, 'opp_danger': {},
            'threat_opp_danger': {}, 'exact_shanten_after': sh,
            'shanten_after': sh, 'shanten_change': 0, 'new_ukeire': 5}


def run(our_cn, our_d, ako_cn, ako_d, riichi=(), fold=False, sh=2):
    o = make_obj(ako_cn, riichi, fold=fold)
    top = [cand_dict(our_cn, our_d, sh)]
    res = [top[0], cand_dict(ako_cn, ako_d, sh)]
    ok = o._ako_apply_final(top, res)
    return ok, str(top[0]['tile'])


ok, t = run('8s', 7, 'F', 9)
check('221713 no-riichi gap2 allowed', ok is True and t == 'F')

ok, t = run('8s', 2, 'F', 8)
check('no-riichi gap6 vetoes', ok is False and t == '8s')

ok, t = run('8s', 3, 'F', 8)
check('no-riichi gap5 allowed', ok is True)

ok, t = run('8s', 4, '3m', 8, riichi={1})
check('riichi gap4 vetoes', ok is False and t == '8s')

ok, t = run('8s', 5, '3m', 8, riichi={1})
check('riichi gap3 allowed', ok is True)

ok, t = run('P', 9, '3m', 10, fold=True)
check('fold veto fires gap1', ok is True)

ok, t = run('P', 7, '3m', 10, fold=True)
check('fold veto fires gap3', ok is False and t == 'P')

ok, t = run('P', 9, '3m', 7, fold=True)
check('fold below abs8 no veto', ok is True)

src = inspect.getsource(GUI._ako_apply_final)
check('gap knob wired', 'AKO_DEF_VETO_GAP' in src and '_gap_need' in src)
check('fold veto wired', '弃和否决' in src)

check('default gap 4', mod.AKO_DEF_VETO_GAP == 4)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)