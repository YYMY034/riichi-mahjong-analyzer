import importlib.util
import inspect
import json
import os
import queue
import sys
import time

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6767', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
_w0 = sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


class ReplyQ:
    def __init__(self, payload):
        self.payload = payload
        self.timeouts = []

    def get(self, timeout=None):
        self.timeouts.append(timeout)
        if self.payload is None:
            raise queue.Empty
        return self.payload

    def get_nowait(self):
        raise queue.Empty


def mk_pipe_obj(payload):
    o = GUI0.__new__(GUI0)
    o._ako_last_event_kind = 'tsumo'
    o._ako_ensure_pipe = lambda: True
    o._ako_queue = ReplyQ(payload)
    o._ako_tsumo_ts = 0
    o._ako_last_dahai_ts = 0
    o._ako_round_start_ts = 0
    o._ako_written = []
    o._ako_pipe_write = lambda ev: (o._ako_written.append(ev) or True)
    o._ako_drain_stale = lambda: 0
    o._ako_kill_pipe = lambda: None
    o._ako_last_msg_ts = time.time()
    o._ako_pipe_start_ts = time.time() - 20.0
    o._ako_ask_timeout_streak = 0
    return o


check('A1 AKO_RANKED_SLICE_S 默认 0.0（不切 2s）', mod.AKO_RANKED_SLICE_S == 0.0, mod.AKO_RANKED_SLICE_S)

ranked_dahai = json.dumps([
    {'moves': [{'type': 'dahai', 'pai': '6p'}], 'score': -1.0},
    {'moves': [{'type': 'dahai', 'pai': '9m'}], 'score': -2.0},
])
o = mk_pipe_obj(ranked_dahai)
r_unranked = o._ako_ask(ranked=False)
check('A2 ranked=False 收到 __ask2 格式也能正常解析，不再丢弃返回 None',
      r_unranked is not None and r_unranked.get('pai') == '6p'
      and isinstance(r_unranked.get('ranked'), list), r_unranked)
check('A3 热管道单次 __ask 拿满完整预算（>=4.0s）',
      o._ako_queue.timeouts[-1] >= 4.0, o._ako_queue.timeouts[-1])

o_rk = mk_pipe_obj(ranked_dahai)
r_rk = o_rk._ako_ask(ranked=True)
check('A4 热管道 __ask2 默认不切 2s，同样拿满预算（>=4.0s）',
      r_rk is not None and o_rk._ako_queue.timeouts[-1] >= 4.0, o_rk._ako_queue.timeouts[-1])

ranked_ankan = json.dumps([
    {'moves': [{'type': 'ankan', 'actor': 0, 'consumed': ['3p', '3p', '3p', '3p']}], 'score': -10.0},
    {'moves': [{'type': 'dahai', 'pai': '8s'}], 'score': -12.0},
])
o_an = mk_pipe_obj(ranked_ankan)
r_an = o_an._ako_ask(ranked=True)
check('B1 __ask2 首选 ankan（无 pai 只有 consumed）⇒ 原样返回 ankan + pai=3p',
      r_an is not None and r_an.get('type') == 'ankan' and r_an.get('pai') == '3p'
      and isinstance(r_an.get('ranked'), list), r_an)

ranked_kakan = json.dumps([
    {'moves': [{'type': 'kakan', 'actor': 0, 'pai': 'E', 'consumed': ['E', 'E', 'E']}], 'score': -5.0},
    {'moves': [{'type': 'dahai', 'pai': 'E'}], 'score': -6.0},
])
o_kk = mk_pipe_obj(ranked_kakan)
r_kk = o_kk._ako_ask(ranked=True)
check('B2 __ask2 首选 kakan ⇒ 原样返回 kakan + pai=E',
      r_kk is not None and r_kk.get('type') == 'kakan' and r_kk.get('pai') == 'E', r_kk)

plain_ankan = json.dumps([{'type': 'ankan', 'actor': 0, 'consumed': ['5m', '5m', '5m', '5mr']}])
o_pan = mk_pipe_obj(plain_ankan)
r_pan = o_pan._ako_ask(ranked=False)
check('B3 __ask 返回 ankan（无 pai）⇒ 从 consumed 补出 pai',
      r_pan is not None and r_pan.get('type') == 'ankan' and r_pan.get('pai') == '5m', r_pan)


def mk_dispatch(op_types):
    o = GUI0.__new__(GUI0)
    o._ako_on = True
    o._ako_pending = True
    o._ako_kan_verdict = 'unset'
    o._ako_timeout_n = 0
    o._server_operations = {'types': list(op_types)} if op_types is not None else None
    o._auto_diag_throttle = lambda *a, **k: None
    o.calls = []
    o._ako_ask = lambda ranked=False: (o.calls.append(bool(ranked)) or {'pai': '2s', 'reach': False})
    return o


o1 = mk_dispatch([1])
cn1 = o1._ako_take_answer()
check('C1 普通出牌（types=[1]）只发单次 __ask（ranked=False）',
      cn1 == '2条' and o1.calls == [False], (cn1, o1.calls))

o2 = mk_dispatch([1, 7])
v2 = o2._ako_consume_answer()
check('C2 无杠权限的立直询问（types=[1,7]）只发单次 __ask（ranked=False）',
      v2 and v2.get('pai') == '2s' and o2.calls == [False], (v2, o2.calls))

o3 = mk_dispatch([1, 4])
o3._ako_ask = lambda ranked=False: (
    o3.calls.append(bool(ranked))
    or {'type': 'ankan', 'pai': '3p', 'ranked': json.loads(ranked_ankan)})
v3 = o3._ako_consume_answer()
check('C3 有暗杠权限（types=[1,4]）发单次 __ask2（ranked=True）并拿到 ankan',
      v3 and v3.get('type') == 'ankan' and o3.calls == [True], (v3, o3.calls))

o4 = mk_dispatch([1, 6])
o4._ako_tsumo_ts = time.time() - 4.3
o4._ako_ask = lambda ranked=False: (o4.calls.append(bool(ranked)) or None)
v4 = o4._ako_consume_answer()
check('C4 满预算超时后不二次补发 __ask 塞管道（calls 长度恒为 1）',
      v4 is None and o4.calls == [True], (v4, o4.calls))

src_core = inspect.getsource(GUI0._smart_discard_analysis_core)
check('D1 _ri_ako_only 带 not self._my_riichi_flag() 守卫',
      'not self._my_riichi_flag()' in src_core)

o_ri = GUI0.__new__(GUI0)
o_ri._auto_play_enabled = True
o_ri._my_riichi_flag = lambda: True
asked_in_riichi = []
o_ri._ako_consume_answer = lambda: asked_in_riichi.append(1)
o_ri._maybe_auto_riichi({'verdict': '📌已立直（我）', 'state': 'already'})
check('D2 已立直状态下调 _maybe_auto_riichi 立即退出、不问 ako',
      asked_in_riichi == [], asked_in_riichi)

if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
