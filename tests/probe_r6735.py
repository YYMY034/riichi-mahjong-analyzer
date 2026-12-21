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
spec = importlib.util.spec_from_file_location('mlog_gui6735', SRC)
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


def mk_play(ans=None, ans_key='_ako_answer', op_types=(1, 7), hand_n=14, fresh=True):
    o = GUI0.__new__(GUI0)
    o.root = FakeRoot()
    o._auto_play_enabled = True
    o._server_operations = {'types': list(op_types)}
    o._server_operations_ts = 123.0
    o._server_operations_tile = '2m'
    o.player_hands = {'east': [mod.MahjongTile('man', 1)] * hand_n}
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
    o._auto_epoch = 42
    o._auto_riichi_pending_epoch = None
    o._my_riichi_flag = lambda: False
    o._auto_no_schedule_log = lambda *a, **k: diags.append(('NOSCHED', str(a[0] if a else '')))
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
    o._schedule_auto_riichi = lambda tile_key, epoch=None: setattr(o, '_riichi_scheduled', (tile_key, epoch))
    o._fire_auto_play = lambda *a, **k: setattr(o, '_play_fired', a)
    o._ako_answer = ans if ans_key == '_ako_answer' else None
    o._ako_kan_verdict = ans if ans_key == '_ako_kan_verdict' else 'unset'
    o._riichi_scheduled = None
    o._play_fired = None
    o._auto_play_last = None
    return o


print('[A] 常量')
check('A1 开关默认开', getattr(mod, 'AKO_RIICHI_FROM_SUGGEST', None) is True,
      getattr(mod, 'AKO_RIICHI_FROM_SUGGEST', None))

print()
print('[B] _maybe_auto_play 认领 _ako_answer（reach=True）')
diags.clear()
o = mk_play(ans={'reach': True, 'cn': '2万', 'pai': '2m'})
o._maybe_auto_play('2万', fresh=True)
check('B1 reach=True + 权限含7 ⇒ 标记本巡立直并排程、不排普通出牌',
      o._auto_riichi_pending_epoch == 42 and o._riichi_scheduled == ('man|2', 42)
      and o._play_fired is None and o.root.after_calls == [],
      (o._auto_riichi_pending_epoch, o._riichi_scheduled, o.root.after_calls))

print()
print('[C] 非立直建议只排普通出牌')
for label, ans in (('reach=False', {'reach': False, 'cn': '2万'}),
                   ('无建议', None),
                   ('空 cn', {'reach': True, 'cn': ''}),
                   ('乱 cn', {'reach': True, 'cn': 'xyz'})):
    diags.clear()
    o = mk_play(ans=ans)
    o._maybe_auto_play('2万', fresh=True)
    check('C-%s ⇒ 排普通出牌、不立直' % label,
          o._riichi_scheduled is None and o._auto_riichi_pending_epoch is None
          and len(o.root.after_calls) == 1 and o.root.after_calls[0][0] == 1000,
          (o._auto_riichi_pending_epoch, o._riichi_scheduled, o.root.after_calls))

print()
print('[D] 无立直权限 ⇒ 不认领')
o = mk_play(ans={'reach': True, 'cn': '2万'}, op_types=(1,))
o._maybe_auto_play('2万', fresh=True)
check('D1 op 无 7 ⇒ 不排立直、照常普通出牌',
      o._riichi_scheduled is None and len(o.root.after_calls) == 1, o.root.after_calls)

print()
print('[E] 开关关闭 ⇒ 不认领')
mod.AKO_RIICHI_FROM_SUGGEST = False
o = mk_play(ans={'reach': True, 'cn': '2万'})
o._maybe_auto_play('2万', fresh=True)
check('E1 关 ⇒ 排普通出牌', o._riichi_scheduled is None and len(o.root.after_calls) == 1)
mod.AKO_RIICHI_FROM_SUGGEST = True

print()
print('[F] 已有普通出牌排程 ⇒ 不重复立直')
o = mk_play(ans={'reach': True, 'cn': '2万'})
o._auto_play_last = ((42, '2m', '2万'), 9999999999.0)
import time as _time
o._auto_play_last = ((42, '2m', '2万'), _time.time())
o._maybe_auto_play('2万', fresh=True)
check('F1 同巡已排普通出牌时，先认领立直并 return（不双排）',
      o._riichi_scheduled == ('man|2', 42) and o.root.after_calls == [],
      (o._riichi_scheduled, o.root.after_calls))

print()
print('[G] 接线')
src_play = inspect.getsource(GUI0._maybe_auto_play)
check('G1 _maybe_auto_play 认领块在 type=1 检查之后',
      src_play.index("if 1 not in (op.get('types') or []):")
      < src_play.index("_ako_ans.get('reach')")
      < src_play.index("self._schedule_auto_riichi(_ako_tile_key,"))
src_core = open(SRC, encoding='utf-8').read()
check('G2 入口放宽在 riichi_ok 处（r67.36 收窄为仅听牌）',
      ('if riichi_ok or (AKO_RIICHI_FROM_SUGGEST' in src_core)
      or ('_ri_ako_only' in src_core and 'isinstance(_ri, dict)' in src_core))
check('G3 _maybe_auto_riichi 本体未动（ako 分支仍在）',
      "_ako_v = self._ako_consume_answer()" in inspect.getsource(GUI0._maybe_auto_riichi))

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')