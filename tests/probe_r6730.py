import importlib.util
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import time
import types

os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
spec = importlib.util.spec_from_file_location('mlog_guiT', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
REAL_BIN = mod.AKOCHAN_BIN
REAL_DIR = mod.AKOCHAN_DIR
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


import subprocess as _sp
_real_popen = _sp.Popen


def _popen_wrap(cmd, *a, **k):
    try:
        cmd = list(cmd)
        if cmd and str(cmd[0]).lower().endswith('.py'):
            cmd = [sys.executable] + cmd
    except Exception:
        pass
    return _real_popen(cmd, *a, **k)


_sp.Popen = _popen_wrap


class FakePopen(object):
    def __init__(self, *a, **k):
        self.killed = False

    def poll(self):
        return None

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return 0


class TM(object):
    def get_my_position(self):
        return 'east'


def bare():
    g = GUI.__new__(GUI)
    g.majsoul_game_state = None
    g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    g.turn_manager = TM()
    g.player_count = 4
    g.is_sanma = False
    g._auto_epoch = 5
    g.riichi_players = set()
    return g


def nr(chang=0, dealer=1, ju=1):
    return {'type': 'new_round', 'chang': chang, 'ju': ju, 'dealer': dealer,
            'ben': 0, 'liqibang': 0, 'left_tile_count': 70,
            'scores': [25000, 25000, 25000, 25000],
            'tiles': ['1m', '5p', '0s', '3m', '4m', '6p', '7s', '1z', '2z',
                      '5z', '6z', '7z', '4p'],
            'doras': ['2z'], 'player_count': 4, 'is_sanma': False,
            'my_seat': 0}


def ensure_capture(g):
    writes = []
    pops = []
    _sp.Popen = lambda *a, **k: (pops.append(FakePopen()) or pops[-1])
    try:
        g._ako_reader_loop = lambda: None
        g._ako_pipe_write = lambda ev: writes.append(ev) or True
        ok = g._ako_ensure_pipe()
    finally:
        _sp.Popen = _popen_wrap
    return ok, writes, pops


def child_kf(env_extra):
    env = dict(os.environ)
    env.update(env_extra)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    code = ('import importlib.util,sys\n'
            's=importlib.util.spec_from_file_location("m",sys.argv[1])\n'
            'm=importlib.util.module_from_spec(s)\n'
            's.loader.exec_module(m)\n'
            'print("@@"+str(getattr(m, "AKO_KYOKU_FIRST", None)))\n')
    r = subprocess.run([sys.executable, '-c', code, SRC], capture_output=True,
                       env=env, cwd=ROOT, timeout=600)
    out = [l for l in r.stdout.decode('utf-8', 'replace').split(chr(10)) if l.startswith('@@')]
    return out[-1][2:].strip() if out else 'ERR:' + r.stderr.decode('utf-8', 'replace')[-200:]


print('[A] 常量与开关')
mod.AKOCHAN_BIN = sys.executable
_kf = getattr(mod, 'AKO_KYOKU_FIRST', None)
check('A1 默认（四人东）= 4', _kf == 4, _kf)
_c = child_kf({'ZSMJ_AKO_KYOKU_FIRST': '0'})
check('A2 ZSMJ_AKO_KYOKU_FIRST=0 回滚', _c == '0', _c)
check('A3 ZSMJ_AL_INCLUDE_EAST4=0（声明半庄）= 0',
      child_kf({'ZSMJ_AL_INCLUDE_EAST4': '0'}) == '0')
check('A4 显式 =4 压过 AL=0',
      child_kf({'ZSMJ_AL_INCLUDE_EAST4': '0', 'ZSMJ_AKO_KYOKU_FIRST': '4'}) == '4')
check('A5 非 4 的值一律按 0', child_kf({'ZSMJ_AKO_KYOKU_FIRST': '2'}) == '0')

print()
print('[B] 按场风取口径')
g = bare()
check('B1 未开局默认东 ⇒ 4', g._ako_kyoku_first() == 4)
for bz, want in (('E', 4), ('S', 0), ('W', 0), ('N', 0)):
    g._ako_bakaze = bz
    check('B2 场风 %s ⇒ %d' % (bz, want), g._ako_kyoku_first() == want, g._ako_kyoku_first())

print()
print('[C] 管道启动写入')
ok, writes, pops = ensure_capture(bare())
check('C1 东圈 start_game kyoku_first=4',
      ok and writes[:1] == [{'type': 'start_game', 'kyoku_first': 4, 'aka_flag': True}]
      and pops and pops[0].__class__ is FakePopen, writes[:2])
g = bare()
g._ako_record = [{'type': 'start_kyoku', 'bakaze': 'E'}]
ok, writes, pops = ensure_capture(g)
check('C2 start_game 在前、record 原样重放', ok and [e['type'] for e in writes] == ['start_game', 'start_kyoku']
      and g._ako_pipe_kf == 4, [e['type'] for e in writes])
g = bare()
g._ako_bakaze = 'S'
g._ako_record = [{'type': 'start_kyoku', 'bakaze': 'S'}]
ok, writes, pops = ensure_capture(g)
check('C3 南圈 start_game kyoku_first=0', ok and writes[0]['kyoku_first'] == 0
      and g._ako_pipe_kf == 0, writes[0])
ok2, writes2, pops2 = ensure_capture(g)
check('C4 管道存活时不重复 start_game', ok2 and writes2 == [] and len(pops2) == 0, (writes2, pops2))

print()
print('[D] 换局换口径')
g = bare()
g._ako_on = True
fake = FakePopen()
g._ako_popen = fake
g._ako_pipe_kf = 4
g._ako_queue = queue.Queue()
g._ako_record = [{'type': 'start_kyoku', 'bakaze': 'E'}]
g._ako_pipe_write = lambda ev: True
g._ako_on_new_round(nr(0, 1, 1))
check('D1 东1→东2 同口径不杀管道', g._ako_popen is fake and not fake.killed
      and g._ako_bakaze == 'E' and g._ako_record[0]['bakaze'] == 'E'
      and g._ako_pipe_kf == 4, (g._ako_popen is fake, fake.killed))
g._ako_on_new_round(nr(1, 0, 4))
check('D2 东→南 口径 4→0 杀旧管道', fake.killed and g._ako_popen is None
      and g._ako_bakaze == 'S' and g._ako_record[0]['bakaze'] == 'S', (fake.killed, g._ako_popen))
ok, writes, pops = ensure_capture(g)
check('D3 南局新管道 kyoku_first=0 + start_kyoku 南',
      ok and writes[0] == {'type': 'start_game', 'kyoku_first': 0, 'aka_flag': True}
      and writes[1]['type'] == 'start_kyoku' and writes[1]['bakaze'] == 'S'
      and g._ako_pipe_kf == 0, [e.get('type') for e in writes])
fake2 = pops[0]
g._ako_on_new_round(nr(0, 0, 0))
check('D4 南→东（新对局东1）口径 0→4 杀管道', fake2.killed and g._ako_popen is None
      and g._ako_bakaze == 'E')
ok, writes, pops = ensure_capture(g)
check('D5 新对局管道 kyoku_first=4', ok and writes[0]['kyoku_first'] == 4
      and g._ako_pipe_kf == 4 and writes[1]['bakaze'] == 'E')
for chang, want in ((0, 'E'), (1, 'S'), (2, 'W'), (3, 'N')):
    g._ako_on_new_round(nr(chang, 0, 0))
    check('D6 chang=%d ⇒ 场风 %s ⇒ 口径 %d' % (chang, want, 4 if want == 'E' else 0),
          g._ako_bakaze == want and g._ako_kyoku_first() == (4 if want == 'E' else 0))

print()
print('[E] 层间交互')
a = bare()
_writes = []
_pops = []
_sp.Popen = lambda *a2, **k: (_pops.append(FakePopen()) or _pops[-1])
try:
    a._ako_reader_loop = lambda: None
    a._ako_pipe_write = lambda ev: (
        getattr(a, '_ako_popen', None) is not None
        and (_writes.append(ev) or True))
    a._ako_observe(nr(0, 1, 1))
finally:
    _sp.Popen = _popen_wrap
check('E1 东1局预热回放后在场：场风=东、口径 4',
      a._ako_on is True and a._ako_bakaze == 'E' and a._ako_kyoku_first() == 4
      and a._ako_record[0]['bakaze'] == 'E', (a._ako_on, getattr(a, '_ako_bakaze', None)))
check('E2 预热后首条管道 start_game=4 在 start_kyoku 之前（r67.61 预热即起管道）',
      [e['type'] for e in _writes[:2]] == ['start_game', 'start_kyoku']
      and _writes[0]['kyoku_first'] == 4, [e.get('type') for e in _writes[:3]])
for bz, chang, want in (('E', 0, 4), ('S', 1, 0)):
    s = bare()
    s._ako_on = True
    sf = FakePopen()
    s._ako_popen = sf
    s._ako_pipe_kf = 4
    s._ako_queue = queue.Queue()
    s._ako_record = [{'type': 'start_kyoku', 'bakaze': 'E'}]
    s.majsoul_game_state = types.SimpleNamespace(_last_restore_events=[nr(chang, 0, 0)])
    s._ako_on_sync_rebuild()
    ok, writes, pops = ensure_capture(s)
    check('E3 断线重建（%s 局）⇒ 旧管道已杀、新管道 kyoku_first=%d、record 重放' % (bz, want),
          sf.killed and s._ako_on is True and ok and writes[0]['kyoku_first'] == want
          and writes[1]['type'] == 'start_kyoku' and writes[1]['bakaze'] == bz
          and [e['type'] for e in writes] == ['start_game', 'start_kyoku'],
          [e.get('type') for e in writes])
b = bare()
b._ako_on_new_round(nr(0, 1, 1))
bf = FakePopen()
b._ako_popen = bf
b._ako_pipe_kf = 4
b._ako_record = b._ako_record + [{'type': 'tsumo', 'actor': 0, 'pai': '9s'}]
b._ako_kill_pipe()
ok, writes, pops = ensure_capture(b)
check('E4 局内管道被杀（超时阶梯）后重建：口径不变、record 重放',
      ok and writes[0]['kyoku_first'] == 4 and b._ako_pipe_kf == 4
      and [e['type'] for e in writes] == ['start_game', 'start_kyoku', 'tsumo'])
b._ako_popen = pops[0]
b._ako_observe({'type': 'game_end'})
check('E5 game_end ⇒ 管道清空、停用', b._ako_popen is None and b._ako_on is False)
_w6 = []
_sp.Popen = lambda *a2, **k: (FakePopen())
try:
    b._ako_reader_loop = lambda: None
    b._ako_pipe_write = lambda ev: (
        getattr(b, '_ako_popen', None) is not None
        and (_w6.append(ev) or True))
    b._ako_observe(nr(0, 1, 1))
finally:
    _sp.Popen = _popen_wrap
check('E6 下一局重新起管道 kyoku_first=4（r67.61 预热即起）',
      b._ako_on is True and _w6 and _w6[0]['kyoku_first'] == 4,
      [e.get('type') for e in _w6[:3]])

tmpd = tempfile.mkdtemp(prefix='ako_probe_r6730_')
_ORIG = (mod.AKOCHAN_BIN, mod.AKOCHAN_DIR, mod.AKOCHAN_TIMEOUT_S)
try:
    stub_py = os.path.join(tmpd, 'ako_stub.py')
    dump_path = os.path.join(tmpd, 'stub_dump.txt')
    NL = chr(92) + 'n'
    L = []
    w = L.append
    w('import json, os, sys')
    w('dump = os.environ.get("AKO_STUB_DUMP", "")')
    w('last = None')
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
    w('    if ev.get("type") == "tsumo":')
    w('        last = ev.get("pai")')
    w('    if ev.get("type") not in ("__ask", "__ask2"):')
    w('        continue')
    w('    mv = [{"actor": 0, "pai": last, "tsumogiri": True, "type": "dahai"}]')
    w('    out = mv if ev.get("type") == "__ask" else [{"moves": mv, "score": 1.0}]')
    w('    sys.stdout.write(json.dumps(out, separators=(",", ":")) + "' + NL + '")')
    w('    sys.stdout.flush()')
    with open(stub_py, 'w', encoding='utf-8') as f:
        f.write(chr(10).join(L) + chr(10))
    mod.AKOCHAN_BIN = stub_py
    mod.AKOCHAN_DIR = tmpd
    mod.AKOCHAN_TIMEOUT_S = 3.0
    os.environ['AKO_STUB_DUMP'] = dump_path
    for tag, gd, want, pai in (('东4', nr(0, 0, 3), 4, '9s'), ('南1', nr(1, 0, 4), 0, '9s')):
        if os.path.exists(dump_path):
            os.remove(dump_path)
        q = bare()
        q._ako_observe(gd)
        q._ako_observe({'type': 'deal', 'seat': 0, 'tile': '9s', 'doras': ['2z']})
        ans = q._ako_take_answer()
        with open(dump_path, encoding='utf-8') as f:
            lines = [json.loads(x) for x in f if x.strip()]
        check('E7 stub 全链路（%s）：裁决=%s、管道首条 kyoku_first=%d' % (tag, '9条', want),
              ans == '9条' and lines[0]['kyoku_first'] == want
              and [e['type'] for e in lines[:3]] == ['start_game', 'start_kyoku', 'tsumo'],
              (ans, lines[0] if lines else None))
finally:
    mod.AKOCHAN_BIN, mod.AKOCHAN_DIR, mod.AKOCHAN_TIMEOUT_S = _ORIG
    os.environ.pop('AKO_STUB_DUMP', None)
    shutil.rmtree(tmpd, ignore_errors=True)

print()
print('[F] 真引擎端到端')
E4_HEAD = {'type': 'start_kyoku', 'bakaze': 'E', 'kyoku': 4, 'honba': 0, 'kyotaku': 0, 'oya': 0,
           'scores': [20300, 24700, 21900, 33100],
           'tehais': [['W', 'F', '1p', '2m', '9s', '2p', '3p', '6s', '5m', '4m', '7p', '9s', '2s'],
                      ['?'] * 13, ['?'] * 13, ['?'] * 13], 'dora_marker': 'E'}
S4_HEAD = {'type': 'start_kyoku', 'bakaze': 'S', 'kyoku': 4, 'honba': 0, 'kyotaku': 0, 'oya': 0,
           'scores': [25600, 29600, 24000, 20800],
           'tehais': [['1p', 'P', 'E', 'S', '4s', '5s', 'F', '6p', '2m', '8m', '8p', 'C', '2p'],
                      ['?'] * 13, ['?'] * 13, ['?'] * 13], 'dora_marker': 'E'}
def gd_of(head, chang, ju):
    MZ = {'E': '1z', 'S': '2z', 'W': '3z', 'P': '5z', 'F': '6z', 'C': '7z'}
    return {'type': 'new_round', 'chang': chang, 'ju': ju, 'dealer': 0, 'ben': 0,
            'liqibang': 0, 'left_tile_count': 70, 'scores': [25000] * 4,
            'tiles': [MZ.get(t, t) for t in head['tehais'][0]], 'doras': ['1z'],
            'player_count': 4, 'is_sanma': False, 'my_seat': 0}


if os.path.isfile(REAL_BIN):
    mod.AKOCHAN_BIN, mod.AKOCHAN_DIR = REAL_BIN, REAL_DIR
    mod.AKOCHAN_TIMEOUT_S = 60.0
    CN = {'1p': '1筒', '2p': '2筒', '3p': '3筒', '4m': '4万', '3m': '3万', '2m': '2万', '5m': '5万',
          '9s': '9条', '2s': '2条', '6s': '6条', '7p': '7筒', 'W': '西', 'F': '发', 'P': '白',
          'E': '东', 'S': '南', 'C': '中', '4s': '4条', '5s': '5条', '6p': '6筒', '8m': '8万', '8p': '8筒'}
    for tag, head, pai, want, chang, ju in (('东4', E4_HEAD, '3m', 4, 0, 3),
                                            ('南4', S4_HEAD, '5z', 0, 1, 7)):
        h = bare()
        sent = []
        _ow = h._ako_pipe_write
        h._ako_pipe_write = lambda ev, _o=_ow, _s=sent: (_s.append(ev) or _o(ev))
        h._ako_observe(gd_of(head, chang, ju))
        h._ako_observe({'type': 'deal', 'seat': 0, 'tile': pai, 'doras': ['1z']})
        t0 = time.time()
        ans = h._ako_take_answer()
        dt = time.time() - t0
        sg = [e for e in sent if e.get('type') == 'start_game']
        ask_n = [n for n, e in enumerate(sent) if e.get('type') in ('__ask', '__ask2')]
        sk_n = [n for n, e in enumerate(sent) if e.get('type') == 'start_kyoku']
        check('F %s 真引擎：observe 起局 ⇒ 管道 kyoku_first=%d、start_game 在 start_kyoku/询问之前、裁决为手内合法牌'
              % (tag, want),
              len(sg) == 1 and sg[0]['kyoku_first'] == want and ans in CN.values()
              and bool(ask_n) and bool(sk_n) and max(sk_n) < ask_n[0]
              and sg.index(sg[0]) < max(sk_n) and h._ako_bakaze == head['bakaze'],
              '%s (%.1fs) %s' % (ans, dt, sg[0] if sg else None))
        h._ako_kill_pipe()
else:
    print('  [SKIP] 未找到 system.exe（%s）' % REAL_BIN)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
