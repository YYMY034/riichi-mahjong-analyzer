# -*- coding: utf-8 -*-
"""r67.00 探针：akochan 接入——收集器 record 格式 + pipe 覆盖/回退 + 真引擎冒烟。"""
import io
import json
import os
import shutil
import sys
import tempfile
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import subprocess as _sp
_real_popen = _sp.Popen


def _popen_patch(cmd, *a, **k):
    try:
        cmd = list(cmd)
        if cmd and str(cmd[0]).lower().endswith('.py'):
            cmd = [sys.executable] + cmd
    except Exception:
        pass
    return _real_popen(cmd, *a, **k)


_sp.Popen = _popen_patch

import importlib.util
_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
G = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile

mod.AKOCHAN_LIVE = True
_AKO_ORIG = (mod.AKOCHAN_BIN, mod.AKOCHAN_DIR, mod.AKOCHAN_TIMEOUT_S)


class TM(object):
    def get_my_position(self):
        return 'east'


def mk_akochan_stub(tmpd):
    stub_py = os.path.join(tmpd, 'ako_stub.py')
    dump_path = os.path.join(tmpd, 'stub_dump.txt')
    BS = chr(92)
    NL = BS + 'n'
    L = []

    def w(s):
        L.append(s)

    w('import json, os, sys, time')
    w('dump = os.environ.get("AKO_STUB_DUMP", "")')
    w('mode = os.environ.get("AKO_STUB_MODE", "ok")')
    w('pai = os.environ.get("AKO_STUB_PAI", "5s")')
    w('meld = os.environ.get("AKO_STUB_MELD", "none")')
    w('tsumo_mode = os.environ.get("AKO_STUB_TSUMO", "dahai")')
    w('delay = float(os.environ.get("AKO_STUB_DELAY", "0"))')
    w('last_t = None')
    w('for line in iter(sys.stdin.readline, ""):')
    w('    line = line.strip()')
    w('    if not line:')
    w('        continue')
    w('    if dump:')
    w('        with open(dump, "a", encoding="utf-8") as df:')
    w('            df.write(line + "' + NL + '")')
    w('    try:')
    w('        ev = json.loads(line)')
    w('    except Exception:')
    w('        continue')
    w('    t = ev.get("type")')
    w('    a = ev.get("actor", -1)')
    w('    if t == "tsumo":')
    w('        last_t = "tsumo"')
    w('    elif t in ("dahai", "kakan"):')
    w('        last_t = t')
    w('        last_a = a')
    w('    if t != "__ask":')
    w('        continue')
    w('    if delay:')
    w('        time.sleep(delay)')
    w('    if mode == "garbage":')
    w('        sys.stdout.write("not-json' + NL + '")')
    w('    elif last_t == "tsumo" and tsumo_mode == "reach":')
    w('        sys.stdout.write(json.dumps([{"actor": 0, "type": "reach"}, '
      '{"actor": 0, "pai": "4s", "tsumogiri": False, "type": "dahai"}], '
      'separators=(",", ":")) + "' + NL + '")')
    w('    elif last_t == "tsumo" and tsumo_mode == "ankan":')
    w('        sys.stdout.write(json.dumps([{"actor": 0, "type": "ankan", '
      '"consumed": ["1m", "1m", "1m", "1m"]}], separators=(",", ":")) + "' + NL + '")')
    w('    elif last_t == "tsumo":')
    w('        sys.stdout.write(json.dumps([{"actor": 0, "pai": pai, '
      '"tsumogiri": False, "type": "dahai"}], separators=(",", ":")) + "' + NL + '")')
    w('    elif meld == "pon":')
    w('        sys.stdout.write(json.dumps([{"actor": 0, "type": "pon", '
      '"target": 1, "pai": "5m", "consumed": ["5m", "5m"]}, '
      '{"actor": 0, "pai": "5m", "tsumogiri": False, "type": "dahai"}], '
      'separators=(",", ":")) + "' + NL + '")')
    w('    elif meld == "chi":')
    w('        sys.stdout.write(json.dumps([{"actor": 0, "type": "chi", '
      '"target": 1, "pai": "8s", "consumed": ["6s", "7s"]}], '
      'separators=(",", ":")) + "' + NL + '")')
    w('    elif meld == "daiminkan":')
    w('        sys.stdout.write(json.dumps([{"actor": 0, "type": "daiminkan", '
      '"target": 1, "pai": "5m", "consumed": ["5m", "5m", "5m"]}], '
      'separators=(",", ":")) + "' + NL + '")')
    w('    else:')
    w('        sys.stdout.write(json.dumps([{"actor": 0, "type": "none"}], '
      'separators=(",", ":")) + "' + NL + '")')
    w('    sys.stdout.flush()')
    with open(stub_py, 'w', encoding='utf-8') as f:
        f.write(chr(10).join(L) + chr(10))
    return stub_py, dump_path

