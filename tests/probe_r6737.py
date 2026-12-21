import inspect
import importlib.util
import os
import queue
import sys
import threading
import time
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6737', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


print('[A] 副露询问时长')
check('A1 默认 4.0 秒（2.2→3.2→4.0）', abs(float(getattr(mod, 'AKOCHAN_MELD_TIMEOUT_S', 0)) - 4.0) < 1e-9,
      getattr(mod, 'AKOCHAN_MELD_TIMEOUT_S', None))
env2 = dict(os.environ)
env2['ZSMJ_AKOCHAN_MELD_TIMEOUT'] = '0.7'
env2['PYTHONDONTWRITEBYTECODE'] = '1'
code2 = ('import importlib.util, os, sys' + chr(10) +
         's = importlib.util.spec_from_file_location("m6", sys.argv[1])' + chr(10) +
         'm = importlib.util.module_from_spec(s)' + chr(10) +
         'sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[1])))' + chr(10) +
         's.loader.exec_module(m)' + chr(10) +
         'print("@@" + repr(m.AKOCHAN_MELD_TIMEOUT_S))')
r2 = subprocess.run([sys.executable, '-c', code2, SRC], capture_output=True, env=env2, cwd=ROOT, timeout=600) \
    if False else None


def mk_peek():
    o = GUI0.__new__(GUI0)
    o._ako_on = True
    o._ako_last_event_kind = 'dahai'
    o._ako_ensure_pipe = lambda: True
    o._ako_queue = queue.Queue()
    o._ako_drain_stale = lambda: None
    o._written = []
    o._ako_pipe_write = lambda ev: o._written.append(ev) or True
    o._ako_kill_pipe = lambda: None
    o._ako_last_dahai_ts = 0
    return o


print()
print('[B] 副露询问与出牌询问共用一把锁（不再互相抢答）')
o = mk_peek()
o._ako_queue.put(b'[{"type":"pon","pai":"5p","consumed":["5p","5p"]}]')
check('B1 锁空闲时正常拿到 ako 答复', (o._ako_peek_reaction(1.0) or {}).get('type') == 'pon',
      o._written)
busy = mod._AKO_ASK_LOCK
busy.acquire()
o2 = mk_peek()
t0 = time.time()
res = o2._ako_peek_reaction(0.3)
dt = time.time() - t0
busy.release()
check('B2 锁被出牌询问占住时，副露询问按预算快速放弃（不卡 3.2 秒）',
      res is None and dt < 0.9, (res, round(dt, 2)))
check('B3 放弃时没有写管道（不会抢走别人的答复）', o2._written == [], o2._written)
src_peek = inspect.getsource(GUI0._ako_peek_reaction)
check('B4 源码里用同一把 _AKO_ASK_LOCK', '_AKO_ASK_LOCK' in src_peek and '_lk.acquire' in src_peek)

print()
print('[C] ako 说“过”时留痕（原判不推荐的那类窗口）')
diags.clear()
o = GUI0.__new__(GUI0)
o._ako_peek_reaction = lambda t: {'type': 'none', 'moves': [{'type': 'none'}]}
o._automeld = []
pr, rec = o._ako_meld_arbiter_apply(1, False, '🔔 ❌不推荐 可碰: 1万', [3])
check('C1 原判不推荐 + ako 过 ⇒ 保持不推荐', rec is False and pr == 1, (pr, rec))
check('C2 打出「akochan 也过」日志', any('akochan 也过' in m for t, m in diags), diags[-2:])
diags.clear()
pr2, rec2 = o._ako_meld_arbiter_apply(1, True, '🔔 ✅推荐 可碰: 永', [3])
check('C3 原判推荐 + ako 过 ⇒ 否决（原行为不变）', rec2 is False and any('副露否决' in m for t, m in diags),
      (pr2, rec2, diags[-1:]))

print()
print('[D] 接管路径不变')
o._ako_peek_reaction = lambda t: {'type': 'pon', 'pai': '5p', 'consumed': ['5p', '5p'],
                                  'moves': [{'type': 'pon'}]}
o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
o.player_hands = {'east': [mod.MahjongTile('pin', 5), mod.MahjongTile('pin', 5),
                           mod.MahjongTile('pin', 5)]}
o._set_meld_alert = lambda *a, **k: None
pr3, rec3 = o._ako_meld_arbiter_apply(1, False, '🔔 ❌不推荐 可碰: 5筒', [3])
check('D1 原判不推荐 + ako 要碰 ⇒ 接管执行（碰的优先级=1）', rec3 is True and pr3 == 1, (pr3, rec3))

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')