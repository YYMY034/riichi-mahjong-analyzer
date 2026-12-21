import importlib.util
import os
import sys
import time

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ.pop('ZSMJ_MATCH_CLICK_FLOW', None)
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('m6785', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
FAILS = []


def chk(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        FAILS.append(name)


class FakeIC:
    def __init__(self, frame_ok=True, lobby_urls=True, lobby_age=11.0):
        self.frame_ok = frame_ok
        self._lobby_ws_urls = {'wss://lobby'} if lobby_urls else set()
        self._lobby_ws_first_ts = (time.time() - lobby_age
                                   if lobby_age is not None else 0.0)
        self.replay_calls = []
        self.flow_calls = []
        self.match_started_ts = 0.0
        self.last_match_sent_ts = 0.0
        self.match_last_error = None
        self._pending = False

    def is_connected(self):
        return True

    def is_click_recording(self):
        return False

    def has_match_frame_for_mode(self, mode):
        return self.frame_ok

    def has_lobby_match_frame(self):
        return self.frame_ok

    def is_matching(self):
        return self._pending

    def request_replay_lobby_match(self, mode=None):
        self.replay_calls.append(mode)
        return 88

    def request_replay_match_flow(self, kind=None):
        self.flow_calls.append(kind)
        return 5

    def flow_kinds(self):
        return {'lobby', 'settle'}

    def lobby_match_info(self):
        return {'match_mode': 8}


def mk(ic, end_ts=0.0):
    o = GUI.__new__(GUI)
    o._auto_match_enabled = True
    o.majsoul_interceptor = ic
    o._app_started_ts = time.time() - 100
    o._in_game = False
    o._game_end_ts = end_ts
    o._auto_match_next_try = 0.0
    o._auto_match_fails = 0
    o._last_match_mode = 8
    o._direct_lobby_wait_ts = 0.0
    o._auto_match_hint_ts = 0.0
    o._diag_throttle = {}
    o.mini_overlay = None
    o.logs = []
    o.hints = []
    o._auto_diag_throttle = lambda key, msg, seconds=10.0, tag='AUTO': o.logs.append(msg)
    o._update_work_log = lambda m: o.logs.append(m)
    o._auto_match_hint = lambda t: o.hints.append(t)
    return o


print('=== A 直发可用：只发帧不点击 ===')
ic = FakeIC(frame_ok=True, lobby_urls=True)
o = mk(ic)
o._maybe_auto_match()
chk('A1 调用了直发帧', ic.replay_calls == [8], ic.replay_calls)
chk('A2 点击流程未被调用', ic.flow_calls == [], ic.flow_calls)
chk('A3 日志是直发', any('直发匹配帧' in m for m in o.logs), o.logs[:2])

print('=== A0 刚进大厅不足 10 秒：等待不发送 ===')
ic = FakeIC(frame_ok=True, lobby_urls=True, lobby_age=3.0)
o = mk(ic)
o._maybe_auto_match()
chk('A0a 未发帧', ic.replay_calls == [], ic.replay_calls)
chk('A0b 未点击', ic.flow_calls == [], ic.flow_calls)
chk('A0c 等待日志', any('进大厅' in m for m in o.logs), o.logs[:3])
ic = FakeIC(frame_ok=True, lobby_urls=True, lobby_age=None)
o = mk(ic)
o._maybe_auto_match()
chk('A0d 大厅时间戳缺失也等待', ic.replay_calls == [], ic.replay_calls)

print('=== B 未学到帧：也不点击 ===')
ic = FakeIC(frame_ok=False, lobby_urls=True)
o = mk(ic)
o._maybe_auto_match()
chk('B1 没走点击流程', ic.flow_calls == [], ic.flow_calls)
chk('B2 没发帧', ic.replay_calls == [], ic.replay_calls)
chk('B3 提示手动点一次学帧', any('手动点一次' in h for h in o.hints), o.hints)

print('=== C 结算窗口有帧：等 15s 后直发 ===')
ic = FakeIC(frame_ok=True, lobby_urls=True)
o = mk(ic, end_ts=time.time() - 5.0)
o._maybe_auto_match()
chk('C1 冷却中不动作', ic.replay_calls == [] and ic.flow_calls == [],
    (ic.replay_calls, ic.flow_calls))
icm = FakeIC(frame_ok=True, lobby_urls=True)
om = mk(icm, end_ts=time.time() - 12.0)
om._maybe_auto_match()
chk('C1b 12 秒仍在冷却（15 秒才发）', icm.replay_calls == [], icm.replay_calls)
ic2 = FakeIC(frame_ok=True, lobby_urls=True)
o2 = mk(ic2, end_ts=time.time() - 20.0)
o2._maybe_auto_match()
chk('C2 过冷却后直发', ic2.replay_calls == [8] and ic2.flow_calls == [],
    (ic2.replay_calls, ic2.flow_calls))

print('=== D 大厅连接未就绪：等待不点击 ===')
ic = FakeIC(frame_ok=True, lobby_urls=False)
o = mk(ic)
o._maybe_auto_match()
chk('D1 不点击', ic.flow_calls == [], ic.flow_calls)
chk('D2 待命日志', any('待命' in m for m in o.logs), o.logs[:2])

print('=== E 回滚开关：ZSMJ_MATCH_CLICK_FLOW=1 恢复点击 ===')
ic = FakeIC(frame_ok=False, lobby_urls=True)
o = mk(ic)
mod._AUTO_MATCH_CLICK_FLOW = True
try:
    o._maybe_auto_match()
finally:
    mod._AUTO_MATCH_CLICK_FLOW = False
chk('E1 开关=1 时走点击流程', ic.flow_calls == ['lobby'], ic.flow_calls)

print('=== F 默认常量 ===')
chk('F1 点击流程默认关', mod._AUTO_MATCH_CLICK_FLOW is False)

print('done fails=%d' % len(FAILS), FAILS)
sys.exit(1 if FAILS else 0)