def bare():
    g = G.__new__(G)
    g.majsoul_game_state = None
    g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    g.turn_manager = TM()
    g.player_count = 4
    g.is_sanma = False
    g._auto_epoch = 5
    g.riichi_players = set()
    return g


NR = {'type': 'new_round', 'chang': 0, 'ju': 1, 'dealer': 1, 'ben': 0,
      'liqibang': 0, 'left_tile_count': 70,
      'scores': [25000, 25000, 25000, 25000],
      'tiles': ['1m', '5p', '0s', '3m', '4m', '6p', '7s', '1z', '2z',
                '5z', '6z', '7z', '4p'],
      'doras': ['2z'], 'player_count': 4, 'is_sanma': False, 'my_seat': 0}

print('[A] 收集器 record 格式')
a = bare()
a._ako_observe(NR)
rec = getattr(a, '_ako_record', [])
chk('A1 start_kyoku 字段', len(rec) == 1 and rec[0]['type'] == 'start_kyoku'
    and rec[0]['bakaze'] == 'E' and rec[0]['kyoku'] == 2
    and rec[0]['oya'] == 1 and rec[0]['honba'] == 0 and rec[0]['kyotaku'] == 0,
    rec)
chk('A2 scores 按相对座重排', rec[0]['scores'] == [25000, 25000, 25000, 25000],
    rec[0].get('scores'))
chk('A3 起手 13 张掩码 tehais + 红5', rec[0]['tehais'][0][:3] == ['1m', '5p', '5sr']
    and len(rec[0]['tehais'][0]) == 13 and rec[0]['tehais'][1] == ['?'] * 13,
    rec[0].get('tehais'))
chk('A4 dora_marker 首指示', rec[0]['dora_marker'] == 'S', rec[0].get('dora_marker'))

a._ako_observe({'type': 'deal', 'seat': 0, 'tile': '9s', 'doras': ['2z']})
chk('A5 我的摸牌 → tsumo actor0', rec[-1] == {'type': 'tsumo', 'actor': 0,
                                              'pai': '9s'} and a._ako_pending,
    rec[-1])

a._ako_observe({'type': 'discard', 'seat': 1, 'tile': '3s', 'moqie': True})
chk('A6 对手摸切 dahai rel=1',
    rec[-1] == {'type': 'dahai', 'actor': 1, 'pai': '3s', 'tsumogiri': True},
    rec[-1])

a._ako_observe({'type': 'discard', 'seat': 0, 'tile': '1z', 'is_liqi': True})
chk('A7 我立直三连事件',
    [e['type'] for e in rec[-3:]] == ['reach', 'dahai', 'reach_accepted']
    and not a._ako_pending, [e['type'] for e in rec[-3:]])

a._ako_observe({'type': 'meld', 'seat': 2,
                'tiles': ['5m', '5m', '5m'], 'froms': [3, 2, 2],
                'meld_type': 1})
chk('A8 对手碰 pai/target/consumed',
    rec[-1] == {'type': 'pon', 'actor': 2, 'target': 3, 'pai': '5m',
                'consumed': ['5m', '5m']}, rec[-1])

a._ako_observe({'type': 'gang', 'seat': 3, 'tile': '7z', 'meld_type': 3})
chk('A9 对手暗杠 4 张', rec[-1] == {'type': 'ankan', 'actor': 3,
                                    'consumed': ['C', 'C', 'C', 'C']}, rec[-1])

a._ako_observe({'type': 'gang', 'seat': 3, 'tile': '7z', 'meld_type': 2,
                'doras': ['2z', '7z']})
