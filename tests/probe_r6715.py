import importlib.util
import queue
import sys
import time

spec = importlib.util.spec_from_file_location(
    'mlog_guiE', r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.AKOCHAN_TIMEOUT_S = 0.15
GUI = mod.CompleteMahjongRecordEnhancedGUI

fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, extra)
    if not cond:
        fails.append(name)


def make_obj():
    o = GUI.__new__(GUI)
    o._ako_on = True
    o._ako_last_event_kind = 'tsumo'
    o._ako_ensure_pipe = lambda: True
    o._ako_queue = queue.Queue()
    o._ako_tsumo_ts = time.time()
    o._ako_ask_timeout_streak = 0
    writes = []
    o._ako_pipe_write = lambda ev: (writes.append(ev) or True)
    kills = []
    o._ako_kill_pipe = lambda: kills.append(1)
    o._ako_write = writes
    o._ako_kills = kills
    return o


ASK = {'type': '__ask'}

o = make_obj()
o._ako_queue.put('old-stale-line')
verdict = o._ako_ask()
check('timeout drains stale and skips rebuild',
      verdict is None and o._ako_write == [ASK] and not o._ako_kills
      and o._ako_ask_timeout_streak == 1)
check('stale line consumed from queue', o._ako_queue.empty())

o2 = make_obj()
o2._ako_queue.put('old-stale')
o2._ako_ask()
o2._ako_tsumo_ts = time.time()
import threading as _th
_th.Timer(0.03, lambda: o2._ako_queue.put(
    '[{"type":"dahai","pai":"1m"}]')).start()
v = o2._ako_ask()
check('fresh answer after drain consumed', v is not None
      and v.get('pai') == '1m')
check('no kill on healthy path', not o2._ako_kills)
check('streak reset on success', o2._ako_ask_timeout_streak == 0)

o3 = make_obj()
for i in range(3):
    o3._ako_ask()
check('ladder rebuilds on 3rd consecutive timeout',
      len(o3._ako_kills) == 1 and o3._ako_ask_timeout_streak == 0)

o4 = make_obj()
o4._ako_ask()
o4._ako_ask()
o4._ako_queue.put('garbage-not-json')
o4._ako_ask()
check('bad json still kills pipe', len(o4._ako_kills) == 1)

o5 = make_obj()
o5._ako_last_event_kind = 'dahai'
o5._ako_queue.put('stale-meld-line')
o5._ako_peek_reaction(0.05)
check('peek drains stale before ask', o5._ako_queue.empty()
      and not o5._ako_kills)
_th.Timer(0.03, lambda: o5._ako_queue.put(
    '[{"type":"none","moves":[]}]')).start()
v5 = o5._ako_peek_reaction(0.2)
check('peek consumes fresh answer', v5 is not None
      and v5.get('type') == 'none')

print('RESULT', 'ALL_PASS' if not fails else 'FAILS=%s' % fails)
sys.exit(0 if not fails else 1)
