import importlib.util
import os
import queue
import sys
import time

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6761', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []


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


def mk_ask(pipe_age):
    o = GUI0.__new__(GUI0)
    o._ako_last_event_kind = 'tsumo'
    o._ako_ensure_pipe = lambda: True
    o._ako_queue = FakeQ()
    o._ako_tsumo_ts = 0
    o._ako_last_dahai_ts = 0
    o._ako_round_start_ts = 0
    o._ako_pipe_write = lambda ev: True
    o._ako_drain_stale = lambda: 0
    o._ako_kill_pipe = lambda: None
    o._ako_last_msg_ts = 0.0
    o._ako_ask_timeout_streak = 0
    o._ako_pipe_start_ts = time.time() - pipe_age
    return o


_t, _m, _s = mod.AKOCHAN_TIMEOUT_S, mod.AKOCHAN_ASK_MIN_S, mod.AKO_RANKED_SLICE_S
_g, _w0 = mod.AKO_COLD_ASK_GRACE_S, mod.AKO_COLD_ASK_WAIT_S
mod.AKOCHAN_TIMEOUT_S = 0.2
mod.AKOCHAN_ASK_MIN_S = 0.01
mod.AKO_RANKED_SLICE_S = 0.08
mod.AKO_COLD_ASK_GRACE_S = 3.0
mod.AKO_COLD_ASK_WAIT_S = 0.05

print('[A] 冷启动首问只等 1.5s（测试用 0.05s），不耗光计时')
o = mk_ask(0.2)
o._ako_ask(ranked=False)
cold_t = o._ako_queue.timeouts[-1]
check('A1 管道刚起 0.2s ⇒ 首问等待被压到冷启动上限', cold_t <= 0.07, cold_t)

o = mk_ask(10.0)
o._ako_ask(ranked=False)
warm_t = o._ako_queue.timeouts[-1]
check('A2 管道已 10s ⇒ 用完整窗口', warm_t >= 0.15, warm_t)

o = mk_ask(0.2)
o._ako_ask(ranked=True)
cold_r = o._ako_queue.timeouts[-1]
check('A3 冷启动 + ranked ⇒ 取 slice/cold 更小者', cold_r <= 0.07, cold_r)

o = mk_ask(10.0)
o._ako_ask(ranked=True)
warm_r = o._ako_queue.timeouts[-1]
check('A4 热管道 + ranked ⇒ 仍是 slice 0.08s', 0.06 <= warm_r <= 0.1, warm_r)

_w = mod.AKO_COLD_ASK_WAIT_S
mod.AKO_COLD_ASK_WAIT_S = 0
o = mk_ask(0.2)
o._ako_ask(ranked=False)
check('A5 env=0 关冷启动保护 ⇒ 完整窗口', o._ako_queue.timeouts[-1] >= 0.15,
      o._ako_queue.timeouts[-1])
mod.AKO_COLD_ASK_WAIT_S = _w0
mod.AKO_COLD_ASK_GRACE_S = _g

for _n, _v in (('AKOCHAN_TIMEOUT_S', _t), ('AKOCHAN_ASK_MIN_S', _m),
               ('AKO_RANKED_SLICE_S', _s)):
    setattr(mod, _n, _v)

print()
print('[B] 预热完主动起管道')
src = open(SRC, encoding='utf-8').read()
check('B1 预热结束块里有 ensure_pipe',
      "[AKO] 东1局预热结束" in src
      and src.find("self._ako_ensure_pipe()", src.find("[AKO] 东1局预热结束")) > 0)
check('B2 已有管道不重复起',
      "if getattr(self, '_ako_popen', None) is None:" in src)
check('B3 冷启动常量默认 3.0/1.5',
      getattr(mod, 'AKO_COLD_ASK_GRACE_S', None) == 3.0
      and getattr(mod, 'AKO_COLD_ASK_WAIT_S', None) == 1.5)
check('B4 冷启动上限在 deadline 之前',
      src.find('AKO_COLD_ASK_WAIT_S') < src.find('deadline = min(deadline, _now + float(max_wait))'))

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