chk('A10 对手加杠 kakan+新宝牌',
    rec[-1] == {'type': 'kakan', 'actor': 3, 'pai': 'C',
                'consumed': ['C', 'C', 'C']}
    and any(e.get('type') == 'dora' and e.get('dora_marker') == 'C'
            for e in rec[-3:]), rec[-1])

a._ako_observe({'type': 'sync', 'game_restore': {'actions': [1]}})
chk('A11 sync 由 _ako_on_sync_rebuild 处理（observe 不再直接停用）',
    a._ako_on is True)

b = bare()
nr_sanma = dict(NR)
nr_sanma['is_sanma'] = True
nr_sanma['player_count'] = 3
nr_sanma['tiles'] = NR['tiles'][:13]
b._ako_observe(nr_sanma)
chk('A12 三麻停用', not b._ako_on)

c = bare()
nr_dealer = dict(NR)
nr_dealer['dealer'] = 0
nr_dealer['ju'] = 0
nr_dealer['tiles'] = NR['tiles'] + ['9m']
c._ako_observe(nr_dealer)
chk('A13 庄家 14 张 → start_kyoku+tsumo',
    [e['type'] for e in c._ako_record] == ['start_kyoku', 'tsumo']
    and c._ako_record[-1]['pai'] == '9m' and c._ako_pending, c._ako_record)

print()
print('[B] stub 子进程：pipe 询问/覆盖/回退')
tmpd = tempfile.mkdtemp(prefix='ako_probe_')
try:
    stub_py, dump_path = mk_akochan_stub(tmpd)
    mod.AKOCHAN_BIN = stub_py
    mod.AKOCHAN_DIR = tmpd
    mod.AKOCHAN_TIMEOUT_S = 1.5
    os.environ['AKO_STUB_DUMP'] = dump_path

    g = bare()
    g._ako_observe(NR)
    g._ako_observe({'type': 'deal', 'seat': 0, 'tile': '9s'})
    ans = g._ako_take_answer()
    chk('B1 ask 返回 stub 选择', ans == '5条', ans)
    with open(dump_path, encoding='utf-8') as f:
        lines = [json.loads(l) for l in f if l.strip()]
    chk('B2 stub 收到 start_game+start_kyoku+tsumo',
        [e['type'] for e in lines] == ['start_game', 'start_kyoku', 'tsumo', '__ask']
        and lines[1]['tehais'][0][2] == '5sr'
        and lines[2]['pai'] == '9s', [e['type'] for e in lines])

    res = [{'tile': MT('man', 1)}, {'tile': MT('sou', 5)}, {'tile': MT('pin', 4)}]
    top = list(res[:2])
    g2 = bare()
    g2._ako_on = True
    g2._ako_pending = True
    g2._ako_record = [{'type': 'start_kyoku'}, {'type': 'tsumo', 'actor': 0}]
    g2._ako_last_event_kind = 'tsumo'
    g2._ako_my_abs = 0
    ok = g2._ako_apply_final(top, res)
    chk('B4 覆盖 Top1（akochan 5条 提到第 1 位）',
        ok and str(top[0]['tile']) == '5条' and str(top[1]['tile']) == '1万',
        [str(t['tile']) for t in top])

    os.environ['AKO_STUB_PAI'] = '1m'
    os.remove(dump_path)
    top2 = list(res[:2])
    g3 = bare()
    g3._ako_on = True
    g3._ako_pending = True
    g3._ako_record = [{'type': 'start_kyoku'}, {'type': 'tsumo', 'actor': 0}]
    g3._ako_last_event_kind = 'tsumo'
    g3._ako_my_abs = 0
    ok2 = g3._ako_apply_final(top2, res)
    chk('B5 akochan 同意 Top1 不重排', ok2 and str(top2[0]['tile']) == '1万'
        and str(top2[1]['tile']) == '5条', [str(t['tile']) for t in top2])
    os.environ['AKO_STUB_PAI'] = '5s'

    g4 = bare()
    g4.riichi_players = {0}
    g4._ako_on = True
    g4._ako_pending = True
    dump_before = os.path.getsize(dump_path) if os.path.exists(dump_path) else 0
    ok3 = g4._ako_apply_final(list(res[:2]), res)
    dump_after = os.path.getsize(dump_path) if os.path.exists(dump_path) else 0
    chk('B6 我立直中跳过（不询问）', not ok3 and g4._ako_pending
        and dump_after == dump_before, ok3)

    os.environ['AKO_STUB_MODE'] = 'garbage'
    g5 = bare()
    g5._ako_on = True
    g5._ako_pending = True
    g5._ako_record = [{'type': 'start_kyoku'}, {'type': 'tsumo', 'actor': 0}]
    g5._ako_last_event_kind = 'tsumo'
    g5._ako_my_abs = 0
    ok4 = g5._ako_apply_final(list(res[:2]), res)
    chk('B7 垃圾输出回退原推荐+杀管道', not ok4
        and str(res[0]['tile']) == '1万', ok4)
    os.environ['AKO_STUB_MODE'] = 'ok'

    os.environ['AKO_STUB_DELAY'] = '3'
    g6 = bare()
    g6._ako_on = True
    g6._ako_pending = True
    g6._ako_record = [{'type': 'start_kyoku'}, {'type': 'tsumo', 'actor': 0}]
    g6._ako_last_event_kind = 'tsumo'
    g6._ako_my_abs = 0
    t0 = time.time()
    ok5 = g6._ako_apply_final(list(res[:2]), res)
    dt = time.time() - t0
    chk('B8 超时回退（stub 延迟 3s > 预算 1.5s）', not ok5 and dt < 2.5,
        '%.2fs' % dt)
    os.environ['AKO_STUB_DELAY'] = '0'
