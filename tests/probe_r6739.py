import importlib.util
import os
import sys
import time
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6739', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))
_MT = mod.MahjongTile


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


class IC(object):
    def __init__(self):
        self.calls = []

    def request_input_operation(self, code, moqie=False, reach=False):
        self.calls.append((code, moqie, reach))
        return 901


class FakeRoot(object):
    def __init__(self):
        self.after_calls = []

    def after(self, ms, fn):
        self.after_calls.append((ms, fn))
        return 'after-id'


def mk(hand=None, op_types=(1,)):
    hand = list(hand or [_MT('man', 1), _MT('sou', 2), _MT('man', 5),
                         _MT('man', 5), _MT('man', 5)])
    while len(hand) % 3 != 2:
        hand.append(_MT('honor', 5))
    o = GUI0.__new__(GUI0)
    o.root = FakeRoot()
    o._auto_play_enabled = True
    o._my_riichi_flag = lambda: False
    o._auto_riichi_pending_epoch = None
    o._auto_epoch = 11
    o._auto_in_replay = lambda: False
    o._auto_injected_this_turn = lambda kind: False
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
    o.player_hands = {'east': hand}
    o._server_operations = {'types': list(op_types)}
    o._last_can_win = False
    o._zhenting_forbidden = []
    o.majsoul_interceptor = IC()
    o._auto_mark_injected = lambda *a, **k: None
    o._my_recent_discards = []
    o._my_discard_count = lambda: 0
    o._schedule_auto_play_verify = lambda *a, **k: None
    o._last_drawn_tile = ''
    o._last_drawn_code = ''
    o._update_work_log = lambda m, *a, **k: None
    o._ako_on = True
    o._kick_play_done = None
    o._ako_post_meld_answer = None
    o._ako_kick_override = None
    return o


print('[A] _fire_auto_play 同 epoch 回收 kick 的最终牌')
o = mk()
o._ako_kick_override = {'epoch': 11, 'cn': '2条', 'ts': time.time()}
diags.clear()
o._fire_auto_play('1万', epoch=11)
check('A1 本地排 1万 + kick 钉了 2条 ⇒ 实际发 2s',
      o.majsoul_interceptor.calls == [('2s', False, False)],
      o.majsoul_interceptor.calls)
check('A2 回收留痕', any('补打竞速回收' in m for t, m in diags), diags[-2:])
check('A3 用掉即清（不会污染下一巡）', o._ako_kick_override is None,
      o._ako_kick_override)

o = mk()
diags.clear()
o._fire_auto_play('1万', epoch=11)
check('A4 无 override ⇒ 照常发 1m',
      o.majsoul_interceptor.calls == [('1m', False, False)],
      o.majsoul_interceptor.calls)
check('A5 无 override 不打回收日志', not any('补打竞速回收' in m for t, m in diags))

o = mk()
o._ako_kick_override = {'epoch': 10, 'cn': '2条', 'ts': time.time()}
o._fire_auto_play('1万', epoch=11)
check('A6 override 是上一巡（epoch 不同）⇒ 不发 2s、照常发 1m',
      o.majsoul_interceptor.calls == [('1m', False, False)],
      o.majsoul_interceptor.calls)

o = mk(hand=[_MT('man', 1), _MT('man', 5), _MT('man', 5), _MT('man', 5),
             _MT('man', 5)])
o._ako_kick_override = {'epoch': 11, 'cn': '2条', 'ts': time.time()}
o._fire_auto_play('1万', epoch=11)
check('A7 override 的牌不在手里 ⇒ 不换、照常发 1m',
      o.majsoul_interceptor.calls == [('1m', False, False)],
      o.majsoul_interceptor.calls)

o = mk()
o._ako_kick_override = {'epoch': 11, 'cn': '1万', 'ts': time.time()}
diags.clear()
o._fire_auto_play('1万', epoch=11)
check('A8 override 与排程同牌 ⇒ 不重复换、不打回收日志',
      o.majsoul_interceptor.calls == [('1m', False, False)]
      and not any('补打竞速回收' in m for t, m in diags),
      o.majsoul_interceptor.calls)

print()
print('[B] _kick_play_after_meld 排程前钉 override')
diags.clear()
o = mk()
o._ako_post_meld_answer = {'cn': '2条'}
o._last_play_candidate = ('2条', 11, 13)
o._kick_play_after_meld(2, 11)
check('B1 吃/碰落地 + ako 后续打 ⇒ override={epoch:11, cn:2条} 且排了一发',
      o._ako_kick_override == {'epoch': 11, 'cn': '2条',
                               'ts': o._ako_kick_override['ts']}
      and len(o.root.after_calls) == 1, (o._ako_kick_override, o.root.after_calls))
check('B2 原「补打接管」日志仍在',
      any('补打接管' in m for t, m in diags), diags[-2:])

diags.clear()
o = mk()
o._ako_post_meld_answer = {'cn': '2条'}
o._last_play_candidate = ('1万', 11, 13)
o._last_danger_map = (11, {'2条': 9, '1万': 2})
o._kick_play_after_meld(2, 11)
check('B3 r67.22 安全否决仍优先：ako 2条危9 vs 候选 1万危2 ⇒ 钉的是 1万',
      o._ako_kick_override and o._ako_kick_override.get('cn') == '1万',
      o._ako_kick_override)
check('B4 否决留痕、且不冒充「补打接管」',
      any('补打安全否决' in m for t, m in diags)
      and not any('补打接管' in m for t, m in diags), diags[-2:])

diags.clear()
o = mk()
o._ako_post_meld_answer = None
o._last_play_candidate = ('1万', 11, 13)
o._ako_ask = lambda ranked=False: {'pai': '2s'}
o._kick_play_after_meld(2, 11)
check('B5 无缓存、现场问 ako ⇒ 钉 override=2条 并排程',
      o._ako_kick_override and o._ako_kick_override.get('cn') == '2条'
      and len(o.root.after_calls) == 1,
      (o._ako_kick_override, o.root.after_calls))
check('B6 换问留痕', any('补打换问' in m for t, m in diags), diags[-2:])

print()
print('[C] 摸牌清 override')
o = mk()
o._ako_kick_override = {'epoch': 11, 'cn': '2条', 'ts': time.time()}
o._ako_feed = lambda ev: None
o._ako_feed_tsumo('3m')
check('C1 _ako_feed_tsumo 清掉上一巡的 override', o._ako_kick_override is None,
      o._ako_kick_override)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')