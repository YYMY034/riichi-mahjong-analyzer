import importlib.util, types, sys

spec = importlib.util.spec_from_file_location('main_mod', '日麻记牌器增强版.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
cls = mod.CompleteMahjongRecordEnhancedGUI

def mk_gui(riichi_players, riichi_declared, riichi_turn=None):
    g = object.__new__(cls)
    g.riichi_players = set(riichi_players)
    g._riichi_turn = dict(riichi_turn or {})
    g.majsoul_game_state = types.SimpleNamespace(riichi_declared=dict(riichi_declared))
    g._build_abs_to_relative_seat_map = lambda: {0: 'south', 1: 'east', 2: 'north', 3: 'west'}
    return g

g1 = mk_gui({0}, {0: False, 1: False, 2: False, 3: False}, {'south': 7})
rem1 = g1._prune_stale_riichi_from_state()
assert rem1 == [0], rem1
assert g1.riichi_players == set(), g1.riichi_players
assert g1._riichi_turn == {}, g1._riichi_turn

g2 = mk_gui({0, 2}, {0: False, 1: False, 2: True, 3: False}, {'south': 7, 'north': 5})
rem2 = g2._prune_stale_riichi_from_state()
assert rem2 == [0], rem2
assert g2.riichi_players == {2}, g2.riichi_players
assert g2._riichi_turn == {'north': 5}, g2._riichi_turn

g3 = mk_gui({0}, {}, {'south': 7})
rem3 = g3._prune_stale_riichi_from_state()
assert rem3 == [], rem3
assert g3.riichi_players == {0}, g3.riichi_players

g4 = mk_gui({1}, {0: False, 1: True, 2: True, 3: False}, {'east': 4})
rem4 = g4._prune_stale_riichi_from_state()
assert rem4 == [], rem4
assert g4.riichi_players == {1}, g4.riichi_players
add4 = g4._reconcile_riichi_from_state()
assert add4 == [2], add4
assert g4.riichi_players == {1, 2}, g4.riichi_players

print('PROBE_R6774: 4/4 PASS')
