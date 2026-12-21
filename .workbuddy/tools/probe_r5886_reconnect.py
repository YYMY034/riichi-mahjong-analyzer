# -*- coding: utf-8 -*-
"""r58.86 探针：断线重连的耐心与页面死自动重启。

## 实测账（2026-11-11 19:29 / 21:59 两次断联）
  · 两次点击间隔 3 秒（弹窗来不及响应），6 秒烧完 2 次机会；
  · "596 秒后再试"的承诺被 10 分钟离局判定抢先，重试永远轮不到；
  · 21:59 点击后 1 分钟页面彻底关闭 ⇒ 程序躺平（无重试无重启浏览器）
    ⇒ 用户只能 Alt+F4。

## 本探针验什么
  A 首次冻结 ⇒ 点击 1 次，tries=1
  B 间隔不足(3s) ⇒ 不再点（节流）
  C 间隔过线(16s) ⇒ 点击第 2 次
  D 试满 6 次 + 冷却未到 ⇒ 只播报不点击
  E 冷却过后 ⇒ 计数清零重新点击
  F 页面已死 ⇒ 自动调 _launch_majsoul_with_debug（60s 节流）
  G 页面已死 + 自动重启关 ⇒ 只提示不动作
  H 源码：常量默认 6/150/15/开

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5886_reconnect.py
"""
import io
import os
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → %s' % str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
G = mod.CompleteMahjongRecordEnhancedGUI

_old_diag = mod.auto_diag
mod.auto_diag = lambda m, tag='MATCH': None


class _IC(object):
    """拦截器桩：可控制页面死活与点击排队。"""

    def __init__(self, alive=True):
        self.alive = alive
        self.clicks = []

    def _is_browser_alive(self):
        return self.alive

    def request_canvas_click(self, ux, uy, kind):
        self.clicks.append((ux, uy, kind))
        return True


def mk(alive=True, tries=0, last_try=0.0, relaunch=True):
    g = G.__new__(G)
    g.calls = {'click': 0, 'relaunch': 0, 'log': 0}
    ic = _IC(alive)

    _orig_click = ic.request_canvas_click

    def _click(ux, uy, kind):
        g.calls['click'] += 1
        return _orig_click(ux, uy, kind)
    ic.request_canvas_click = _click
    g.majsoul_interceptor = ic
    g._reconnect_tries = tries
    g._reconnect_last_try_ts = last_try
    g._reconnect_relaunch_ts = 0.0
    mod.RECONNECT_RELAUNCH = relaunch

    def _relaunch():
        g.calls['relaunch'] += 1
    g._launch_majsoul_with_debug = _relaunch
    g._update_work_log = lambda m: g.calls.__setitem__('log', g.calls['log'] + 1)
    g._auto_diag_throttle = lambda *a, **k: g.calls.setdefault('thr', []).append(a[0])
    return g


now = time.time()

print('[A] 首次冻结 ⇒ 点击 1 次')
g = mk(tries=0)
G._handle_frozen_game(g, 125.0, 13)
chk('A1 点击 1 次', g.calls['click'] == 1, g.calls)
chk('A2 tries=1', g._reconnect_tries == 1)

print('[B] 3 秒后再调 ⇒ 节流不点击')
G._handle_frozen_game(g, 128.0, 13)
chk('B1 仍只有 1 次点击', g.calls['click'] == 1, g.calls)

print('[C] 16 秒后 ⇒ 点击第 2 次')
g._reconnect_last_try_ts = now - 16
G._handle_frozen_game(g, 141.0, 13)
chk('C1 点击 2 次', g.calls['click'] == 2, g.calls)
chk('C2 tries=2', g._reconnect_tries == 2)

print('[D] 试满 6 次 + 冷却未到 ⇒ 只播报')
g._reconnect_tries = 6
g._reconnect_last_try_ts = now - 10
G._handle_frozen_game(g, 300.0, 13)
chk('D1 没有新点击', g.calls['click'] == 2, g.calls)
chk('D2 走了 giveup 播报', 'reconnect_giveup' in g.calls.get('thr', []),
    g.calls.get('thr'))

print('[E] 冷却过后 ⇒ 清零重试')
g._reconnect_last_try_ts = now - 200
G._handle_frozen_game(g, 400.0, 13)
chk('E1 又点击了', g.calls['click'] == 3, g.calls)
chk('E2 tries 重置后=1', g._reconnect_tries == 1, g._reconnect_tries)

print('[F] 页面已死 ⇒ 自动重启浏览器（60s 节流）')
g2 = mk(alive=False, tries=0)
G._handle_frozen_game(g2, 125.0, 13)
chk('F1 调了重启浏览器', g2.calls['relaunch'] == 1, g2.calls)
chk('F2 没有盲点画布', g2.calls['click'] == 0, g2.calls)
chk('F3 tries 记 1 次', g2._reconnect_tries == 1)
g2._reconnect_last_try_ts = now - 61
G._handle_frozen_game(g2, 200.0, 13)
chk('F4 60 秒节流：不重复重启', g2.calls['relaunch'] == 1, g2.calls)

print('[G] 页面已死 + 自动重启关 ⇒ 只提示')
g3 = mk(alive=False, relaunch=False)
G._handle_frozen_game(g3, 125.0, 13)
chk('G1 不重启不点击', g3.calls['relaunch'] == 0 and g3.calls['click'] == 0,
    g3.calls)
chk('G2 有提示', 'reconnect_deadpage' in g3.calls.get('thr', []))

print('[H] 源码常量')
src = open(SRC, encoding='utf-8').read()
chk('H1 MAX_TRIES 默认 6', "ZSMJ_RECONNECT_MAX_TRIES', '6'" in src)
chk('H2 COOLDOWN 默认 150', "ZSMJ_RECONNECT_COOLDOWN', '150'" in src)
chk('H3 GAP 默认 15', "ZSMJ_RECONNECT_GAP', '15'" in src)
chk('H4 RELAUNCH 默认开', "ZSMJ_RECONNECT_RELAUNCH', '1'" in src)

mod.auto_diag = _old_diag
print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
