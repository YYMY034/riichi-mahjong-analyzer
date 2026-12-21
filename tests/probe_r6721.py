
import importlib.util
import sys
import types

spec = importlib.util.spec_from_file_location(
    'mlog_guiV', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.AKOCHAN_LIVE = True
mod.AKOCHAN_MELD_LIVE = True
mod.auto_diag = lambda msg, tag='AUTO': None
GUI = mod.CompleteMahjongRecordEnhancedGUI

fails = []

def check(name, cond):
    print(('PASS' if cond else 'FAIL'), name)
    if not cond:
        fails.append(name)

def make_obj(reach, pai='1m'):
    o = GUI.__new__(GUI)
    o._auto_play_enabled = True
    o._fold_mode_now = False
    o._auto_epoch = 100
    o._server_operations = {'types': [1, 7], 'operations': [{'type': 1}, {'type': 7}]}
    o._server_operations_ts = 1000.0
    o._ako_consume_answer = lambda: {'type': 'reach' if reach else 'dahai', 'reach': reach,
                                    'moves': [{'type': 'reach' if reach else 'dahai', 'pai': pai},
                                              {'type': 'dahai', 'pai': pai}]}
    o._op_signature = GUI._op_signature
    o._riichi_perm_ok = lambda: True
    sched = []
    o._schedule_auto_riichi = lambda tile, e: sched.append((tile, e))
    o._sched = sched
    o._auto_riichi_pending_epoch = None
    o._auto_no_schedule_log = lambda *a, **k: None
    return o

o = make_obj(reach=False)
GUI._maybe_auto_riichi(o, {'verdict': '✅推荐立直', 'state': 'noyaku', 'need_riichi': True})
check('noyaku ok not vetoed (no schedule, falls through)',
      o._sched == [] and o._auto_riichi_pending_epoch is None)

o = make_obj(reach=False)
o._auto_riichi_pending_epoch = 'KEEP'
GUI._maybe_auto_riichi(o, {'verdict': '✅推荐立直', 'state': 'ok', 'need_riichi': False})
check('normal ok still vetoable', o._auto_riichi_pending_epoch == 'KEEP' and o._sched == [])

o = make_obj(reach=True)
GUI._maybe_auto_riichi(o, {'verdict': '✅推荐立直', 'state': 'ok', 'need_riichi': False})
check('akochan reach still takes over', o._sched == [('man|1', 100)])

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)