finally:
    mod.AKOCHAN_BIN, mod.AKOCHAN_DIR, mod.AKOCHAN_TIMEOUT_S = _AKO_ORIG
    os.environ.pop('AKO_STUB_DUMP', None)
    os.environ.pop('AKO_STUB_MODE', None)
    os.environ.pop('AKO_STUB_PAI', None)
    os.environ.pop('AKO_STUB_DELAY', None)
    shutil.rmtree(tmpd, ignore_errors=True)

print()
print('[D] 副露裁决（stub 子进程）')
tmpd2 = tempfile.mkdtemp(prefix='ako_probe_meld_')
_AKO_ORIG_MELD = mod.AKOCHAN_MELD_TIMEOUT_S
try:
    stub_py2, dump2 = mk_akochan_stub(tmpd2)
    mod.AKOCHAN_BIN = stub_py2
    mod.AKOCHAN_DIR = tmpd2
    os.environ['AKO_STUB_DUMP'] = dump2
    mod.AKOCHAN_TIMEOUT_S = 3.0
    mod.AKOCHAN_MELD_TIMEOUT_S = 3.0

    def meld_window(hand_tiles):
        g = bare()
        g.player_hands['east'] = hand_tiles
        g._ako_observe(NR)
        g._ako_observe({'type': 'discard', 'seat': 1, 'tile': '3s',
                        'moqie': True})
        return g

    H5 = [MT('man', 5), MT('man', 5), MT('sou', 6), MT('sou', 7),
          MT('sou', 8), MT('pin', 1)]

    os.environ['AKO_STUB_MELD'] = 'pon'
    g = meld_window(list(H5))
    pr, rec = g._ako_meld_arbiter_apply(0, True, '🔔 ✅推荐 可吃', [2, 3])
    chk('D1 akochan 碰接管（吃→碰 权限切换）', pr == 1 and rec is True, (pr, rec))

    os.environ['AKO_STUB_MELD'] = 'none'
    g = meld_window(list(H5))
    pr, rec = g._ako_meld_arbiter_apply(1, True, '🔔 ✅推荐 可碰', [2, 3])
    chk('D2 akochan none 否决 ✅', rec is False, rec)

    g = meld_window(list(H5))
    pr, rec = g._ako_meld_arbiter_apply(1, False, '🔔 ❌不推荐', [2, 3])
    chk('D3 akochan none 与否决一致', rec is False, rec)

    os.environ['AKO_STUB_MELD'] = 'pon'
    g = meld_window(list(H5))
    pr, rec = g._ako_meld_arbiter_apply(0, True, '🔔 ✅推荐 可吃', [2])
    chk('D4 服务器无碰权限 ⇒ 回退原判', pr == 0 and rec is True, (pr, rec))

    os.environ['AKO_STUB_MELD'] = 'chi'
    g = meld_window(list(H5))
    pr, rec = g._ako_meld_arbiter_apply(1, False, '🔔 ⚠️谨慎', [2, 3])
    _pref = getattr(g, '_auto_chi_preferred', None) or {}
    _pair = [(t.suit, t.value) for t in (_pref.get('pair') or [])]
    chk('D5 akochan 吃接管（登记组合）', pr == 0 and rec is True
        and _pair == [('sou', 6), ('sou', 7)]
        and (_pref.get('called').suit, _pref.get('called').value)
        == ('sou', 8), (pr, rec, _pair))

    os.environ['AKO_STUB_MELD'] = 'pon'
    g = meld_window([MT('pin', 1), MT('pin', 2), MT('sou', 6)])
    pr, rec = g._ako_meld_arbiter_apply(0, True, '🔔 ✅推荐 可吃', [2, 3])
    chk('D6 手内无碰牌 ⇒ 回退原判', pr == 0 and rec is True, (pr, rec))

    os.environ['AKO_STUB_DELAY'] = '3'
    mod.AKOCHAN_MELD_TIMEOUT_S = 0.6
    g = meld_window(list(H5))
    t0 = time.time()
    pr, rec = g._ako_meld_arbiter_apply(0, True, '🔔 ✅推荐 可吃', [2, 3])
    dt = time.time() - t0
    chk('D7 超时回退（budget 0.6s）', pr == 0 and rec is True and dt < 2.0,
        (pr, rec, '%.2fs' % dt))
    os.environ['AKO_STUB_DELAY'] = '0'
    mod.AKOCHAN_MELD_TIMEOUT_S = 3.0
    g._ako_kill_pipe()
    g._ako_observe({'type': 'deal', 'seat': 0, 'tile': '9s'})
    ans = g._ako_take_answer()
    chk('D8 超时后重发 __ask 正常', ans == '5条', ans)
    os.environ['AKO_STUB_DELAY'] = '0'
    mod.AKOCHAN_MELD_TIMEOUT_S = 3.0
    g._ako_kill_pipe()
    g._ako_observe({'type': 'deal', 'seat': 0, 'tile': '9s'})
    ans = g._ako_take_answer()
    chk('D8 回推后 FIFO 不串行（tsumo 答案正确）', ans == '5条', ans)
