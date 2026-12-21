import importlib.util
import inspect
import json
import os
import sys
import tempfile
import threading
import time

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ.pop('ZSMJ_AUTO_REMATCH_MODE', None)
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
spec_ic = importlib.util.spec_from_file_location(
    'ic69', os.path.join(ROOT, 'majsoul_interceptor.py'))
icm = importlib.util.module_from_spec(spec_ic)
spec_ic.loader.exec_module(icm)
spec_main = importlib.util.spec_from_file_location(
    'main69', os.path.join(ROOT, '日麻记牌器增强版.py'))
mm = importlib.util.module_from_spec(spec_main)
spec_main.loader.exec_module(mm)
GUI0 = mm.CompleteMahjongRecordEnhancedGUI
_w0 = sys.stdout = __import__('io').TextIOWrapper(
    sys.stdout.buffer, encoding='utf-8', write_through=True)
print('probe_r6769 r67.69 direct unified rematch')
FAILS = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name,
          ('-> ' + str(extra)) if extra else '')
    if not cond:
        FAILS.append(name)


# Real wire frame the way syncGame/original client builds it:
# [0x02]+u16 seq+Wrapper{name,data}; use interceptor's own encoders.
def make_request(method, fields, seq=5):
    payload = b''
    for num, val in fields:
        if isinstance(val, str):
            payload += icm._pb_bytes_field(num, val.encode('utf-8'))
        else:
            payload += icm._pb_uint_field(num, int(val))
    wrapper = (icm._pb_bytes_field(1, method.encode('utf-8'))
               + icm._pb_bytes_field(2, payload))
    import struct as _s
    return bytes([icm.MSG_KIND_REQUEST]) + _s.pack('<H', seq & 0xFFFF) + wrapper


class FakePage:
    def __init__(self, drain_items):
        self.drain_items = drain_items

    def evaluate(self, expr, arg=None):
        return list(self.drain_items)


class FakeIC(icm.MajsoulInterceptor):
    def __init__(self, tmpdir):
        self._browser_launched = True
        self._page = object()
        self._running = True
        self._lock = threading.Lock()
        self._lobby_sent = {}
        self._lobby_sent_order = []
        self._lobby_match_info = {}
        self._match_frames_by_mode = {}
        self._pending_unified_frame = None
        self._pending_requests = {}
        self._lobby_ws_urls = {'wss://lobby.example'}
        self._sync_serial = 0
        self.logs = []
        self.sent = []
        self._sent_sniff_seen = {}
        self._frames_file = os.path.join(tmpdir, 'match_frames.json')

    def _log(self, msg, level='INFO'):
        self.logs.append((level, msg))


class Q:
    def __init__(self, sink):
        self.sink = sink

    def put_nowait(self, item):
        self.sink.append(item)


# point persistence at the temp file (class constant read at call time)
icm.MATCH_FRAMES_FILE = os.path.join(tempfile.mkdtemp(prefix='mf69_'),
                                     'match_frames.json')
_icm_frames_saved = icm.MATCH_FRAMES_FILE

print('=== A learn startUnifiedMatch (real wire) ===')
ic = FakeIC(os.path.basename(icm.MATCH_FRAMES_FILE))
ic._outbox = Q(ic.sent)
ic._remember_lobby_frame('.lq.Lobby.startUnifiedMatch',
                          make_request('.lq.Lobby.startUnifiedMatch',
                                       [(1, 'sid-gold-v1'),
                                        (2, '0.11.999.w')]))
pend = getattr(ic, '_pending_unified_frame', None) or {}
chk_sid = pend.get('match_sid') == 'sid-gold-v1'
check('A1 pend match_sid', chk_sid, pend)
check('A2 pend method',
      pend.get('_method') == '.lq.Lobby.startUnifiedMatch')
check('A3 has_lobby_match_frame', bool(ic.has_lobby_match_frame()))

print('=== B archive on match_start + persist + restart load ===')
ic._archive_matched_frame(8)
rec8 = ic._match_frames_by_mode.get(8) or {}
check('B1 archived mode 8', bool(rec8.get('hex')), str(rec8)[:120])
check('B2 sid kept', rec8.get('match_sid') == 'sid-gold-v1')
check('B3 persisted file', os.path.exists(icm.MATCH_FRAMES_FILE),
      icm.MATCH_FRAMES_FILE)
ic2 = FakeIC(os.path.basename(icm.MATCH_FRAMES_FILE))
try:
    ic2._load_match_frames()
except Exception as e:
    check('B4 load no crash', False, repr(e))
r2 = ic2._match_frames_by_mode.get(8) or {}
check('B4 frame survived restart', r2.get('match_sid') == 'sid-gold-v1')
check('B5 has_match_frame_for_mode 8', ic2.has_match_frame_for_mode(8))
check('B6 no frame for mode 5', not ic2.has_match_frame_for_mode(5))

print('=== C direct replay picks gold frame, patches seq ===')
ic2._outbox = Q(ic2.sent)
rc = ic2.request_replay_lobby_match(8)
check('C1 replay returns seq', rc > 0, rc)
if ic2.sent:
    kind, payload = ic2.sent[0]
    raw = payload[0]
    parsed = icm.parse_majsoul_websocket_message(raw)
    check('C2 kind frame', kind == 'frame', kind)
    check('C3 method unified', parsed.get('method') == 'lq.Lobby.startUnifiedMatch',
          str(parsed.get('method')))
    pf = icm._parse_protobuf_fields(parsed.get('data') or b'')
    sid = icm._decode_string(pf.get(1, b''))
    check('C4 sid in replayed frame', sid == 'sid-gold-v1', sid)
