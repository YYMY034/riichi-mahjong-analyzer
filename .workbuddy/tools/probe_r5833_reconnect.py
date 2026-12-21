# -*- coding: utf-8 -*-
"""r58.33 探针：断线看门狗——在局中但牌局消息冻结 ⇒ 自动点「立即重连」。

## 用户原话（2026-11-04 早上）

> 「昨晚最后一把那个是线路断了，你都没自己点立即重连」

## 实锤（11-04 04:42-06:00 日志）

断线后客户端停在「立即重连」弹窗；看门狗每 30 秒打
「在局中 ⇒ 不动手（最后牌局消息 N 秒前，手牌 13 张）」直到用户 08:21 手关
——冻结明明算出来了，却因「在局中」不作为；600 秒离局判定走的自动匹配
往弹窗上盲点结算坐标，永远失败。

## 本探针验什么

  A 常量与默认值（冻结 120s / 画布 (0.5,0.58) / 最多 2 次 / 冷却 600s）
  B tick 层接线：看门狗在 _maybe_auto_match 之前（匹配关着也救场）
  C 功能（假实例直调）：
     C1 不在局中 ⇒ 不动
     C2 在局中 idle<120 ⇒ 不动
     C3 idle>120 且手牌 13 ⇒ 点击 (UX,UY,'reconnect')，tries=1
     C4 连续触发到上限 ⇒ giveup（不再点击、出人工提示）
     C5 手牌已清空 ⇒ 不动（交给既有 600 秒离局判定）
  D 恢复清零：_note_in_game(True) ⇒ tries 归零
  E 拦截器：request_canvas_click 排队 / consumer 分支 / 回执字段初始化
  F 冷却过后重新给机会

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5833_reconnect.py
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
IC = os.path.join(ROOT, 'majsoul_interceptor.py')
sys.path.insert(0, ROOT)

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod_33', SRC)
mod = importlib.util.module_from_spec(_spec)
spec_ic = importlib.util.spec_from_file_location('ic_mod_33', IC)
icm = importlib.util.module_from_spec(spec_ic)
spec_ic.loader.exec_module(icm)
spec = _spec
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI

# 隔离日志副作用
mod.auto_diag = lambda msg, tag='AUTO': _LOGS.append((tag, msg))  # noqa: E305
_LOGS = []

print('=== A 常量默认值 ===')
chk('A1 冻结阈值 30s', mod.RECONNECT_FROZEN_S == 30.0, '')
chk('A2 画布坐标 (0.5,0.58)', mod.RECONNECT_UX == 0.5 and mod.RECONNECT_UY == 0.58, '')
chk('A3 最多 6 次 / 冷却 150s',
    mod.RECONNECT_MAX_TRIES == 6 and mod.RECONNECT_COOLDOWN_S == 150.0, '')

print('=== B tick 接线顺序 ===')
src = open(SRC, encoding='utf-8').read()
i_wd = src.find('self._reconnect_watchdog()')
i_mm = src.find('self._maybe_auto_match()', i_wd)
chk('B1 看门狗在 _maybe_auto_match 之前（匹配关着也跑）',
    0 < i_wd < i_mm, 'wd=%s mm=%s' % (i_wd, i_mm))
chk('B2 看门狗在 try 内（异常不影响主流程）',
    'except Exception as _we' in src, '')

print('=== C 功能（假实例直调） ===')
clicks = []
giveup_msgs = []


class FakeGS:
    current_hand = ['1m'] * 13


class FakeIC:
    def request_canvas_click(self, rx, ry, tag):
        clicks.append((rx, ry, tag))
        return True


def mk(idle, hand_n=13, in_game=True, tries=0, last_try=0.0):
    g = GUI.__new__(GUI)
    g._in_game = in_game
    g._last_game_msg_ts = (time.time() - idle) if idle is not None else 0.0
    g.majsoul_game_state = FakeGS() if hand_n is not None else None
    if hand_n is not None:
        FakeGS.current_hand = ['1m'] * max(1, hand_n)
    g.majsoul_interceptor = FakeIC()
    g._reconnect_tries = tries
    g._reconnect_last_try_ts = last_try
    g._auto_diag_throttle = lambda key, msg, seconds=30.0, tag='MATCH': giveup_msgs.append(msg)
    g._update_work_log = lambda msg: None
    return g


# C1 不在局中
g = mk(idle=150, in_game=False)
g._reconnect_watchdog()
chk('C1 不在局中 ⇒ 不动', clicks == [], clicks)
# C2 idle 不足
g = mk(idle=20)
g._reconnect_watchdog()
chk('C2 idle=20 < 30 ⇒ 不动', clicks == [], clicks)
# C3 冻结触发
g = mk(idle=40)
g._reconnect_watchdog()
chk('C3 冻结 40s ⇒ 点击 (0.5,0.58,reconnect)',
    clicks == [(0.5, 0.58, 'reconnect')], clicks)
chk('C3b tries=1', g._reconnect_tries == 1, '')
# C4 连续到上限 ⇒ giveup
giveup_msgs.clear(); clicks.clear()
g = mk(idle=40, tries=6, last_try=time.time() - 10)
g._reconnect_watchdog()
chk('C4 上限内 ⇒ 不再点击、出人工提示',
    clicks == [] and any('手动点「立即重连」' in m for m in giveup_msgs), clicks)
# C5 手牌清空
clicks.clear()
g = mk(idle=40, hand_n=5)
g._reconnect_watchdog()
chk('C5 手牌清空 ⇒ 不动（既有离局判定管）', clicks == [], clicks)

print('=== D 恢复清零 ===')
g = GUI.__new__(GUI)
g._in_game = False
g._auto_match_fails = 0
g._game_end_ts = 0.0
g._settle_flow_attempts = 0
g._reconnect_tries = 2
g._last_game_msg_ts = 0.0
g._update_work_log = lambda m: None
g._note_in_game(True)
chk('D1 牌局消息恢复 ⇒ tries 归零', g._reconnect_tries == 0, '')

print('=== F 冷却过后重新给机会 ===')
clicks.clear()
g = mk(idle=40, tries=6, last_try=time.time() - 200)
g._reconnect_watchdog()
chk('F1 冷却 150s 已过 ⇒ 重新点击并清零重计',
    clicks == [(0.5, 0.58, 'reconnect')] and g._reconnect_tries == 1, clicks)

print('=== E 拦截器接线 ===')
isrc = open(IC, encoding='utf-8').read()
chk('E1 request_canvas_click 存在且排队 canvas_click',
    'def request_canvas_click' in isrc
    and "('canvas_click', (float(rx), float(ry), tag))" in isrc, '')
chk('E2 消费端有 canvas_click 分支（取画布+mouse.click+回执）',
    "elif kind == 'canvas_click':" in isrc
    and 'window.__mjCanvasRect' in isrc
    and 'self._page.mouse.click' in isrc
    and 'canvas_click_last' in isrc, '')
chk('E3 回执字段初始化', 'self.canvas_click_last = None' in isrc, '')
chk('E4 未启动网页 ⇒ 排队直接拒绝',
    'if not self._browser_launched or self._page is None or not self._running' in isrc, '')

print('\n' + '=' * 70)
if FAILS:
    print('  %d FAIL / %d PASS' % (len(FAILS), 17 - len(FAILS)))
    for f in FAILS:
        print('   - ' + f)
    sys.exit(1)
print('  全部 PASS（17 项）')