finally:
    mod.AKOCHAN_BIN, mod.AKOCHAN_DIR, mod.AKOCHAN_TIMEOUT_S = _AKO_ORIG
    mod.AKOCHAN_MELD_TIMEOUT_S = _AKO_ORIG_MELD
    os.environ.pop('AKO_STUB_DUMP', None)
    os.environ.pop('AKO_STUB_MELD', None)
    os.environ.pop('AKO_STUB_DELAY', None)
    shutil.rmtree(tmpd2, ignore_errors=True)

print()
print('[E] 断线重建（回放事件 → record）')
tmpd3 = tempfile.mkdtemp(prefix='ako_probe_sync_')
try:
    stub_py3, dump3 = mk_akochan_stub(tmpd3)
    mod.AKOCHAN_BIN = stub_py3
    mod.AKOCHAN_DIR = tmpd3
    os.environ['AKO_STUB_DUMP'] = dump3
    mod.AKOCHAN_TIMEOUT_S = 3.0

    class StubGS(object):
        _last_restore_events = []

    g = bare()
    g.majsoul_game_state = StubGS()
    g._ako_observe(NR)
    g._ako_observe({'type': 'discard', 'seat': 1, 'tile': '3s', 'moqie': False})
    g._ako_observe({'type': 'deal', 'seat': 0, 'tile': '2m'})
    g._ako_observe({'type': 'discard', 'seat': 0, 'tile': '2m', 'moqie': True})
    evs = [dict(NR),
           {'type': 'discard', 'seat': 1, 'tile': '3s', 'moqie': False},
           {'type': 'deal', 'seat': 0, 'tile': '2m'},
           {'type': 'discard', 'seat': 0, 'tile': '2m', 'moqie': True}]
    StubGS._last_restore_events = evs
    g._ako_on_sync_rebuild()
    types = [e['type'] for e in g._ako_record]
    chk('E1 重建 record（4 事件、我的出牌归位）',
        g._ako_on and types == ['start_kyoku', 'dahai', 'tsumo', 'dahai']
        and g._ako_record[-1]['actor'] == 0
        and g._ako_record[-1]['tsumogiri'] is True, types)
    g._ako_observe({'type': 'deal', 'seat': 0, 'tile': '9s'})
    ans = g._ako_take_answer()
    chk('E2 重建后询问正常（重放计数）', ans == '5条', ans)
    g._ako_kill_pipe()
