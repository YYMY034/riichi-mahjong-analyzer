import importlib.util
import os
import queue
import sys
import time

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6757', SRC)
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


class FakeQ:
    def __init__(self):
        self.timeouts = []

    def get(self, timeout=None):
        self.timeouts.append(timeout)
        raise queue.Empty

    def get_nowait(self):
        raise queue.Empty


def mk_ask():
    o = GUI0.__new__(GUI0)
    o._ako_last_event_kind = 'tsumo'
    o._ako_ensure_pipe = lambda: True
    o._ako_queue = FakeQ()
    o._ako_tsumo_ts = 0
    o._ako_last_dahai_ts = 0
    o._ako_round_start_ts = 0
    o._ako_pipe_write = lambda ev: True
    o._ako_drain_stale = lambda: 0
    o._ako_killed = []
    o._ako_kill_pipe = lambda: o._ako_killed.append(time.time())
    o._ako_last_msg_ts = time.time()
    o._ako_ask_timeout_streak = 0
    return o


_t, _w, _m, _s = (mod.AKOCHAN_TIMEOUT_S, mod.AKOCHAN_WINDOW_S,
                  mod.AKOCHAN_ASK_MIN_S, mod.AKO_RANKED_SLICE_S)
mod.AKOCHAN_TIMEOUT_S = 0.2
mod.AKOCHAN_WINDOW_S = 10.0
mod.AKOCHAN_ASK_MIN_S = 0.01
mod.AKO_RANKED_SLICE_S = 0.05

print('[A] ranked 全排序只吃切片，留时间给 __ask 回落')
o = mk_ask()
r = o._ako_ask(ranked=True)
rt = o._ako_queue.timeouts[-1]
o2 = mk_ask()
r2 = o2._ako_ask(ranked=False)
ut = o2._ako_queue.timeouts[-1]
check('A1 ranked 首问超时被切到 0.05s 量级', r is None and rt <= 0.09, rt)
check('A2 unranked 回落仍有完整 0.2s 窗口', r2 is None and ut >= 0.15, ut)
check('A3 ranked 等待 < unranked 等待', rt < ut, (rt, ut))

print()
print('[B] 连续超时：管道活着不重建，完全静默才重建')
mod.AKOCHAN_TIMEOUT_S = 0.05
mod.AKOCHAN_ASK_MIN_S = 0.01
o = mk_ask()
o._ako_last_msg_ts = time.time()
for _ in range(3):
    o._ako_ask(ranked=False)
check('B1 活着（最后响应 0 秒前）⇒ 不 kill',
      len(o._ako_killed) == 0
      and any('仍活着' in m for t, m in diags), (o._ako_killed, diags[-1:]))

diags.clear()
o = mk_ask()
o._ako_last_msg_ts = time.time() - 60
for _ in range(3):
    o._ako_ask(ranked=False)
check('B2 静默 60 秒 ⇒ kill 并留重建日志',
      len(o._ako_killed) == 1
      and any('无响应' in m and '重建' in m for t, m in diags), (o._ako_killed, diags[-1:]))

diags.clear()
o = mk_ask()
o._ako_last_msg_ts = 0.0
for _ in range(3):
    o._ako_ask(ranked=False)
check('B3 从没响应过 ⇒ kill', len(o._ako_killed) == 1
      and any('无响应' in m for t, m in diags), o._ako_killed)

diags.clear()
o = mk_ask()
o._ako_last_msg_ts = 0.0
o._ako_pipe_start_ts = time.time() - 5
for _ in range(3):
    o._ako_ask(ranked=False)
check('B4 管道刚启动 5 秒、还没首响 ⇒ 不重建',
      len(o._ako_killed) == 0
      and any('刚启动' in m for t, m in diags), (o._ako_killed, diags[-1:]))

for _n, _v in (('AKOCHAN_TIMEOUT_S', _t), ('AKOCHAN_WINDOW_S', _w),
               ('AKOCHAN_ASK_MIN_S', _m), ('AKO_RANKED_SLICE_S', _s)):
    setattr(mod, _n, _v)

print()
print('[C] 断线重连 N 次未恢复 ⇒ 重载页面（F5）')


def mk_watch(tries=1, reload_after=2, reload_ts=0.0):
    o = GUI0.__new__(GUI0)
    o._in_game = True
    o._last_game_msg_ts = time.time() - 200
    o._reconnect_tries = tries
    o._reconnect_last_try_ts = time.time() - 20
    o._reconnect_reload_ts = reload_ts
    o._reconnect_relaunch_ts = 0
    o._auto_diag_throttle = lambda *a, **k: diags.append(
        (k.get('tag', 'MATCH'), a[1] if len(a) > 1 else ''))
    o._update_work_log = lambda m: None
    calls = []

    class FakeIC:
        def _is_browser_alive(self):
            return True

        def request_canvas_click(self, rx, ry, tag='reconnect'):
            return True

        def reload_page_for_resync(self, min_interval=20.0):
            calls.append(min_interval)
            return 77

    o.majsoul_interceptor = FakeIC()
    mod.RECONNECT_RELOAD_AFTER = reload_after
    mod.RECONNECT_RELOAD_GAP_S = 30.0
    return o, calls


diags.clear()
o, calls = mk_watch(tries=1)
o._handle_frozen_game(200, 14)
check('C1 第 2 次点击未恢复 ⇒ 重载页面', len(calls) == 1 and calls[0] == 30.0
      and any('重载雀魂页面' in m for t, m in diags), (calls, diags[-2:]))

diags.clear()
o, calls = mk_watch(tries=0)
o._handle_frozen_game(200, 14)
check('C2 第 1 次点击 ⇒ 先不重载', len(calls) == 0, calls)

diags.clear()
o, calls = mk_watch(tries=1, reload_after=0)
o._handle_frozen_game(200, 14)
check('C3 env=0 关掉重载', len(calls) == 0, calls)

diags.clear()
o, calls = mk_watch(tries=1, reload_ts=time.time() - 10)
o._handle_frozen_game(200, 14)
check('C4 30 秒冷却内不重复重载', len(calls) == 0, calls)

print()
print('[D] 接线')
src = open(SRC, encoding='utf-8').read()
check('D1 切片常量存在', 'AKO_RANKED_SLICE_S' in src
      and 'ZSMJ_AKO_RANKED_SLICE' in src)
check('D2 存活判据常量存在', 'AKO_PIPE_STALE_S' in src)
check('D3 超时分支看 _ako_last_msg_ts', '_ako_last_msg_ts' in src
      and '仍活着' in src)
check('D4 读线程打时间戳', 'self._ako_last_msg_ts = time.time()' in src)
check('D5 看门狗调 reload_page_for_resync',
      'reload_page_for_resync(' in src
      and 'RECONNECT_RELOAD_AFTER' in src)
check('D6 默认 2 次/0.0/30/30',
      getattr(mod, 'RECONNECT_RELOAD_AFTER', None) == 2
      and getattr(mod, 'AKO_RANKED_SLICE_S', None) == 0.0
      and getattr(mod, 'AKO_PIPE_STALE_S', None) == 30.0
      and getattr(mod, 'RECONNECT_RELOAD_GAP_S', None) == 30.0)
check('D7 旧 %d 未格式化日志已消失',
      "连续 %d 次裁决超时 ⇒ 重建管道', tag='AKO'" not in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
