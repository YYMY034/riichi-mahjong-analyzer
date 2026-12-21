# -*- coding: utf-8 -*-
"""r58.48 探针：开了自动出牌 ⇒ ⚠️谨慎（有役）也自动执行。

## 用户原话（2026-11-04）

> 「这个我都开自动出牌了，就要程序自动判断然后进行操作的，
>   你要让他能自己判断要不要碰杠吃等所有操作」

## 背景

原口径：自动链**只代 ✅推荐**，`⚠️谨慎` 一律"不代打、等你点"。
但 `⚠️` 的语义是"**有代价**但可接受"（如废立直换提速），不是"不该做"。
用户开自动出牌 = 授权程序在这种权衡里自己拍板。

## 硬闸（不许放宽的）

  · ❌ 不推荐          —— 判据明确是亏的
  · ⚠️ 但**无役**       —— 无役副露荣和自摸都不成立，碰了纯亏牌
  · 全弃模式           —— 策略层面已决定不进攻
  · 服务器没给权限      —— 物理上做不到
  · 本巡已注入过副露    —— 防重

## 本探针验什么

  A ⚠️+有役 + 自动开 ⇒ recommended 被抬成 True（进入执行路径）
  B ⚠️+**无役** ⇒ 仍然不代打（recommended 保持 False）
  C ❌ ⇒ 仍然不动
  D 自动开关=关 ⇒ 一切照旧（不抬）
  E 全弃模式 ⇒ 不抬
  F 开关 `ZSMJ_AUTO_MELD_WARN=0` ⇒ 回到"只代 ✅"
  G 源码：抬的是 `recommended` 标记，没有改大段缩进结构

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5848_auto_meld_warn.py
"""
import io
import os
import re
import sys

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
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
G = mod.CompleteMahjongRecordEnhancedGUI

WARN_YAKU = ('🔔 ⚠️谨慎 可碰: 3条 → ✅ 碰提速：向听 2→1 '
             '‖ ✅ 碰后仍有役可做：【断幺九】')
WARN_NOYAKU = ('🔔 ⚠️谨慎 可碰: 3条 → ⚠️ 副露后无役，'
               '唯一役路【立直】被打断，和不了牌')
BAD = '🔔 ❌不推荐 可碰: 3条 → ❌ 副露后无役'


def mk(auto=True, fold=False, types=(2,)):
    g = G.__new__(G)
    import time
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
    # 产品是"延迟排程"不是立即 fire（`_AUTO_DELAY_MS` 缓冲）
    g._schedule_auto_meld = lambda *a, **k: calls.append(('SCHED', a))
    # 产品 `_schedule_auto_meld` 里用 `self.root.after(_AUTO_DELAY_MS, lambda:
    # self._fire_auto_meld(...))`。桩里没有 root ⇒ 异常被 `except` 吞掉，
    # 永远看不到 FIRE。给一个"立即执行回调"的假 root。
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

print('[A] ⚠️+有役 + 自动开 ⇒ 进入执行路径')
g, calls = mk()
g._maybe_auto_meld(1, False, WARN_YAKU)
_stages = [c[0] for c in calls]
chk('A1 没有走 cancel（不再替你关窗口）', 'cancel' not in _stages, _stages)
chk('A2 走到了权限闸（说明已按推荐处理）',
    any(c[0] == 'throttle' and 'meld_type' in str(c) for c in calls)
    or 'FIRE' in _stages, _stages)
g2, calls2 = mk(types=(3,))          # 给碰权限
g2._maybe_auto_meld(1, False, WARN_YAKU)
# 产品走 `_schedule_auto_meld`（延迟 _AUTO_DELAY_MS 后 fire），
# 不是立即 `_fire_auto_meld` —— 断言应认 SCHED 或 FIRE 任一。
chk('A3 有权限时真的排程了自动碰',
    any(c[0] in ('SCHED', 'FIRE') for c in calls2), [c[0] for c in calls2])

print('[B] ⚠️+无役 ⇒ 仍然不代打')
g3, calls3 = mk()
g3._maybe_auto_meld(1, False, WARN_NOYAKU)
chk('B1 走了 cancel（替你关窗口）',
    any(c[0] == 'cancel' for c in calls3), [c[0] for c in calls3])
chk('B2 没有 FIRE', not any(c[0] == 'FIRE' for c in calls3))

print('[C] ❌ ⇒ 仍然不动')
g4, calls4 = mk()
g4._maybe_auto_meld(1, False, BAD)
chk('C1 走了 cancel', any(c[0] == 'cancel' for c in calls4))
chk('C2 没有 FIRE', not any(c[0] == 'FIRE' for c in calls4))

print('[D] 自动开关=关 ⇒ 一切照旧')
g5, calls5 = mk(auto=False)
g5._maybe_auto_meld(1, False, WARN_YAKU)
# 开关关闭时会打一条 `meld_off` 说明（合理），只需保证**没有动作**
chk('D1 没有执行任何副露动作',
    not any(c[0] in ('SCHED', 'FIRE', 'cancel') for c in calls5),
    [c[0] for c in calls5])

print('[E] 全弃模式 ⇒ 不抬')
g6, calls6 = mk(fold=True)
g6._maybe_auto_meld(1, False, WARN_YAKU)
chk('E1 没有 FIRE', not any(c[0] == 'FIRE' for c in calls6),
    [c[0] for c in calls6])

print('[F] 开关关掉 ⇒ 回到"只代 ✅"')
_old = mod.AUTO_MELD_WARN
try:
    mod.AUTO_MELD_WARN = False
    g7, calls7 = mk(types=(3,))
    g7._maybe_auto_meld(1, False, WARN_YAKU)
    chk('F1 关掉后 ⚠️+有役 不再 FIRE',
        not any(c[0] == 'FIRE' for c in calls7), [c[0] for c in calls7])
    chk('F2 关掉后走 cancel', any(c[0] == 'cancel' for c in calls7))
finally:
    mod.AUTO_MELD_WARN = _old
mod.auto_diag = _old_diag

print('[G] 源码：抬的是 recommended 标记，没动大段缩进')
src = open(SRC, encoding='utf-8').read()
_k = src.find('# 【r58.48】⚠️谨慎 + 有役')
seg = src[_k:_k + 7000]  # r58.82: r58.79/80/82 长注释把 recommended=True 推远, 3000 字窗口早已溢出(补丁前距离 3496)
chk('G1 段内出现 recommended = True', 'recommended = True' in seg)
chk('G2 段在 `if not recommended:` 之前',
    0 <= _k < src.find('        if not recommended:'))
chk('G3 常量 AUTO_MELD_WARN 存在', 'AUTO_MELD_WARN =' in src)
_lines = src.split(chr(10))
_i0 = next(i for i, l in enumerate(_lines) if 'def _meld_alert_style' in l)
_i1 = _i0 + 1
while _i1 < len(_lines):
    _l = _lines[_i1]
    if _l.startswith('    def ') or _l.startswith('def '):
        break
    _i1 += 1
_fc = chr(10).join(_lines[_i0:_i1])
chk('G4 `_meld_alert_style` 未被误伤（有 return、无 r58.48 残留）',
    'r58.48' not in _fc and "return ('#ffb347'" in _fc,
    '函数体 %d 行' % (_i1 - _i0))

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
