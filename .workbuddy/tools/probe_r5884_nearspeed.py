# -*- coding: utf-8 -*-
"""r58.84 探针：断幺九近路放行 —— 真提速+近役 ⇒ 自动执行。

## 实测账（常量 NEAR_YAKU_OPEN 处）
  黑盒 12 局：18.5% 门清中盘决策是卡死形；真实日志 52 次/天
  「断幺九…两巡内可成」⚠️谨慎副露带真提速，全被 r58.80 拦。

## 本探针验什么
  A 00:54:01 真实文案（碰 6筒，提速 2→1 + 断幺九两巡内可成）
    + NEAR_YAKU_OPEN=True ⇒ 自动执行
  B 同文案 + 开关关（默认）⇒ 仍不代打（行为不变）
  C 零提速近路（碰不改变向听 + 断幺九近路）⇒ 仍不代打（r58.82 继续拦）
  D r58.82 零提速否决文案（无断幺九）⇒ 仍不代打（不误伤）
  E 源码：常量默认关 / 放行臂在 r58.82 之后

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5884_nearspeed.py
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

# 00:54:01 真实文案（auto_debug_20261110.log）
CASE_NEAR_SPEED = (
    '🔔 ⚠️谨慎 可碰: 6筒（手中2张，北家刚出）→ ✅ 碰提速：向听 2→1，'
    '做牌速度约 2 倍 | ⚠️ 役只能靠差2张的远景、这一碰又废掉了立直、'
    '也没有第二条役路 —— 只提醒不自动碰 | ⚠️ 碰后只有远景役路：【断幺九】'
    '（暗手剩2张幺九，两巡内可成）（差一步，按当前牌型可成） | 📌 手牌有2张幺九')
CASE_NEAR_ZERO = (
    '🔔 ⚠️谨慎 可碰: 2筒（手中2张，东家刚出）→ 📌 碰不改变向听（2），'
    '速度上不吃亏 | ⚠️ 役只能靠差2张的远景、这一碰又废掉了立直、'
    '也没有第二条役路 —— 只提醒不自动碰 | ⚠️ 碰后只有远景役路：【断幺九】'
    '（暗手剩2张幺九，两巡内可成）（差一步，按当前牌型可成）')
CTRL_R5882 = (
    '🔔 ⚠️谨慎 可碰: 东（手中2张，西家刚出）→ 📌 碰不改变向听（1），'
    '速度上不吃亏 | ⚠️ 不碰可立直/好型听（向听1）—— 本次碰提速 0，'
    '只为 1 番役把牌打小，不值得 | 📌 碰后可做【役牌·东(自风·刻子)】')


def mk(auto=True, fold=False, types=(3,)):
    g = G.__new__(G)
    calls = []
    g._auto_play_enabled = auto
    g._fold_mode_now = fold
    g._auto_injected_this_turn = lambda k: False
    g._server_operations = {'types': list(types)}
    g._server_operations_ts = time.time()
    g._auto_in_replay = lambda: False
    g._auto_diag_throttle = lambda *a, **k: calls.append(('throttle', a))
    g._schedule_auto_meld_cancel = lambda *a, **k: calls.append(('cancel',))
    g._fire_auto_meld = lambda *a, **k: calls.append(('FIRE', a))
    g._schedule_auto_meld = lambda *a, **k: calls.append(('SCHED', a))

    class _Root(object):
        def after(self, _ms, fn):
            try:
                fn()
            except Exception:
                pass

        def withdraw(self):
            pass

        def destroy(self):
            pass
    g.root = _Root()
    g._meld_advice_this_turn = None
    return g, calls


_old_diag = mod.auto_diag
mod.auto_diag = lambda m, tag='AUTO': None

print('[A] 断幺九近路+真提速 + 开关开 ⇒ 自动执行')
mod.NEAR_YAKU_OPEN = True
ga, ca = mk()
ga._maybe_auto_meld(1, False, CASE_NEAR_SPEED)
_a = [c[0] for c in ca]
chk('A1 排程/执行', any(s in ('SCHED', 'FIRE') for s in _a), _a)

print('[B] 同文案 + 开关关（默认）⇒ 仍不代打')
mod.NEAR_YAKU_OPEN = False
gb, cb = mk()
gb._maybe_auto_meld(1, False, CASE_NEAR_SPEED)
_b = [c[0] for c in cb]
chk('B1 走 cancel', 'cancel' in _b, _b)
chk('B2 没有 SCHED/FIRE', not any(s in ('SCHED', 'FIRE') for s in _b), _b)

print('[C] 零提速近路 ⇒ 仍不代打（r58.82 继续拦）')
mod.NEAR_YAKU_OPEN = True
gc, cc = mk()
gc._maybe_auto_meld(1, False, CASE_NEAR_ZERO)
_c = [c[0] for c in cc]
chk('C1 走 cancel', 'cancel' in _c, _c)
chk('C2 没有 SCHED/FIRE', not any(s in ('SCHED', 'FIRE') for s in _c), _c)

print('[D] r58.82 文案（无断幺九）⇒ 仍不代打（不误伤）')
gd, cd = mk()
gd._maybe_auto_meld(1, False, CTRL_R5882)
_d = [c[0] for c in cd]
chk('D1 走 cancel', 'cancel' in _d, _d)
chk('D2 没有 SCHED/FIRE', not any(s in ('SCHED', 'FIRE') for s in _d), _d)
mod.NEAR_YAKU_OPEN = False

print('[E] 源码')
src = open(SRC, encoding='utf-8').read()
chk('E1 NEAR_YAKU_OPEN 默认关', "ZSMJ_NEAR_YAKU_OPEN', '0'" in src)
_k82 = src.find("【r58.82】★零提速/路线作废")
_k84 = src.find("【r58.84】断幺九近路放行：真提速")
_kfire = src.find('if _w_yaku:', _k84)
chk('E2 r58.84 在 r58.82 之后、执行判断之前', 0 < _k82 < _k84 < _kfire,
    (_k82, _k84, _kfire))

mod.auto_diag = _old_diag
print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
