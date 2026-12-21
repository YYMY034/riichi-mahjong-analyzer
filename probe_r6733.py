import importlib.util
import inspect
import json
import os
import queue
import subprocess
import sys
import time

os.environ['ZSMJ_AKOCHAN'] = '1'
os.environ.pop('ZSMJ_AKO_HU_LAST', None)
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_guiW', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


class Nil(object):
    def __getattr__(self, n):
        if n.startswith('__'):
            raise AttributeError(n)
        return Nil()

    def __call__(self, *a, **k):
        return Nil()

    def __bool__(self):
        return False


class ProbeGUI(GUI0):
    def __getattr__(self, n):
        if n.startswith('__'):
            raise AttributeError(n)
        return Nil()


diags = []
logs = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))


class IC(object):
    def __init__(self):
        self.calls = []

    def request_input_chi_peng_gang(self, op_type, index=0):
        self.calls.append((op_type, index))
        return 71


def mk_hu(rank=4, verdict='decline', ako_on=True, types=(8, 9)):
    o = ProbeGUI.__new__(ProbeGUI)
    o._auto_play_enabled = True
    o._auto_in_replay = lambda: False
    o._auto_same_window = lambda *a: True
    o._server_operations = {'types': list(types)}
    o._get_field_status = lambda: {'rank': rank}
    o._ako_on = ako_on
    o.majsoul_interceptor = IC()
    o._auto_mark_injected = lambda *a: None
    o._schedule_auto_op_verify = lambda *a, **k: None
    o._update_work_log = lambda m, *a, **k: logs.append(str(m))
    o._retry_hu = lambda *a, **k: None
    o._ask_calls = []
    if verdict == 'raise':
        def _v(b):
            raise RuntimeError('boom')
    else:
        def _v(b, _s=verdict):
            o._ask_calls.append(b)
            return _s
    o._ako_hu_verdict = _v
    return o


print('[A] 常量与开关')
check('A1 默认开', getattr(mod, 'AUTO_HU_AKO_LAST', None) is True, getattr(mod, 'AUTO_HU_AKO_LAST', None))
check('A2 预算默认 2.5 秒', abs(float(getattr(mod, 'AUTO_HU_AKO_BUDGET_S', 0)) - 2.5) < 1e-9,
      getattr(mod, 'AUTO_HU_AKO_BUDGET_S', None))
env2 = dict(os.environ)
env2['ZSMJ_AKO_HU_LAST'] = '0'
env2['PYTHONDONTWRITEBYTECODE'] = '1'
code2 = ('import importlib.util, os, sys' + chr(10) +
         's = importlib.util.spec_from_file_location("m5", sys.argv[1])' + chr(10) +
         'm = importlib.util.module_from_spec(s)' + chr(10) +
         'sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[1])))' + chr(10) +
         's.loader.exec_module(m)' + chr(10) +
         'print("@@" + repr(getattr(m, "AUTO_HU_AKO_LAST", None)))')
r2 = subprocess.run([sys.executable, '-c', code2, SRC], capture_output=True, env=env2, cwd=ROOT, timeout=600)
out2 = [l for l in r2.stdout.decode('utf-8', 'replace').split(chr(10)) if l.startswith('@@')]
check('A3 ZSMJ_AKO_HU_LAST=0 ⇒ 常量 False', (out2[-1][2:].strip() if out2 else 'ERR') == 'False',
      out2[-1][2:].strip() if out2 else r2.stderr.decode('utf-8', 'replace')[-200:])

print()
print('[B] _ako_hu_verdict 解析')


def mk_verdict(kind='tsumo', ako_on=True, pipe=True, ensure=True):
    o = ProbeGUI.__new__(ProbeGUI)
    o._ako_on = ako_on
    o._ako_last_event_kind = kind
    o._ako_ensure_pipe = lambda: ensure
    o._ako_queue = queue.Queue()
    o._ako_drain_stale = lambda: None
    o._written = []
    o._ako_pipe_write = lambda ev: o._written.append(ev) or pipe
    o._killed = []
    o._ako_kill_pipe = lambda: o._killed.append(1)
    return o


