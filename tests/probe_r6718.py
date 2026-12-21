import importlib.util
import queue
import sys
import time

spec = importlib.util.spec_from_file_location(
    'mlog_guiK', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.AKOCHAN_TIMEOUT_S = 1.0
mod.AKOCHAN_WINDOW_S = 2.0
mod.AKOCHAN_ASK_MIN_S = 0.8
GUI = mod.CompleteMahjongRecordEnhancedGUI

fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, extra)
    if not cond:
        fails.append(name)


def make_obj(age):
    o = GUI.__new__(GUI)
    o._ako_on = True
    o._ako_last_event_kind = 'tsumo'
    o._ako_ensure_pipe = lambda: True
    o._ako_queue = queue.Queue()
    o._ako_tsumo_ts = time.time() - age
    o._ako_ask_timeout_streak = 0
    o._ako_pipe_write = lambda ev: True
    o._ako_kill_pipe = lambda: None
    return o


cases = [
    ('slow analysis gets 0.5s (was 0.05)', 1.5, 0.45, 0.9),
    ('fast analysis floor 0.8s from ask', 0.5, 0.75, 1.2),
    ('window ceiling caps at tsumo+2.0', 1.9, 0.08, 0.35),
    ('dead window emergency 0.3s', 2.5, 0.25, 0.6),
]
for name, age, lo, hi in cases:
    o = make_obj(age)
    t0 = time.time()
    v = o._ako_ask()
    dt = time.time() - t0
    check(name, v is None and lo <= dt <= hi,
          'elapsed=%.2f' % dt)

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)
