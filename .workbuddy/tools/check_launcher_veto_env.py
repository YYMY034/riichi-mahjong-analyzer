import json
import os
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
raw = open(os.path.join(ROOT, '启动器.bat'), 'rb').read()
CRLF = chr(13) + chr(10)
bat = raw.decode('gbk').replace(CRLF, chr(10))
main = bat.split(':run_main', 1)[1].split(':run_work', 1)[0]
head = bat.split(':run_main', 1)[0]
env = dict(os.environ)
for name in re.findall(r'^set "(ZSMJ_[A-Z_]+)="$', head, re.M):
    env.pop(name, None)
for name, val in re.findall(r'^set (ZSMJ_[A-Z_]+)=(.*)$', main, re.M):
    env[name] = val.strip()
print('launcher [2] env:', {k: v for k, v in env.items() if k.startswith('ZSMJ_AKO')})

CHILD = r'''
import importlib.util, json, sys, types
spec = importlib.util.spec_from_file_location('mlog_gui_env', sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile

def obj(ans, riichi=(), riichi_pos=(), fold=False, hands=False, ban=None):
    o = GUI.__new__(GUI)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set(riichi)
    o._opp_riichi_pos_set = lambda: set(riichi_pos)
    o._ako_take_answer = lambda: ans
    o._ako_answer = {}
    o._fold_mode_now = fold
    o.tiles_left = 10
    o._auto_epoch = 50
    o._kuikae_ban = ban
    if hands:
        o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'E')
        o.player_hands = {'E': [MT('pin', 6), MT('sou', 6), MT('pin', 6), MT('sou', 6), MT('pin', 4)]}
        o.player_melds = {'E': [{'tiles': [MT('honor', 4)] * 3, 'type': 'pon'},
                                {'tiles': [MT('pin', 9)] * 3, 'type': 'pon'},
                                {'tiles': [MT('honor', 6)] * 3, 'type': 'pon'}]}
    return o

def d(tile, danger=2, sh=2, uk=5, sc=0, han=1):
    return {'tile': tile, 'danger_score': danger, 'opp_danger': {}, 'threat_opp_danger': {},
            'exact_shanten_after': sh, 'shanten_after': sh, 'shanten_change': sc, 'new_ukeire': uk, 'han_est': han}

out = {}
def go(tag, o, ours, ako):
    top = [ours]
    ok = o._ako_apply_final(top, [ours, ako])
    out[tag] = [bool(ok), str(top[0]['tile'])]

go('def_riichi_gap4', obj('3m', riichi={1}), d('8s', 4), d('3m', 8))
go('def_noriichi_gap6', obj('F'), d('8s', 2), d('F', 8))
go('fold_gap3', obj('3m', fold=True), d('P', 7), d('3m', 10))
go('tail_safe_veto', obj('7m'), d('1s', 1), d('7m', 9))
go('safe_keep_veto', obj('6s', riichi={1}, riichi_pos={'south'}), d('3s', 1), d('6s', 10))
go('retreat_preserve', obj('5p'), d('8p', 2, sh=1, sc=0), d('5p', 2, sh=2, sc=1))
go('ukeire_keep', obj('7s'), d('P', 0, sh=2, uk=23), d('7s', 0, sh=2, uk=19))
go('tenpai_break', obj('1s'), d('5m', 2, sh=0), d('1s', 2, sh=1))
go('tenpai_enter', obj('1s', riichi={1}, riichi_pos={'south'}), d('5m', 7, sh=1, uk=28, sc=0), d('1s', 7, sh=2, uk=31, sc=0))
go('wait_narrow', obj('6筒', hands=True), d(MT('pin', 4), 5, sh=0, han=1), d(MT('pin', 6), 5, sh=0, han=1))
go('kuikae_still_blocked', obj('4筒', ban={'epoch': 50, 'suit': 'pin', 'value': 4}),
   d(MT('pin', 8), 2), d(MT('pin', 4), 2))
go('agree_still_works', obj('8s'), d('8s', 2), d('3m', 8))

o_m = GUI.__new__(GUI)
out['meld_dead_veto'] = bool(o_m._meld_local_dead_hand(False, '❌ 不推荐：副露后无役，和不了牌'))
out['riichi_danger_veto'] = bool(o_m._ako_riichi_decl_too_risky('man|5'))
out['kan_force'] = o_m._ako_kan_force_on_discard(4, {'type': 'dahai', 'pai': '5m'})

class RootStub:
    def __init__(self):
        self.after_calls = []
    def after(self, ms, fn):
        self.after_calls.append((ms, fn))

o_pm = GUI.__new__(GUI)
o_pm._my_riichi_flag = lambda: False
o_pm._auto_epoch = 77
o_pm._ako_post_meld_answer = {'cn': '8条'}
o_pm._last_play_candidate = ('6筒', 77, 8)
o_pm._kick_play_done = None
o_pm._last_danger_map = (77, {'8条': 9, '6筒': 2})
o_pm.root = RootStub()
o_pm.fired = []
o_pm._fire_auto_play = lambda t, e: o_pm.fired.append(t)
o_pm._kick_play_after_meld(2, 77)
if o_pm.root.after_calls:
    o_pm.root.after_calls[-1][1]()
out['pm_cached_kept'] = o_pm.fired

o_pm2 = GUI.__new__(GUI)
o_pm2._my_riichi_flag = lambda: False
o_pm2._auto_epoch = 78
o_pm2._ako_post_meld_answer = None
o_pm2._ako_on = True
o_pm2._last_play_candidate = ('6筒', 78, 8)
o_pm2._kick_play_done = None
o_pm2.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
o_pm2.player_hands = {'east': [MT('sou', 8), MT('pin', 6)]}
o_pm2._ako_ask = lambda ranked=False: {'pai': '8s', 'reach': False}
o_pm2.root = RootStub()
o_pm2.fired = []
o_pm2._fire_auto_play = lambda t, e: o_pm2.fired.append(t)
o_pm2._kick_play_after_meld(2, 78)
if o_pm2.root.after_calls:
    o_pm2.root.after_calls[-1][1]()
out['pm_live_ask_works'] = o_pm2.fired

o_ri = GUI.__new__(GUI)
o_ri._auto_play_enabled = True
o_ri._my_riichi_flag = lambda: False
o_ri._fold_mode_now = False
o_ri._ako_consume_answer = lambda: {'type': 'dahai', 'pai': '2p', 'reach': False}
o_ri._riichi_perm_ok = lambda: True
o_ri._auto_epoch = 99
o_ri._auto_riichi_pending_epoch = None
o_ri._sched = []
o_ri._schedule_auto_riichi = lambda tk, ep=None: o_ri._sched.append(tk)
o_ri._auto_no_schedule_log = lambda *a, **k: None
o_ri._maybe_auto_riichi({'verdict': '✅推荐立直', 'state': 'noyaku', 'need_riichi': True, 'best_discard': MT('pin', 2)})
out['noyaku_riichi_sched'] = o_ri._sched

out['flags'] = {
    'AKOCHAN_LIVE': mod.AKOCHAN_LIVE,
    'AKO_ONLY': mod.AKO_ONLY,
    'AKOCHAN_DEF_VETO': mod.AKOCHAN_DEF_VETO,
    'AKO_WAIT_NARROW_VETO': mod.AKO_WAIT_NARROW_VETO,
    'AKO_MELD_DEAD_VETO': mod.AKO_MELD_DEAD_VETO,
    'AKO_POST_MELD_VETO': mod.AKO_POST_MELD_VETO,
    'AKO_RIICHI_DANGER': mod.AKO_RIICHI_DANGER,
    'AKO_RIICHI_NOYAKU_KEEP': mod.AKO_RIICHI_NOYAKU_KEEP,
    'AKO_KAN_FORCE_DANGER': mod.AKO_KAN_FORCE_DANGER,
}
sys.stdout.write(chr(10) + '@@RESULT@@' + json.dumps(out, ensure_ascii=False) + chr(10))
sys.stdout.flush()
'''
env['PYTHONDONTWRITEBYTECODE'] = '1'
r = subprocess.run([sys.executable, '-c', CHILD, os.path.join(ROOT, '日麻记牌器增强版.py')],
                   capture_output=True, env=env, cwd=ROOT, timeout=600)