finally:
    mod.AKOCHAN_BIN, mod.AKOCHAN_DIR, mod.AKOCHAN_TIMEOUT_S = _AKO_ORIG
    os.environ.pop('AKO_STUB_DUMP', None)
    shutil.rmtree(tmpd3, ignore_errors=True)

print()
print('[F] 暗杠/加杠接管（stub 子进程）')
tmpd4 = tempfile.mkdtemp(prefix='ako_probe_kan_')
try:
    stub_py4, dump4 = mk_akochan_stub(tmpd4)
    mod.AKOCHAN_BIN = stub_py4
    mod.AKOCHAN_DIR = tmpd4
    mod.AKOCHAN_TIMEOUT_S = 3.0
    mod.AKOCHAN_MELD_TIMEOUT_S = 3.0
    os.environ['AKO_STUB_DUMP'] = dump4

    class R(object):
        scheduled = []

        def after(self, ms, fn):
            self.scheduled.append(fn)

    def kan_window():
        g = bare()
        g._auto_play_enabled = True
        g._fold_mode_now = False
        g._server_operations_ts = 123.0
        g._server_operations = {'types': [4, 1], 'operations': [
            {'type': 4, 'combination': ['1m'] + ['1m'] * 3}]}
        g._auto_epoch = 5
        g._auto_in_replay = lambda: False
        g._auto_injected_this_turn = lambda k: False
        g._auto_play_last = None
        g._op_signature = lambda op: 'sig'
        R.scheduled = []
        g.root = R()
        g._ako_observe(NR)
        g._ako_observe({'type': 'deal', 'seat': 0, 'tile': '1m'})
        return g

    os.environ['AKO_STUB_TSUMO'] = 'ankan'
    g = kan_window()
    g._maybe_auto_gang_my_turn(4)
    chk('F1 akochan 暗杠接管（排程 type=4）', len(R.scheduled) == 1
        and g._ako_pending is False,
        (len(R.scheduled), g._ako_pending))

    os.environ['AKO_STUB_TSUMO'] = 'dahai'
    g = kan_window()
    g._maybe_auto_gang_my_turn(4)
    chk('F2 akochan 否决暗杠（不排程）', len(R.scheduled) == 0,
        len(R.scheduled))
    res2 = [{'tile': MT('man', 1)}, {'tile': MT('sou', 5)}, {'tile': MT('pin', 4)}]
    top3 = list(res2[:2])
    ok = g._ako_take_answer()
    chk('F3 缓存答案继续服务出牌接管', ok == '5条', ok)
    g2f = kan_window()
    top4 = list(res2[:2])
    ok_apply = g2f._ako_apply_final(top4, res2)
    chk('F4 否决后 Top1 覆盖为 akochan 选择', ok_apply
        and str(top4[0]['tile']) == '5条', [str(t['tile']) for t in top4])
    os.environ['AKO_STUB_TSUMO'] = 'dahai'
finally:
    mod.AKOCHAN_BIN, mod.AKOCHAN_DIR, mod.AKOCHAN_TIMEOUT_S = _AKO_ORIG
    mod.AKOCHAN_MELD_TIMEOUT_S = _AKO_ORIG_MELD
    os.environ.pop('AKO_STUB_DUMP', None)
    os.environ.pop('AKO_STUB_TSUMO', None)
    shutil.rmtree(tmpd4, ignore_errors=True)