if hasattr(GUI0, '_ako_hu_verdict'):
    o = mk_verdict()
    o._ako_queue.put(b'[{"type":"hora","pai":"6s"}]')
    check('B1 顶层 hora ⇒ hora', o._ako_hu_verdict(1.0) == 'hora' and o._written == [{'type': '__ask'}],
          (o._written,))
    o = mk_verdict()
    o._ako_queue.put(b'[{"type":"dahai","pai":"2s"}]')
    check('B2 dahai ⇒ decline', o._ako_hu_verdict(1.0) == 'decline')
    o = mk_verdict(kind='dahai')
    o._ako_queue.put(b'[{"type":"reach"},{"type":"dahai","pai":"5p"}]')
    check('B3 reach+dahai ⇒ decline（不把立直当和牌）', o._ako_hu_verdict(1.0) == 'decline')
    o = mk_verdict()
    check('B4 无回应 ⇒ None', o._ako_hu_verdict(0.3) is None)
    o = mk_verdict()
    o._ako_queue.put(b'not json')
    check('B5 垃圾输出 ⇒ None 且杀管道', o._ako_hu_verdict(0.3) is None and o._killed == [1], o._killed)
    o = mk_verdict(kind='reach')
    check('B6 非法状态（刚立直）不询问', o._ako_hu_verdict(1.0) is None and o._written == [])
    o = mk_verdict(ako_on=False)
    check('B7 akochan 未接管不询问', o._ako_hu_verdict(1.0) is None and o._written == [])
    o = mk_verdict(pipe=False)
    check('B8 管道写失败 ⇒ None', o._ako_hu_verdict(0.3) is None)
else:
    check('B1 _ako_hu_verdict 存在', False)

print()
print('[C] _fire_auto_hu 第四名闸门（真方法）')
diags.clear()
logs.clear()
o = mk_hu(rank=4, verdict='decline')
o._fire_auto_hu(8)
check('C1 第四名+akochan 不和 ⇒ 不注入自摸', o.majsoul_interceptor.calls == []
      and any('第四名不自动自摸' in m for t, m in diags) and any('第四名不自动自摸' in m for m in logs),
      (o.majsoul_interceptor.calls, diags[-1:]))
o = mk_hu(rank=4, verdict='hora')
o._fire_auto_hu(8)
check('C2 第四名+akochan 要和 ⇒ 照常注入', o.majsoul_interceptor.calls == [(8, 0)], o.majsoul_interceptor.calls)
o = mk_hu(rank=4, verdict=None)
o._fire_auto_hu(8)
check('C3 第四名+裁决拿不到（超时）⇒ 保底仍注入', o.majsoul_interceptor.calls == [(8, 0)], o.majsoul_interceptor.calls)
o = mk_hu(rank=4, verdict='raise')
o._fire_auto_hu(8)
check('C4 第四名+裁决抛异常 ⇒ 保底仍注入', o.majsoul_interceptor.calls == [(8, 0)], o.majsoul_interceptor.calls)
o = mk_hu(rank=3, verdict='decline')
o._fire_auto_hu(8)
check('C5 第三名不询问、照常注入', o.majsoul_interceptor.calls == [(8, 0)] and o._ask_calls == [],
      (o.majsoul_interceptor.calls, o._ask_calls))
o = mk_hu(rank=4, verdict='decline', ako_on=False)
o._fire_auto_hu(8)
check('C6 akochan 未接管 ⇒ 不询问、照常注入', o.majsoul_interceptor.calls == [(8, 0)] and o._ask_calls == [],
      (o.majsoul_interceptor.calls, o._ask_calls))
mod.AUTO_HU_AKO_LAST = False
o = mk_hu(rank=4, verdict='decline')
o._fire_auto_hu(8)
check('C7 关掉开关 ⇒ 不询问、照常注入', o.majsoul_interceptor.calls == [(8, 0)] and o._ask_calls == [],
      (o.majsoul_interceptor.calls, o._ask_calls))
mod.AUTO_HU_AKO_LAST = True
o = mk_hu(rank=4, verdict='decline')
o._fire_auto_hu(9)
check('C8 荣和口同样生效', o.majsoul_interceptor.calls == []
      and any('第四名不自动荣和' in m for t, m in diags), diags[-1:])