out = r.stdout.decode('utf-8', 'replace')
line = [l for l in out.split(chr(10)) if l.startswith('@@RESULT@@')]
if not line:
    print('child failed rc=%s' % r.returncode)
    print('STDOUT tail: ' + out[-1500:])
    print('STDERR tail: ' + r.stderr.decode('utf-8', 'replace')[-2500:])
    sys.exit(2)
res = json.loads(line[-1][len('@@RESULT@@'):])
fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, extra)
    if not cond:
        fails.append(name)


check('flags: ako master mode (all soft vetoes off)',
      res['flags'] == {
          'AKOCHAN_LIVE': True,
          'AKO_ONLY': True,
          'AKOCHAN_DEF_VETO': False,
          'AKO_WAIT_NARROW_VETO': False,
          'AKO_MELD_DEAD_VETO': False,
          'AKO_POST_MELD_VETO': False,
          'AKO_RIICHI_DANGER': False,
          'AKO_RIICHI_NOYAKU_KEEP': False,
          'AKO_KAN_FORCE_DANGER': 0,
      }, str(res['flags']))
check('def veto (riichi, gap4) off', res['def_riichi_gap4'] == [True, '3m'], str(res['def_riichi_gap4']))
check('def veto (no riichi, gap6) off', res['def_noriichi_gap6'] == [True, 'F'], str(res['def_noriichi_gap6']))
check('fold veto (gap3) off', res['fold_gap3'] == [True, '3m'], str(res['fold_gap3']))
check('tail safe veto off', res['tail_safe_veto'] == [True, '7m'], str(res['tail_safe_veto']))
check('safe keep veto off', res['safe_keep_veto'] == [True, '6s'], str(res['safe_keep_veto']))
check('retreat preserve off', res['retreat_preserve'] == [True, '5p'], str(res['retreat_preserve']))
check('ukeire keep off', res['ukeire_keep'] == [True, '7s'], str(res['ukeire_keep']))
check('tenpai-break veto off', res['tenpai_break'] == [True, '1s'], str(res['tenpai_break']))
check('tenpai-enter veto off', res['tenpai_enter'] == [True, '1s'], str(res['tenpai_enter']))
check('wait-narrow veto off', res['wait_narrow'] == [True, '6筒'], str(res['wait_narrow']))
check('kuikae ban still enforced', res['kuikae_still_blocked'] == [False, '8筒'], str(res['kuikae_still_blocked']))
check('agree path intact', res['agree_still_works'] == [True, '8s'], str(res['agree_still_works']))
check('meld dead-hand veto off', res['meld_dead_veto'] is False, str(res['meld_dead_veto']))
check('riichi danger veto off', res['riichi_danger_veto'] is False, str(res['riichi_danger_veto']))
check('kan force on 4th discard off', res['kan_force'] is None, str(res['kan_force']))
check('post-meld cached answer not vetoed', res['pm_cached_kept'] == ['8条'], str(res['pm_cached_kept']))
check('post-meld live ask still works when PM_VETO=0', res['pm_live_ask_works'] == ['8条'], str(res['pm_live_ask_works']))
check('noyaku riichi keep off (ako dahai respected)', res['noyaku_riichi_sched'] == [], str(res['noyaku_riichi_sched']))
print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)