print()
print('[G] 东1局预热结束回放（座位确认 → 缓存回放）')
tmpd5 = tempfile.mkdtemp(prefix='ako_probe_warm_')
try:
    stub_py5, dump5 = mk_akochan_stub(tmpd5)
    mod.AKOCHAN_BIN = stub_py5
    mod.AKOCHAN_DIR = tmpd5
    mod.AKOCHAN_TIMEOUT_S = 3.0

    class WarmGS(object):
        my_seat_confirmed = False

    g = bare()
    g.majsoul_game_state = WarmGS()
    g._ako_observe(NR)
    g._ako_observe({'type': 'deal', 'seat': 0, 'tile': '2m'})
    chk('G1 预热期不启用但缓存事件',
        not getattr(g, '_ako_on', False)
        and len(getattr(g, '_ako_preconfirm_events', []) or []) == 2
        and getattr(g, '_ako_record', []) == [], 'cached')
    g._ako_observe({'type': 'discard', 'seat': 1, 'tile': '3s'})
    chk('G2 未确认继续缓存', not getattr(g, '_ako_on', False)
        and len(getattr(g, '_ako_preconfirm_events', [])) == 3,
        len(getattr(g, '_ako_preconfirm_events', [])))
    WarmGS.my_seat_confirmed = True
    g._ako_observe({'type': 'deal', 'seat': 0, 'tile': '9s'})
    types = [e['type'] for e in g._ako_record]
    chk('G3 座位确认 → 缓存整体回放（含我的摸牌）',
        g._ako_on and types == ['start_kyoku', 'tsumo', 'dahai', 'tsumo']
        and g._ako_pending, types)
    g._ako_preconfirm_events = []
    ans = g._ako_take_answer()
    chk('G4 回放后询问正常', ans == '5条', ans)
    g._ako_kill_pipe()
finally:
    mod.AKOCHAN_BIN, mod.AKOCHAN_DIR, mod.AKOCHAN_TIMEOUT_S = _AKO_ORIG
    os.environ.pop('AKO_STUB_DUMP', None)
    shutil.rmtree(tmpd5, ignore_errors=True)

print()
print('[H] 副露后补打接管（moves[1] 缓存）')
tmpd6 = tempfile.mkdtemp(prefix='ako_probe_kick_')
try:
    stub_py6, dump6 = mk_akochan_stub(tmpd6)
    mod.AKOCHAN_BIN = stub_py6
    mod.AKOCHAN_DIR = tmpd6
    mod.AKOCHAN_TIMEOUT_S = 3.0
    os.environ['AKO_STUB_MELD'] = 'pon'
    g = bare()
    g._ako_observe(NR)
    g._ako_observe({'type': 'discard', 'seat': 1, 'tile': '5m', 'moqie': False})
    res3 = [{'tile': MT('man', 9)}, {'tile': MT('man', 5)}, {'tile': MT('pin', 4)}]
    top5 = list(res3[:2])
    ok_m = g._ako_meld_arbiter_apply(1, True, '🔔 ✅推荐 可碰: 5万', [3])
    chk('H1 碰接管且缓存 moves[1]=5万', ok_m
        and getattr(g, '_ako_post_meld_answer', {}).get('cn') == '5万',
        (ok_m, getattr(g, '_ako_post_meld_answer', None)))
    class R2(object):
        scheduled = []

        def after(self, ms, fn):
            self.scheduled.append(fn)

    g._auto_play_enabled = True
    g._fold_mode_now = False
    g._server_operations_ts = 9.0
    g._server_operations = {'types': [1]}
    g._auto_epoch = 5
    g._auto_in_replay = lambda: False
    g._auto_injected_this_turn = lambda k: False
    g._auto_play_last = None
    g._op_signature = lambda op: 'sig'
    g._kick_play_done = None
    g._my_riichi_flag = lambda: False
    g._last_play_candidate = ('9万', 5, 11, time.time())
    R2.scheduled = []
    g.root = R2()
    fired = []
    g._fire_auto_play = lambda tile, e: fired.append(str(tile))
    g._kick_play_after_meld(3, 5)
    if R2.scheduled:
        R2.scheduled[0]()
    chk('H2 补打接管：akochan 5万 替代旧候选 9万', fired == ['5万'], fired)
    chk('H3 缓存已消费（不重复接管）', getattr(g, '_ako_post_meld_answer', 'x') is None,
        getattr(g, '_ako_post_meld_answer', 'x'))
finally:
    mod.AKOCHAN_BIN, mod.AKOCHAN_DIR, mod.AKOCHAN_TIMEOUT_S = _AKO_ORIG
    os.environ.pop('AKO_STUB_MELD', None)
    os.environ.pop('AKO_STUB_TSUMO', None)
    shutil.rmtree(tmpd6, ignore_errors=True)

