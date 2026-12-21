import importlib.util
import inspect
import json
import os
import queue
import sys
import time

os.environ['ZSMJ_AKOCHAN'] = '1'

spec = importlib.util.spec_from_file_location(
    'mlog_guiS2', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI

fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, extra)
    if not cond:
        fails.append(name)


ANS = json.dumps([{'actor': 0, 'pai': '5s', 'type': 'dahai'}])


class FakeQueue:
    def __init__(self, delay, payload):
        self._delay = delay
        self._payload = payload
        self._done = False

    def get(self, block=True, timeout=None):
        if timeout is None:
            timeout = 5.0
        wait = min(float(timeout), self._delay) if not self._done else 0.0
        if wait > 0:
            time.sleep(wait)
        if not self._done and self._delay <= float(timeout):
            self._done = True
            return self._payload
        raise queue.Empty

    def get_nowait(self):
        raise queue.Empty


def peek_obj(dah_age, delay):
    o = GUI.__new__(GUI)
    o._ako_on = True
    o._ako_last_event_kind = 'dahai'
    o._ako_tsumo_ts = time.time() - 100.0
    o._ako_last_dahai_ts = time.time() - dah_age
    o._ako_ensure_pipe = lambda: True
    o._ako_pipe_write = lambda ev: True
    o._ako_kill_pipe = lambda: None
    o._ako_drain_stale = lambda: 0
    o._ako_queue = FakeQueue(delay, ANS)
    return o


cases = [
    ('fresh discard keeps full budget', 0.2, 0.4, 1.6, 0.35, 2.2),
    ('stale discard capped to window end', 4.4, 0.5, 1.6, 0.12, 0.45),
    ('expired window returns fast', 5.5, 0.4, 1.6, 0.0, 0.25),
]
for name, age, delay, cap, lo, hi in cases:
    o = peek_obj(age, delay)
    t0 = time.time()
    _r = o._ako_peek_reaction(cap)
    dt = time.time() - t0
    check(name, lo <= dt <= hi, 'elapsed=%.2f' % dt)

o = peek_obj(5.5, 0.4)
o._ako_last_event_kind = 'tsumo'
o._ako_tsumo_ts = time.time() - 100.0
t0 = time.time()
r = o._ako_ask()
dt = time.time() - t0
check('expired windows cap discard ask', dt < 0.7 and r is None,
      'elapsed=%.2f' % dt)

src = inspect.getsource(GUI._ako_on_discard)
check('dahai timestamp stamped', '_ako_last_dahai_ts' in src)
src2 = inspect.getsource(GUI._ako_peek_reaction)
check('peek capped by window end', '_win_end + AKOCHAN_WINDOW_S' in src2)
check('no dead peek deadline read', '_ako_peek_deadline' not in src2)
src3 = inspect.getsource(GUI._ako_ask)
check('ask capped by dahai window', '_dah_ceil' in src3)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)