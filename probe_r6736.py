import inspect
import importlib.util
import os
import sys
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6736', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


class FakeRoot(object):
    def __init__(self):
        self.after_calls = []

    def after(self, ms, fn):
        self.after_calls.append((ms, fn))
        return 'id'

    def flush(self):
        todo = list(self.after_calls)
        self.after_calls = []
        for _ms, fn in todo:
            fn()


def mk_riichi(ako_v=None, perm=True):
    o = GUI0.__new__(GUI0)
    o.root = FakeRoot()
    o._auto_play_enabled = True
    o._fold_mode_now = False
    o._ako_on = True
    o._ako_ask = lambda: ako_v
    o._ako_kill_pipe = lambda: None
    o._ako_consume_answer = lambda: ako_v
    o._riichi_perm_ok = lambda: perm
    o._auto_epoch = 7
    o._auto_riichi_pending_epoch = None
    o._scheduled = None
    o._schedule_auto_riichi = lambda tk, ep=None: setattr(o, '_scheduled', (tk, ep))
    o._auto_no_schedule_log = lambda m, *a, **k: diags.append(('NOSCHED', str(m)))
    o._alerts = []
    o._set_riichi_alert = lambda t: o._alerts.append(t)
    o._update_work_log = lambda *a, **k: None
    return o


print('[A] _ri 未初始化不再崩（源码级）')
src_core = inspect.getsource(GUI0._smart_discard_analysis_core)
check('A1 _ri 在评估块之前初始化 None', '_ri = None' in src_core, '_ri = None' in src_core)
i_init = src_core.index('_ri = None')
i_eval = src_core.index('_evaluate_riichi(')
check('A2 初始化在评估之前', i_init < i_eval, (i_init, i_eval))
check('A3 放宽入口带 isinstance 守卫', 'isinstance(_ri, dict)' in src_core)
check('A4 放宽入口只在听牌（base_shanten == 0）', 'base_shanten == 0)' in src_core)

print()
print('[B] 提示只在真有立直推荐时出现（源码级）')
i_alert = src_core.index('self._set_riichi_alert(t)')
i_alert_gate = src_core.rindex('if riichi_ok:', 0, i_alert)
i_ako_only = src_core.index('_ri_ako_only = (')
check('B1 大字位提示被 if riichi_ok 包住', i_ako_only < i_alert_gate < i_alert, (i_ako_only, i_alert_gate, i_alert))
check('B2 提示行在 _ri_ako_only 分支之外（ako 分支不重置提示）',
      src_core.count('_set_riichi_alert') == 1, src_core.count('_set_riichi_alert'))

print()
print('[C] akochan 要立直时补一次提示（行为级）')
ri = {'verdict': '⚠️谨慎立直', 'state': 'bad_shape', 'best_discard': None, 'need_riichi': False}
o = mk_riichi(ako_v={'type': 'dahai', 'pai': '2m', 'reach': True,
                     'moves': [{'type': 'reach'}, {'type': 'dahai', 'pai': '2m'}]})
o._maybe_auto_riichi(ri)
o.root.flush()
check('C1 排程了立直', o._scheduled is not None and o._scheduled[0] == 'man|2', o._scheduled)
check('C2 补了一次 akochan 立直提示', any('akochan' in a for a in o._alerts), o._alerts)

print()
print('[D] akochan 否决时不提示、不排程')
diags.clear()
o = mk_riichi(ako_v={'type': 'dahai', 'pai': '2m', 'reach': False})
o._maybe_auto_riichi(ri)
o.root.flush()
check('D1 不排程也不提示', o._scheduled is None and not o._alerts, (o._scheduled, o._alerts))

print()
print('[E] r67.35 建议立直认领仍在（回归）')
src_play = inspect.getsource(GUI0._maybe_auto_play)
check('E1 _maybe_auto_play 认领块保留',
      "_ako_ans.get('reach')" in src_play and '_schedule_auto_riichi(_ako_tile_key,' in src_play)
check('E2 认领在 type=1 检查之后',
      src_play.index("if 1 not in (op.get('types') or []):") < src_play.index("_ako_ans.get('reach')"))

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')