import importlib.util
import inspect
import os
import sys
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6738', SRC)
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
        return 'after-id'


def mk_base(risk=None, raise_risk=False):
    o = GUI0.__new__(GUI0)
    o.root = FakeRoot()
    o._auto_play_enabled = True
    o._auto_epoch = 42
    o._auto_riichi_pending_epoch = None
    o._riichi_scheduled = None
    o._play_fired = None
    o._auto_play_last = None
    o._auto_no_schedule_log = lambda *a, **k: diags.append(('NOSCHED', str(a[0] if a else '')))

    def _eval(tile, known_ct=None):
        if raise_risk:
            raise RuntimeError('boom')
        return dict(risk or {})
    o._evaluate_tile_danger_by_opponent = _eval
    o._schedule_auto_riichi = lambda tile_key, epoch=None: setattr(
        o, '_riichi_scheduled', (tile_key, epoch))
    o._set_riichi_alert = lambda *a, **k: None
    return o


print('[A] 宣言牌危险闸门（helper）')
o = mk_base({'a': 10})
diags.clear()
check('A1 单家危10 ⇒ 拦', o._ako_riichi_decl_too_risky('pin|9') is True
      and any('立直接管否决' in m for t, m in diags), diags[-1:])
o = mk_base({'a': 9, 'b': 9})
check('A2 两家危9 ⇒ 拦', o._ako_riichi_decl_too_risky('pin|9') is True, diags[-1:])
o = mk_base({'a': 9, 'b': 3})
check('A3 只有一家危9 ⇒ 放', o._ako_riichi_decl_too_risky('pin|9') is False)
o = mk_base({'a': 8, 'b': 4})
check('A4 危8 ⇒ 放（只拦极端张）', o._ako_riichi_decl_too_risky('pin|9') is False)
o = mk_base(raise_risk=True)
check('A5 危险评估异常 ⇒ 放（不误杀）', o._ako_riichi_decl_too_risky('pin|9') is False)
o = mk_base({'a': 10})
mod.AKO_RIICHI_DANGER = False
check('A6 env 关 ⇒ 放', o._ako_riichi_decl_too_risky('pin|9') is False
      and getattr(mod, 'AKO_RIICHI_DANGER', None) is False)
mod.AKO_RIICHI_DANGER = True

print()
print('[B] _maybe_auto_play 认领路径')
def mk_play(risk, ans=None):
    o = mk_base(risk)
    o._server_operations = {'types': [1, 7]}
    o._server_operations_ts = 123.0
    o._server_operations_tile = '9p'
    o.player_hands = {'east': [mod.MahjongTile('man', 1)] * 14}
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
    o._my_riichi_flag = lambda: False
    o._auto_diag_throttle = lambda *a, **k: None
    o._auto_diag_switch_off = lambda: None
    o._my_discard_count = lambda: 0
    o._last_can_win = False
    o._kyuushu_verdict = {}
    o._fold_mode_now = False
    o._ako_on = True
    o._ako_gang_vetoed = None
    o._meld_failed_epoch = None
    o._auto_in_replay = lambda: False
    o._replay_play_fresh = lambda: False
    o._auto_injected_this_turn = lambda kind: False
    o._op_signature = lambda op: 'sig'
    o._find_kita_offer = lambda op: None
    o._fire_auto_play = lambda *a, **k: setattr(o, '_play_fired', a)
    o._ako_answer = ans if ans is not None else {'reach': True, 'cn': '9筒', 'pai': '9p'}
    o._ako_kan_verdict = 'unset'
    return o

diags.clear()
o = mk_play({'a': 10})
o._maybe_auto_play('9筒', fresh=True)
check('B1 ako 建议立直 + 宣言牌危10 ⇒ 不排立直、照常排普通出牌',
      o._riichi_scheduled is None and o._auto_riichi_pending_epoch is None
      and len(o.root.after_calls) == 1 and o.root.after_calls[0][0] == 1000,
      (o._riichi_scheduled, o._auto_riichi_pending_epoch, len(o.root.after_calls)))
check('B2 否决留痕', any('立直接管否决' in m for t, m in diags), diags[-2:])

o = mk_play({'a': 4})
diags.clear()
o._maybe_auto_play('9筒', fresh=True)
check('B3 ako 建议立直 + 宣言牌安全 ⇒ 照旧立直、不排普通出牌',
      o._riichi_scheduled == ('pin|9', 42) and o._auto_riichi_pending_epoch == 42
      and o.root.after_calls == [], (o._riichi_scheduled, o.root.after_calls))

o = mk_play({'a': 10})
mod.AKO_RIICHI_DANGER = False
o._maybe_auto_play('9筒', fresh=True)
check('B4 env 关 ⇒ 危10 也照旧立直（回滚开关有效）',
      o._riichi_scheduled == ('pin|9', 42), o._riichi_scheduled)
mod.AKO_RIICHI_DANGER = True

print()
print('[C] _maybe_auto_riichi 的 ako 分支')
def mk_riichi(risk, ans):
    o = mk_base(risk)
    o._ako_consume_answer = lambda: ans
    o._riichi_perm_ok = lambda: True
    o._fold_mode_now = False
    o._auto_answer = None
    return o

ans_reach = {'reach': True, 'type': 'dahai',
             'moves': [{'type': 'dahai', 'pai': '9p'},
                       {'type': 'dahai', 'pai': '9p'}]}
diags.clear()
o = mk_riichi({'a': 10}, ans_reach)
o._maybe_auto_riichi(None)
check('C1 ako 立直 + 危10 ⇒ 不排程、不占本巡',
      o._riichi_scheduled is None and o._auto_riichi_pending_epoch is None
      and o.root.after_calls == [], (o._riichi_scheduled, o.root.after_calls))
check('C2 否决留痕', any('立直接管否决' in m for t, m in diags), diags[-2:])

o = mk_riichi({'a': 4}, ans_reach)
o._maybe_auto_riichi(None)
check('C3 ako 立直 + 安全 ⇒ 正常排程 pin|9',
      o._riichi_scheduled == ('pin|9', 42), o._riichi_scheduled)

o = mk_riichi({'a': 4}, {'reach': False, 'type': 'dahai',
                         'moves': [{'type': 'dahai', 'pai': '3m'}]})
o._maybe_auto_riichi({'verdict': '⚠️谨慎', 'state': 'bad_shape'})
check('C4 ako 不要立直 ⇒ 否决立直（原行为不变）',
      o._riichi_scheduled is None and any('立直否决' in m for t, m in diags), diags[-1:])

print()
print('[D] 本地 ✅ 立直路径不受影响')
o = mk_riichi({'a': 3}, None)
o._ako_consume_answer = lambda: None
o._server_operations = {'types': [1, 7]}
o._auto_no_schedule_log = lambda *a, **k: diags.append(('NOSCHED', str(a[0] if a else '')))
o._maybe_auto_riichi({'verdict': '✅推荐立直', 'state': 'ok',
                      'best_discard': mod.MahjongTile('pin', 9)})
check('D1 本地 ✅ + 安全宣言牌 ⇒ 排程 pin|9',
      o._auto_riichi_pending_epoch == 42 and len(o.root.after_calls) == 1,
      (o._auto_riichi_pending_epoch, o.root.after_calls))
if o.root.after_calls:
    o.root.after_calls[0][1]()
check('D2 排程落地牌正确', o._riichi_scheduled == ('pin|9', 42), o._riichi_scheduled)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')