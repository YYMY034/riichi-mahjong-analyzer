import importlib.util, queue, json, time

spec = importlib.util.spec_from_file_location('main_mod', '日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
cls = mod.CompleteMahjongRecordEnhancedGUI

def mk_gui():
    g = object.__new__(cls)
    g._ako_on = True
    g._ako_my_abs = 1
    g._ako_record = []
    g._ako_doras_fed = []
    g._ako_pending = False
    g._ako_answer = None
    g._ako_last_dahai_ts = 12345.0
    g._ako_tsumo_ts = 0.0
    g._ako_queue = queue.Queue()
    g._ako_pipe_write = lambda ev: True
    g._ako_ensure_pipe = lambda: True
    g._ako_drain_stale = lambda: None
    g._ako_sync_doras = lambda gd: None
    return g

g1 = mk_gui()
g1._ako_on_meld({'seat': 1, 'meld_type': 1, 'tiles': ['9m', '9m', '9m'], 'froms': [1, 1, 0]})
assert g1._ako_last_event_kind == 'pon'
assert g1._ako_last_event_actor == 0
assert g1._ako_pending is True
assert g1._ako_last_dahai_ts == 0
g1._ako_queue.put(json.dumps([{'type': 'dahai', 'actor': 0, 'pai': '5m', 'tsumogiri': False}]))
ans1 = g1._ako_ask(ranked=False)
assert ans1 and ans1['pai'] == '5m', ans1

g2 = mk_gui()
g2._ako_on_meld({'seat': 1, 'meld_type': 0, 'tiles': ['2s', '3s', '4s'], 'froms': [0, 1, 1]})
assert g2._ako_last_event_kind == 'chi'
assert g2._ako_last_event_actor == 0
assert g2._ako_pending is True
g2._ako_queue.put(json.dumps([{'type': 'dahai', 'actor': 0, 'pai': '6p', 'tsumogiri': False}]))
ans2 = g2._ako_ask(ranked=False)
assert ans2 and ans2['pai'] == '6p', ans2

g3 = mk_gui()
g3._ako_on_meld({'seat': 1, 'meld_type': 2, 'tiles': ['1m', '1m', '1m', '1m'], 'froms': [1, 1, 1, 0]})
assert g3._ako_last_event_kind == 'daiminkan'
assert g3._ako_pending is False
assert g3._ako_ask(ranked=False) is None

g4 = mk_gui()
g4._ako_on_meld({'seat': 2, 'meld_type': 1, 'tiles': ['7m', '7m', '7m'], 'froms': [2, 2, 0]})
assert g4._ako_last_event_kind == 'pon'
assert g4._ako_last_event_actor == 1
assert g4._ako_pending is False
assert g4._ako_ask(ranked=False) is None

g5 = mk_gui()
g5._ako_on_meld({'seat': 2, 'meld_type': 0, 'tiles': ['5p', '6p', '7p'], 'froms': [1, 2, 2]})
assert g5._ako_last_event_kind == 'chi'
assert g5._ako_last_event_actor == 1
assert g5._ako_ask(ranked=False) is None

print('PROBE_R6775: 5/5 PASS')