print()
print('[I] 立直接管（stub 子进程）')
tmpd7 = tempfile.mkdtemp(prefix='ako_probe_riichi_')
try:
    stub_py7, dump7 = mk_akochan_stub(tmpd7)
    mod.AKOCHAN_BIN = stub_py7
    mod.AKOCHAN_DIR = tmpd7
    mod.AKOCHAN_TIMEOUT_S = 3.0
    os.environ['AKO_STUB_DUMP'] = dump7

    def riichi_window(): return bare()

    os.environ['AKO_STUB_TSUMO'] = 'reach'
    g = riichi_window()
    g._auto_play_enabled = True
    g._fold_mode_now = False
    g._riichi_perm_ok = lambda: True
    g._server_operations = {'types': [7, 1]}
    g._auto_epoch = 5
    ri_sched = []
    g._schedule_auto_riichi = lambda tk, e: ri_sched.append((tk, e))
    g._ako_observe(NR)
    g._ako_observe({'type': 'deal', 'seat': 0, 'tile': '4s'})
    ri = {'verdict': '✅推荐立直', 'state': 'ok', 'best_discard': MT('sou', 4)}
    g._maybe_auto_riichi(ri)
    chk('I1 akochan reach 接管（宣言牌 sou|4）',
        len(ri_sched) == 1 and ri_sched[0][0] == 'sou|4',
        (ri_sched, getattr(g, '_ako_kan_verdict', None)))

    os.environ['AKO_STUB_TSUMO'] = 'dahai'
    g2 = riichi_window()
    g2._auto_play_enabled = True
    g2._fold_mode_now = False
    g2._riichi_perm_ok = lambda: True
    g2._server_operations = {'types': [7, 1]}
    g2._auto_epoch = 5
    ri_sched2 = []
    g2._schedule_auto_riichi = lambda tk, e: ri_sched2.append((tk, e))
    g2._ako_observe(NR)
    g2._ako_observe({'type': 'deal', 'seat': 0, 'tile': '9s'})
    g2._maybe_auto_riichi(ri)
    chk('I2 akochan dahai 否决立直', len(ri_sched2) == 0, ri_sched2)
    ok_v = g2._ako_take_answer()
    chk('I3 否决后缓存答案服务出牌', ok_v == '5条', ok_v)
finally:
    mod.AKOCHAN_BIN, mod.AKOCHAN_DIR, mod.AKOCHAN_TIMEOUT_S = _AKO_ORIG
    os.environ.pop('AKO_STUB_DUMP', None)
    os.environ.pop('AKO_STUB_TSUMO', None)
    shutil.rmtree(tmpd7, ignore_errors=True)

print()
print('[C] 真 akochan 端到端冒烟')
if os.path.isfile(mod.AKOCHAN_BIN):
    h = bare()
    h._ako_my_abs = 0
    h._ako_on = True
    h._ako_record = []
    h._ako_pending = False
    h._ako_dora_n = 0
    hand = ['2m', '3m', '4m', '6p', '7p', '8p', '2s', '3s', '4s',
            '6s', '7s', '8s', 'P']
    legal_cn = {'2万', '3万', '4万', '6筒', '7筒', '8筒', '2条', '3条',
                '4条', '6条', '7条', '8条', '白', '中'}
    h._ako_feed({
        'type': 'start_kyoku', 'bakaze': 'E', 'kyoku': 1, 'honba': 0,
        'kyotaku': 0, 'oya': 0, 'scores': [25000] * 4,
        'tehais': [hand, ['?'] * 13, ['?'] * 13, ['?'] * 13],
        'dora_marker': 'P'})
    h._ako_dora_n = 1
    h._ako_feed_tsumo('C')
    t0 = time.time()
    ans2 = h._ako_take_answer()
    dt2 = time.time() - t0
    chk('C1 真引擎返回手内合法出牌', ans2 in legal_cn, '%s (%.2fs)' % (ans2, dt2))
    h._ako_kill_pipe()
else:
    print('  [SKIP] 未找到 system.exe（%s）' % mod.AKOCHAN_BIN)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
