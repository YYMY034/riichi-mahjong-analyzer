# -*- coding: utf-8 -*-
"""r59.00 探针：r58.82 拦下的零提速碰，窄放行为自动执行。

  S   源码结构（默认开 / 位置在 r58.82 否决之后 / 回滚名）
  A   关 ⇒ 11-10 三例真实文案仍然不代打（基线不变）
  B   开 + 无人立直 + 牌山30 ⇒ 零提速碰自动执行
  C   开 + 有人立直 ⇒ 仍然不代打
  D   开 + 牌山15 ⇒ 仍然不代打
  E   开 + 七对子路线作废 ⇒ 仍然不代打
  F   开 + r58.80「只提醒不自动碰」 ⇒ 仍然不代打（优先级不串）
  G   开 + ✅推荐路径 ⇒ 不受影响（本来就不进闸）
  H   开 + 对照：⚠️+真提速（r58.48 原口径） ⇒ 仍然自动执行
  I   开 + 关掉 r58.82 本体 ⇒ 恢复旧口径（层间组合）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5900_zero_gain_relax.py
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
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
G = mod.CompleteMahjongRecordEnhancedGUI

CASE_ZERO_PON = (
    '🔔 ⚠️谨慎 可碰: 东（手中2张，西家刚出）→ 📌 碰不改变向听（1），'
    '速度上不吃亏 | ⚠️ 不碰可立直/好型听（向听1）—— 本次碰提速 0，'
    '只为 1 番役把牌打小，不值得 | 📌 碰后可做【役牌·东(自风·刻子)】'
    '（副露后仍有役） | 📌 场风/自风役牌，碰后确定有役！')
CASE_CHIITOI = (
    '🔔 ⚠️谨慎 可碰: 发（手中2张，北家刚出）→ 📌 碰不改变向听（2），'
    '速度上不吃亏 | ⚠️ 七对子路线作废：门清4对（2向听），这次碰用掉'
    '其中的对子 —— 七对子是门清专役，副露即全废（提速0，不为真提速'
    '弃整条路线） | ✅ 碰后仍有役可做：【役牌】（东(场风·对子)，差1张成刻）'
    ' | ✅ 碰后可做【役牌·发(三元·刻子)】（副露后仍有役） | ✅ 三元牌(发)，'
    '碰后确定有役！')
CTRL_NOAUTO = (
    '🔔 ⚠️谨慎 可碰: 5条（手中2张，南家刚出）→ 📌 碰不改变向听（2），'
    '速度上不吃亏 | ⚠️ 役只能靠差若干张的远景、这一碰又废掉了立直、'
    '也没有第二条役路 —— 只提醒不自动碰 | ⚠️ 碰后只有远景役路：【对对和】')
CTRL_SPEED = '🔔 ⚠️谨慎 可碰: 3条 → ✅ 碰提速：向听 2→1 ‖ ✅ 碰后仍有役可做：【断幺九】'
CTRL_OK = ('🔔 ✅推荐 可碰: 7万（手中2张，东家刚出）→ 📌 碰不改变向听（1），'
           '速度上不吃亏 | ✅ 碰后可做【役牌·南(自风·刻子)】（副露后仍有役）')


def mk(auto=True, wall=30, riichi=()):
    g = G.__new__(G)
    calls = []
    g._auto_play_enabled = auto
    g._fold_mode_now = False
    g._auto_injected_this_turn = lambda k: False
    g._server_operations = {'types': [3]}
    g._server_operations_ts = time.time()
    g._auto_in_replay = lambda: False
    g._auto_diag_throttle = lambda *a, **k: calls.append(('throttle', a))
    g._schedule_auto_meld_cancel = lambda *a, **k: calls.append(('cancel',))
    g._fire_auto_meld = lambda *a, **k: calls.append(('FIRE', a))
    g._schedule_auto_meld = lambda *a, **k: calls.append(('SCHED', a))
    g.tiles_left = wall
    g.riichi_players = set(riichi)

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


P_SET = None


def ran(txt, relax, wall=30, riichi=(), label=''):
    mod.MELD_ZERO_GAIN_RELAX = bool(relax)
    g, calls = mk(wall=wall, riichi=riichi)
    g._maybe_auto_meld(1, False, txt)
    return [c[0] for c in calls]


print('=' * 72)
print('[S] 源码结构')
print('=' * 72)
src = open(SRC, encoding='utf-8').read()
chk('S1 常量默认关（2026-12-06 排查后回退）', "ZSMJ_MELD_ZERO_GAIN_RELAX', '0'" in src
    and mod.MELD_ZERO_GAIN_RELAX is False)
chk('S2 墙阈值常量默认 20', "ZSMJ_MELD_ZERO_GAIN_RELAX_WALL', '20'" in src
    and mod.MELD_ZERO_GAIN_RELAX_WALL == 20)
_k82 = src.find("【r58.82】★零提速/路线作废的 ⚠️谨慎副露 ⇒ 不代打★")
_k59 = src.find('【r59.00】零提速碰窄放行')
_k84 = src.find('【r58.84】断幺九近路放行', _k59)
_kfire = src.find('if _w_yaku:', _k84)
chk('S3 位置：r58.82 否决 < r59.00 放行 < r58.84 < 执行判断',
    0 < _k82 < _k59 < _k84 < _kfire, (_k82, _k59, _k84, _kfire))
chk('S4 放行条件含 路线作废排除/可碰:/无人立直/墙阈值',
    "'路线作废' not in _w_txt" in src and "'可碰:' in _w_txt" in src
    and '_opp_riichi_pos_set()' in src
    and 'MELD_ZERO_GAIN_RELAX_WALL' in src)

_orig_pos = G._opp_riichi_pos_set
G._opp_riichi_pos_set = lambda self: set(getattr(self, 'riichi_players', ()) or ())

print('=' * 72)
print('[A] 关：11-10 三类文案基线不变')
print('=' * 72)
a1 = ran(CASE_ZERO_PON, False, label='A1')
chk('A1 零提速碰仍然不代打', 'cancel' in a1 and not any(s in ('SCHED', 'FIRE') for s in a1), a1)
a2 = ran(CASE_CHIITOI, False, label='A2')
chk('A2 七对子作废仍然不代打', 'cancel' in a2 and not any(s in ('SCHED', 'FIRE') for s in a2), a2)
a3 = ran(CTRL_NOAUTO, False, label='A3')
chk('A3 只提醒不自动碰仍然不代打', 'cancel' in a3 and not any(s in ('SCHED', 'FIRE') for s in a3), a3)

print('=' * 72)
print('[B] 开 + 无人立直 + 牌山30 ⇒ 零提速碰放行')
print('=' * 72)
b1 = ran(CASE_ZERO_PON, True, wall=30, label='B1')
chk('B1 自动执行（SCHED/FIRE）', any(s in ('SCHED', 'FIRE') for s in b1), b1)
chk('B2 不走 cancel', 'cancel' not in b1, b1)
b2 = ran(CASE_ZERO_PON, True, wall=30, riichi=(2,), label='B2')
chk('B3 有人立直 ⇒ 仍然不代打', 'cancel' in b2 and not any(s in ('SCHED', 'FIRE') for s in b2), b2)
b3 = ran(CASE_ZERO_PON, True, wall=15, label='B3')
chk('B4 牌山15 ⇒ 仍然不代打', 'cancel' in b3 and not any(s in ('SCHED', 'FIRE') for s in b3), b3)

print('=' * 72)
print('[C] 开：路线作废 / 只提醒 / ✅ / 真提速 的层间不串')
print('=' * 72)
c1 = ran(CASE_CHIITOI, True, wall=30, label='C1')
chk('C1 七对子作废仍然不代打', 'cancel' in c1 and not any(s in ('SCHED', 'FIRE') for s in c1), c1)
c2 = ran(CTRL_NOAUTO, True, wall=30, label='C2')
chk('C2 只提醒不自动碰仍然不代打', 'cancel' in c2 and not any(s in ('SCHED', 'FIRE') for s in c2), c2)
c3g, c3 = mk(wall=30)
mod.MELD_ZERO_GAIN_RELAX = True
c3g._maybe_auto_meld(1, True, CTRL_OK)
_c3s = [x[0] for x in c3]
chk('C3 ✅推荐不受影响', any(x in ('SCHED', 'FIRE') for x in _c3s), _c3s)
c4 = ran(CTRL_SPEED, True, wall=30, label='C4')
chk('C4 ⚠️+真提速仍然自动执行', any(s in ('SCHED', 'FIRE') for s in c4), c4)

print('=' * 72)
print('[D] 层间组合：关掉 r58.82 本体')
print('=' * 72)
_old_veto = mod.MELD_ZERO_GAIN_VETO
try:
    mod.MELD_ZERO_GAIN_VETO = False
    mod.MELD_ZERO_GAIN_RELAX = True
    g9, calls9 = mk(wall=30)
    g9._maybe_auto_meld(1, False, CASE_ZERO_PON)
    _d1s = [x[0] for x in calls9]
    chk('D1 r58.82 关掉后恢复旧口径', any(x in ('SCHED', 'FIRE') for x in _d1s), _d1s)
finally:
    mod.MELD_ZERO_GAIN_VETO = _old_veto
    mod.MELD_ZERO_GAIN_RELAX = False

G._opp_riichi_pos_set = _orig_pos

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