else:
    check('C2-C4 frame queued', False, 'no outbox item')
check('C5 pending registered as replay method',
      ((ic2._pending_requests.get(rc) or '') == '.lq.Lobby.startUnifiedMatch'),
      str(ic2._pending_requests))

print('=== D cancel ignored; missing target room refuses cross-send ===')
ic3 = FakeIC(os.path.basename(icm.MATCH_FRAMES_FILE))
ic3._outbox = Q(ic3.sent)
ic3._remember_lobby_frame('.lq.Lobby.cancelUnifiedMatch',
                          make_request('.lq.Lobby.cancelUnifiedMatch',
                                       [(1, 'sid-gold-v1')]))
check('D1 cancel not pending',
      getattr(ic3, '_pending_unified_frame', None) is None)
ic3._remember_lobby_frame('.lq.Lobby.startUnifiedMatch',
                          make_request('.lq.Lobby.startUnifiedMatch',
                                       [(1, 'sid-gold-v1'),
                                        (2, '0.11.999.w')]))
rc = ic3.request_replay_lobby_match()
check('D2 missing target room refuses to cross-send',
      rc == 0 and not ic3.sent, rc)
ic3._archive_matched_frame(5)
rc = ic3.request_replay_lobby_match()
check('D3 archived silver frame replays', rc > 0 and bool(ic3.sent), rc)

print('=== G send sniff fallback (r67.71) ===')
g_frame = make_request('.lq.Lobby.startUnifiedMatch',
                       [(1, 'sid-sniff-gold'), (2, '0.11.999.w')])
ic4 = FakeIC(os.path.basename(icm.MATCH_FRAMES_FILE))
ic4._page = FakePage([{'u': 'wss://lobby.example', 'h': g_frame.hex()}])
ic4._drain_sent_sniff()
gp = getattr(ic4, '_pending_unified_frame', None) or {}
check('G1 sniff learns pending', gp.get('match_sid') == 'sid-sniff-gold',
      str(gp)[:120])
# frame must also arrive via the real _on_ws_frame sent path (records lobby url
# and client_match_sent_ts)
check('G2 client_match ticked', float(getattr(ic4, 'client_match_sent_ts', 0.0)
      or 0.0) > 0)
check('G3 lobby url recorded', 'wss://lobby.example' in ic4._lobby_ws_urls,
      str(ic4._lobby_ws_urls))
# dedup: same item drained twice must not double-learn
ic4._drain_sent_sniff()
gp2 = getattr(ic4, '_pending_unified_frame', None) or {}
check('G4 dedup second drain harmless',
      gp2.get('match_sid') == 'sid-sniff-gold')
# archive + reload for this sniffed frame
ic4._archive_matched_frame(8)
ic5 = FakeIC(os.path.basename(icm.MATCH_FRAMES_FILE))
ic5._load_match_frames()
r5 = ic5._match_frames_by_mode.get(8) or {}
check('G5 sniff frame persists',
      r5.get('match_sid') == 'sid-sniff-gold', str(r5)[:120])

print('=== E main _direct_rematch_plan ===')
_saved_profs = (mm._room_mode, os.environ.get('ZSMJ_FAST_REMATCH'))
try:
    mm._room_mode = 'gold'
    now = time.time()
    o = GUI0.__new__(GUI0)
    o._last_match_mode = 8
    plan = o._direct_rematch_plan(ic2, now, now - 5.0)
    check('E1 gold plan', bool(plan and plan.get('mode') == 8), str(plan))
    o2 = GUI0.__new__(GUI0)
    o2._last_match_mode = None
    plan = o2._direct_rematch_plan(ic2, now, now - 5.0)
    check('E2 profile fallback 8', bool(plan and plan.get('mode') == 8), str(plan))
    plan = o._direct_rematch_plan(ic2, now, now - 400.0)
    check('E3 lobby (outside settle, r67.70) direct',
          bool(plan and plan.get('mode') == 8
               and plan.get('settle') is False
               and plan.get('after_end_s') == 0.0), str(plan))
    plan = o._direct_rematch_plan(ic2, now, 0.0)
    check('E3b fresh start lobby direct',
          bool(plan and plan.get('mode') == 8
               and plan.get('settle') is False), str(plan))
    os.environ['ZSMJ_FAST_REMATCH'] = '0'
    plan = o._direct_rematch_plan(ic2, now, now - 5.0)
    check('E4 env off -> None', plan is None, str(plan))
    os.environ.pop('ZSMJ_FAST_REMATCH', None)
finally:
    mm._room_mode = _saved_profs[0]
    if _saved_profs[1] is None:
        os.environ.pop('ZSMJ_FAST_REMATCH', None)
    else:
        os.environ['ZSMJ_FAST_REMATCH'] = _saved_profs[1]

print('=== F source wiring ===')
src_main = inspect.getsource(GUI0._maybe_auto_match)
check('F1 cooldown uses direct wait',
      '_wait_s' in src_main and '_AUTO_MATCH_AFTER_END_S' in src_main)
check('F2 direct block replays with mode',
      'request_replay_lobby_match(_direct.get' in src_main)
check('F3 direct before click flow',
      src_main.find('_send_direct') >= 0 or
      src_main.find('request_replay_lobby_match(_direct.get') <
      src_main.find('request_replay_match_flow(_want)'))
check('F4 ban still there (fallback untouched)',
      'settle_no_frame' in src_main)
check('F5 直发等待大厅连接分支', '_direct_lobby_wait_ts' in src_main
      and 'direct_wait_lobby' in src_main)

print('done fails=%d' % len(FAILS), FAILS)
sys.exit(1 if FAILS else 0)
