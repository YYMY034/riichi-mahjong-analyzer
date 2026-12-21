import importlib.util
import inspect
import sys

spec = importlib.util.spec_from_file_location(
    'mlog_guiQ', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI

fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, extra)
    if not cond:
        fails.append(name)


def make_obj(ans_cn, riichi=(), fold=False, ranked=None):
    o = GUI.__new__(GUI)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set(riichi)
    o._opp_riichi_pos_set = lambda: set()
    o._ako_take_answer = lambda: ans_cn
    o._ako_answer = {'pai': '9p', 'cn': ans_cn, 'ranked': ranked}
    o._fold_mode_now = fold
    return o


def cand(tile, danger, sh=2):
    return {'tile': tile, 'danger_score': danger, 'opp_danger': {},
            'threat_opp_danger': {}, 'exact_shanten_after': sh,
            'shanten_after': sh, 'shanten_change': 0, 'new_ukeire': 5}


RANKED = [
    {'moves': [{'type': 'dahai', 'pai': '9p'}], 'score': -13.0},
    {'moves': [{'type': 'dahai', 'pai': '5m'}], 'score': -13.5},
    {'moves': [{'type': 'dahai', 'pai': '2p'}], 'score': -14.0},
]


o = make_obj('9筒', {1}, ranked=RANKED)
nxt = o._ako_ranked_next('9筒')
check('ranked next skips banned first', nxt is not None
      and nxt['cn'] == '5万', str(nxt))

parsed = GUI._ako_ranked_parse(RANKED)
check('ranked parse keeps order', len(parsed) == 3
      and parsed[0]['pai'] == '9p' and parsed[1]['pai'] == '5m')

parsed2 = GUI._ako_ranked_parse([
    {'moves': [{'type': 'reach'},
               {'type': 'dahai', 'pai': 'E'}], 'score': 1.0}])
check('ranked parse handles reach+dahai', len(parsed2) == 1
      and parsed2[0]['pai'] == 'E' and parsed2[0]['reach'] is True)

o = make_obj('9筒', {1}, ranked=RANKED)
top = [cand('2筒', 2)]
res = [top[0], cand('9筒', 9), cand('5万', 4)]
ok = o._ako_apply_final(top, res)
check('veto falls back to ako second tile', ok is True
      and str(top[0]['tile']) == '5万', str(top[0]['tile']))

o = make_obj('9筒', {1}, ranked=RANKED)
top = [cand('2筒', 2)]
res = [top[0], cand('9筒', 9), cand('5万', 9)]
ok = o._ako_apply_final(top, res)
check('dangerous second tile still vetoed to ours', ok is False
      and str(top[0]['tile']) == '2筒', str(top[0]['tile']))

o = make_obj('9筒', {1}, ranked=None)
top = [cand('2筒', 2)]
res = [top[0], cand('9筒', 9)]
ok = o._ako_apply_final(top, res)
check('no ranked cache keeps old veto', ok is False
      and str(top[0]['tile']) == '2筒')

o = make_obj('9筒', {1}, ranked=[{'moves': [{'type': 'dahai',
                                             'pai': '9p'}],
                                  'score': -1.0}])
top = [cand('2筒', 2)]
res = [top[0], cand('9筒', 9)]
ok = o._ako_apply_final(top, res)
check('single ranked entry falls back to ours', ok is False
      and str(top[0]['tile']) == '2筒')

o = make_obj('9筒', {1}, fold=True, ranked=RANKED)
top = [cand('中', 6)]
res = [top[0], cand('9筒', 10), cand('5万', 6)]
ok = o._ako_apply_final(top, res)
check('fold veto uses ako second when safe', ok is True
      and str(top[0]['tile']) == '5万', str(top[0]['tile']))

o = make_obj('9筒', {1}, fold=True, ranked=None)
top = [cand('中', 6)]
res = [top[0], cand('9筒', 10)]
ok = o._ako_apply_final(top, res)
check('fold without ranked keeps genbutsu', ok is False
      and str(top[0]['tile']) == '中')

o = make_obj('9筒', {1}, ranked=RANKED)
top = [cand('2筒', 2)]
res = [top[0], cand('9筒', 7), cand('5万', 4)]
ok = o._ako_apply_final(top, res)
check('below absolute danger ako kept', ok is True
      and str(top[0]['tile']) == '9筒')

o = make_obj('5筒', {1}, ranked=RANKED)
top = [cand('2筒', 2)]
res = [top[0], cand('5筒', 4)]
ok = o._ako_apply_final(top, res)
check('normal takeover unchanged', ok is True
      and str(top[0]['tile']) == '5筒')

src = inspect.getsource(GUI._ako_take_answer)
check('take answer uses single unranked ask', 'ranked=False' in src)
src2 = inspect.getsource(GUI._ako_ask)
check('ask2 wire wired', '__ask2' in src2 and '_ako_ranked_first' in src2)
check('default ranked on', mod.AKO_RANKED_ASK is True)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)