o = mk_hu(rank=4, verdict='decline')
o._fire_auto_hu(8, op_ts=time.time() - 1.0)
b1 = o._ask_calls[:]
o = mk_hu(rank=4, verdict='decline')
o._fire_auto_hu(8, op_ts=time.time() - 3.9)
b2 = o._ask_calls[:]
check('C9 预算按权限窗封顶（早窗口 2.5 / 晚窗口 0.6）',
      b1 and b2 and abs(b1[0] - 2.5) < 0.2 and abs(b2[0] - 0.6) < 0.05, (b1, b2))
o = mk_hu(rank=4, verdict='decline', types=(1,))
o._fire_auto_hu(8)
check('C10 权限已收回 ⇒ 原地不动、不询问', o.majsoul_interceptor.calls == [] and o._ask_calls == [])

print()
print('[D] 串行化与接线')
src_ask = inspect.getsource(GUI0._ako_ask)
src_v = inspect.getsource(GUI0._ako_hu_verdict) if hasattr(GUI0, '_ako_hu_verdict') else ''
src_fire = inspect.getsource(GUI0._fire_auto_hu)
lock = getattr(mod, '_AKO_ASK_LOCK', None)
check('D1 模块里有真锁', lock is not None and all(hasattr(lock, x) for x in ('acquire', 'release', 'locked')), lock)
check('D2 _ako_ask 的询问段在锁内', 'with _AKO_ASK_LOCK:' in src_ask
      and src_ask.index('with _AKO_ASK_LOCK:') < src_ask.index("__ask2' if ranked else '__ask'"), '')
check('D3 _ako_hu_verdict 的询问段在锁内', 'with _AKO_ASK_LOCK:' in src_v
      and src_v.index('with _AKO_ASK_LOCK:') < src_v.index("{'type': '__ask'}"), '')
i_op = src_fire.find("if op_type not in (op.get('types') or [])")
i_gate = src_fire.find('_ako_hu_verdict(')
i_inj = src_fire.find('request_input_chi_peng_gang(')
check('D4 闸门在权限复核之后、注入之前', 0 <= i_op < i_gate < i_inj, (i_op, i_gate, i_inj))
check('D5 用当前排名判定第四', "_get_field_status() or {}).get('rank')" in src_fire)

print()
print('[E] 真引擎端到端（record 20261211 #142 第 59 事件：kf0 要和 / kf4 要不和）')
AKO = os.path.join(ROOT, '.workbuddy', 'akochan_src', 'system.exe')
REC = os.path.join(ROOT, 'logs', 'ako_record_20261211.jsonl')
if not (os.path.isfile(AKO) and os.path.isfile(REC)):
    print('SKIP 没有引擎或 record')
else:
    rec = None
    with open(REC, encoding='utf-8') as f:
        for i, line in enumerate(f, 1):
            if i == 142:
                rec = json.loads(line).get('record') or []
                break
    if not rec or len(rec) <= 59:
        print('SKIP record 长度不足', len(rec or []))
    else:
        def ask_engine(kf):
            env = dict(os.environ)
            env['OMP_NUM_THREADS'] = '4'
            p = subprocess.Popen([AKO, 'pipe', '_tactics_live.json', '0'],
                                 cwd=os.path.dirname(AKO), stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            try:
                def w(ev):
                    p.stdin.write((json.dumps(ev, separators=(',', ':')) + chr(10)).encode('utf-8'))
                    p.stdin.flush()
                w({'type': 'start_game', 'kyoku_first': kf, 'aka_flag': True})
                for ev in rec[:60]:
                    w(ev)
                w({'type': '__ask'})
                t0 = time.time()
                line = b''
                while time.time() - t0 < 120:
                    line = p.stdout.readline()
                    if line.strip():
                        break
                mv = json.loads(line.decode('utf-8', 'replace')) if line.strip() else []
                return mv[0].get('type') if mv and isinstance(mv[0], dict) else None
            finally:
                try:
                    p.stdin.close()
                except Exception:
                    pass
                try:
                    p.wait(timeout=5)
                except Exception:
                    p.kill()
        t4 = ask_engine(4)
        t0 = ask_engine(0)
        check('E1 kf=4（现在上桌的口径）在该点选择不胡', t4 == 'dahai', t4)
        check('E2 kf=0 同点选择胡（说明闸门确实能看到分歧）', t0 == 'hora', t0)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')