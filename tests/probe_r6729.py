import importlib.util
import json
import os
import queue
import sys
import time

os.environ['ZSMJ_AKOCHAN'] = '1'

spec = importlib.util.spec_from_file_location(
    'mlog_guiT', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI

fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, extra)
    if not cond:
        fails.append(name)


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


def ask_obj(round_age, delay, payload=None, kind='tsumo'):
    o = GUI.__new__(GUI)
    o._ako_last_event_kind = kind
    o._ako_tsumo_ts = time.time() - round_age
    o._ako_last_dahai_ts = time.time() - round_age
    o._ako_round_start_ts = time.time() - round_age
    o._ako_ensure_pipe = lambda: True
    o._ako_pipe_write = lambda ev: True
    o._ako_kill_pipe = lambda: None
    o._ako_drain_stale = lambda: 0
    o._ako_ask_timeout_streak = 0
    o._ako_queue = FakeQueue(delay, payload or _ans('2p'))
    return o


def _ans(pai):
    return json.dumps([{'actor': 0, 'pai': pai, 'tsumogiri': False,
                        'type': 'dahai'}])


cases = [
    ('opening expired window waits full timeout', 7.0, 5.5, True),
    ('after opening window still capped', 9.0, 2.0, False),
    ('fresh discard still capped after opening', 20.0, 1.0, False),
]
for name, age, delay, should_wait in cases:
    o = ask_obj(age, delay)
    t0 = time.time()
    r = o._ako_ask()
    dt = time.time() - t0
    if should_wait:
        check(name, dt >= 4.0, 'elapsed=%.2f' % dt)
    elif age >= 20.0:
        check(name, dt <= 1.4, 'elapsed=%.2f' % dt)
    else:
        check(name, dt <= 0.7 and r is None, 'elapsed=%.2f' % dt)

o = ask_obj(0.0, 0.3)
t0 = time.time()
r = o._ako_ask()
dt = time.time() - t0
check('just opened returns fast answer', r is not None and dt < 1.0,
      'elapsed=%.2f' % dt)

import inspect
src = inspect.getsource(GUI._ako_ask)
check('opening exemption wired', '_ako_round_start_ts' in src
      and '_opening' in src)
src2 = inspect.getsource(GUI._ako_on_new_round)
check('round start stamp wired', '_ako_round_start_ts' in src2)
check('opening extra default 8s', mod.AKO_OPENING_EXTRA_S == 8.0)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)