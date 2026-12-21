import importlib.util
import os
import sys
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6751', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))
mod.AKOCHAN_LIVE = True
mod.AKOCHAN_MELD_LIVE = True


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


def mk(ans, risk=None):
    o = GUI0.__new__(GUI0)
    o.root = FakeRoot()
    o._auto_play_enabled = True
    o._fold_mode_now = False
    o._auto_epoch = 42
    o._riichi_scheduled = None
    o._schedule_auto_riichi = lambda tile_key, epoch=None: setattr(
        o, '_riichi_scheduled', (tile_key, epoch))
    o._set_riichi_alert = lambda *a, **k: None
    o._ako_consume_answer = lambda: ans
    o._riichi_perm_ok = lambda: True
    o._auto_no_schedule_log = lambda *a, **k: diags.append(
        ('NOSCHED', str(a[0] if a else '')))
    o._evaluate_tile_danger_by_opponent = lambda t, known_ct=None: dict(
        risk or {})
    return o


print('[A] ako reach 答案的宣言牌取 pai 字段（r67.51）')
diags.clear()
o = mk({'reach': True, 'pai': '9p'})
o._maybe_auto_riichi(None)
check('A1 reach + pai=9p（无 moves）⇒ 排程 pin|9，不再“宣言牌缺失”',
      o._riichi_scheduled == ('pin|9', 42), o._riichi_scheduled)
check('A2 日志宣言牌 pin|9', any('宣言牌 pin|9' in m for t, m in diags),
      diags[:2])

diags.clear()
o = mk({'reach': True, 'pai': '9p',
        'moves': [{'type': 'reach'}, {'type': 'dahai', 'pai': '9p'}]})
o._maybe_auto_riichi(None)
check('A3 moves[1] 完整时行为不变', o._riichi_scheduled == ('pin|9', 42),
      o._riichi_scheduled)

diags.clear()
o = mk({'reach': True})
o._maybe_auto_riichi(None)
check('A4 真没宣言牌 ⇒ 仍落回本地白名单门（不排程）',
      o._riichi_scheduled is None
      and any('宣言牌缺失' in m for t, m in diags),
      (o._riichi_scheduled, diags[:2]))

diags.clear()
o = mk({'reach': True, 'pai': '9p'}, risk={'north': 10})
o._maybe_auto_riichi(None)
check('A5 r67.38 危险闸仍生效：pai=9p 危10 ⇒ 不立直',
      o._riichi_scheduled is None
      and any('立直接管否决' in m for t, m in diags),
      (o._riichi_scheduled, diags[:3]))

print()
print('[B] 接线')
src = open(SRC, encoding='utf-8').read()
check('B1 取 pai 回落',
      "else _ako_v.get('pai'))" in src and "_ako_d_pai" in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')