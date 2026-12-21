import importlib.util
import os
import sys
import time
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6746', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))
_MT = mod.MahjongTile


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


print('[A] 仲裁等待时长 → 落地缓冲')
o = GUI0.__new__(GUI0)
o._ako_last_meld_wait_s = 0
check('A1 没等 ako ⇒ 1 秒缓冲不变', o._meld_fire_delay_ms() == 1000, o._meld_fire_delay_ms())
o._ako_last_meld_wait_s = 1.4
check('A2 等了 1.4 秒 ⇒ 仍 1 秒', o._meld_fire_delay_ms() == 1000)
o._ako_last_meld_wait_s = 1.5
check('A3 等满 1.5 秒 ⇒ 压到 250ms', o._meld_fire_delay_ms() == 250)
o._ako_last_meld_wait_s = 3.9
check('A4 等满 3.9 秒 ⇒ 250ms（给服务器窗口留余量）', o._meld_fire_delay_ms() == 250)
del o._ako_last_meld_wait_s
check('A5 字段缺失 ⇒ 回落 1 秒', o._meld_fire_delay_ms() == 1000)

print()
print('[B] 仲裁层记录等待时长')
o = GUI0.__new__(GUI0)
o._ako_meld_wait_seen = None

def _peek(t):
    time.sleep(0.06)
    return {'type': 'pon', 'pai': '5p', 'consumed': ['5p', '5p'],
            'moves': [{'type': 'pon'}]}
o._ako_peek_reaction = _peek
o._ako_post_meld_answer = None
o._auto_chi_preferred = None
o.player_hands = {'east': [_MT('pin', 5), _MT('pin', 5), _MT('man', 9)]}
o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
o._set_meld_alert = lambda *a, **k: None
diags.clear()
res = o._ako_meld_arbiter_apply(1, False, '⚠️谨慎 可碰: 5筒', (1, 3))
check('B1 接管结果不变', res == (1, True), res)
check('B2 记下等待时长（>=0.05s）',
      float(getattr(o, '_ako_last_meld_wait_s', 0) or 0) >= 0.05,
      getattr(o, '_ako_last_meld_wait_s', None))

print()
print('[C] 接线')
src = open(SRC, encoding='utf-8').read()
check('C1 默认预算 4.0 秒',
      abs(float(getattr(mod, 'AKOCHAN_MELD_TIMEOUT_S', 0)) - 4.0) < 1e-9,
      getattr(mod, 'AKOCHAN_MELD_TIMEOUT_S', None))
check('C2 落地排程用自适应缓冲',
      'self.root.after(self._meld_fire_delay_ms(),' in src)
check('C3 仲裁记录等待时长',
      "self._ako_last_meld_wait_s = time.time() - _arb_t0" in src)
check('C4 窗口封顶 4.6 秒没动',
      "deadline = min(deadline, _win_end + AKOCHAN_WINDOW_S)" in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')