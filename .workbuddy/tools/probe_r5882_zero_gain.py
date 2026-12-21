# -*- coding: utf-8 -*-
"""r58.82 探针：零提速/路线作废的 ⚠️谨慎副露 ⇒ 不代打。

## 用户 2026-11-10 晚（严查 6 场后拍板"要的"）

> 「谨慎+有役里"零提速/作废役路"的子集改归"不代打"档」

## 实锤（auto_debug_20261110.log，9 次谨慎自动执行里 3 例，3/3 局未和）

  19:39:15 碰东（场风）——判据原文「碰不改变向听（1）…本次碰提速 0，
    只为 1 番役把牌打小，不值得 | ⚠️ 不碰可立直/好型听」⇒ 失立直权
    ⇒ 第16手摸到听牌（进张4）无役可立 ⇒ 流局未听 -1500；
  19:55:14 碰发 / 21:42:26 碰9万——判据原文「⚠️ 七对子路线作废…
    （提速0，不为真提速弃整条路线）」⇒ 两局均未和。

## 本探针验什么

  A/B/C 今晚 3 例真实文案 ⇒ 不再自动执行（走 cancel，无 FIRE）
  D    r58.48 原放行口径（⚠️+有役+真提速）⇒ 仍然自动执行（不误伤）
  E    r58.80 文案（只提醒不自动碰）⇒ 仍然不代打（分层不串）
  F    ✅推荐+零提速（02:07:55 真实场面）⇒ 仍然执行（✅ 不经过本闸）
  G    回滚开关 ZSMJ_MELD_ZERO_GAIN_VETO=0 ⇒ 恢复旧行为
  H    源码：常量/否决块位置/回滚名

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5882_zero_gain.py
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

# —— 今晚 3 例真实文案（auto_debug_20261110.log 原文，截到判据段） ——
CASE_RIICHI_LOSS = (
    '🔔 ⚠️谨慎 可碰: 东（手中2张，西家刚出）→ 📌 碰不改变向听（1），'
    '速度上不吃亏 | ⚠️ 不碰可立直/好型听（向听1）—— 本次碰提速 0，'
    '只为 1 番役把牌打小，不值得 | 📌 碰后可做【役牌·东(自风·刻子)】'
    '（副露后仍有役） | 📌 场风/自风役牌，碰后确定有役！')
CASE_CHIITOI_HATSU = (
    '🔔 ⚠️谨慎 可碰: 发（手中2张，北家刚出）→ 📌 碰不改变向听（2），'
    '速度上不吃亏 | ⚠️ 七对子路线作废：门清4对（2向听），这次碰用掉'
    '其中的对子 —— 七对子是门清专役，副露即全废（提速0，不为真提速'
    '弃整条路线） | ✅ 碰后仍有役可做：【役牌】（东(场风·对子)，差1张成刻）'
    ' | ✅ 碰后可做【役牌·发(三元·刻子)】（副露后仍有役） | ✅ 三元牌(发)，'
    '碰后确定有役！')
CASE_CHIITOI_CHUN = (
    '🔔 ⚠️谨慎 可碰: 9万（手中2张，东家刚出）→ 📌 碰不改变向听（2），'
    '速度上不吃亏 | ⚠️ 七对子路线作废：门清4对（2向听），这次碰用掉'
    '其中的对子 —— 七对子是门清专役，副露即全废（提速0，不为真提速'
    '弃整条路线） | ✅ 碰后仍有役可做：【纯全带幺九】（仅2张非幺九，'
    '两巡内可成） | ✅ 碰幺九正是纯全/混全方向的原料')
# —— 对照组 ——
CTRL_R5848_SPEED = ('🔔 ⚠️谨慎 可碰: 3条 → ✅ 碰提速：向听 2→1 '
                    '‖ ✅ 碰后仍有役可做：【断幺九】')
CTRL_R5880_NOAUTO = (
    '🔔 ⚠️谨慎 可碰: 5条（手中2张，南家刚出）→ 📌 碰不改变向听（2），'
    '速度上不吃亏 | ⚠️ 役只能靠差若干张的远景、这一碰又废掉了立直、'
    '也没有第二条役路 —— 只提醒不自动碰 | ⚠️ 碰后只有远景役路：【对对和】')
CTRL_OK_ZERO_SPEED = (
    '🔔 ✅推荐 可碰: 7万（手中2张，东家刚出）→ 📌 碰不改变向听（1），'
    '速度上不吃亏 | ✅ 碰后可做【役牌·南(自风·刻子)】（副露后仍有役）')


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


def ran(txt, label):
    g, calls = mk()
    g._maybe_auto_meld(1, False, txt)
    stages = [c[0] for c in calls]
    print('[%s]' % label)
    return stages


print('[A] 19:39:15 碰东（失立直权案）⇒ 不代打')
_a = ran(CASE_RIICHI_LOSS, 'A')
chk('A1 走了 cancel', 'cancel' in _a, _a)
chk('A2 没有 SCHED/FIRE', not any(s in ('SCHED', 'FIRE') for s in _a), _a)

print('[B] 19:55:14 碰发（七对子作废案）⇒ 不代打')
_b = ran(CASE_CHIITOI_HATSU, 'B')
chk('B1 走了 cancel', 'cancel' in _b, _b)
chk('B2 没有 SCHED/FIRE（含「仍有役可做」放行词也被否决）',
    not any(s in ('SCHED', 'FIRE') for s in _b), _b)

print('[C] 21:42:26 碰9万（七对子作废案）⇒ 不代打')
_c = ran(CASE_CHIITOI_CHUN, 'C')
chk('C1 走了 cancel', 'cancel' in _c, _c)
chk('C2 没有 SCHED/FIRE', not any(s in ('SCHED', 'FIRE') for s in _c), _c)

print('[D] 对照：⚠️+有役+真提速（r58.48 原口径）⇒ 仍然自动执行')
_d = ran(CTRL_R5848_SPEED, 'D')
chk('D1 仍然排程/执行', any(s in ('SCHED', 'FIRE') for s in _d), _d)

print('[E] 对照：只提醒不自动碰（r58.80 文案）⇒ 仍不代打')
_e = ran(CTRL_R5880_NOAUTO, 'E')
chk('E1 走了 cancel', 'cancel' in _e, _e)
chk('E2 没有 SCHED/FIRE', not any(s in ('SCHED', 'FIRE') for s in _e), _e)

print('[F] 对照：✅推荐+零提速（02:07:55 场面）⇒ 仍然执行（✅ 不经本闸）')
# 真实产品里 ✅ 的 recommended=True 由上游调用方传入（_maybe_auto_meld
# 第 2 参），r58.82 否决块在 `if (not recommended) and AUTO_MELD_WARN:`
# 内部 ⇒ ✅ 路径根本不进闸。这里按真实调用方式传 True 验证不受影响。
_gF, callsF = mk()
_gF._maybe_auto_meld(1, True, CTRL_OK_ZERO_SPEED)
_f = [c[0] for c in callsF]
print('[F]')
chk('F1 仍然排程/执行', any(s in ('SCHED', 'FIRE') for s in _f), _f)

print('[G] 回滚：ZSMJ_MELD_ZERO_GAIN_VETO=0 ⇒ 恢复 r58.48 旧行为')
_old_veto = mod.MELD_ZERO_GAIN_VETO
try:
    mod.MELD_ZERO_GAIN_VETO = False
    g9, calls9 = mk()
    g9._maybe_auto_meld(1, False, CASE_RIICHI_LOSS)
    _g = [c[0] for c in calls9]
    chk('G1 关掉否决后重新排程', any(s in ('SCHED', 'FIRE') for s in _g), _g)
finally:
    mod.MELD_ZERO_GAIN_VETO = _old_veto

print('[H] 源码：常量 / 否决块位置 / 回滚名')
src = open(SRC, encoding='utf-8').read()
chk('H1 常量 MELD_ZERO_GAIN_VETO 存在且默认开',
    "ZSMJ_MELD_ZERO_GAIN_VETO', '1'" in src)
_k80 = src.find("and '只提醒不自动碰' in _w_txt")
_k82 = src.find('【r58.82】★零提速/路线作废')
_kfire = src.find('if _w_yaku:', _k82)
chk('H2 r58.82 否决块紧跟 r58.80 之后、在执行判断之前',
    0 < _k80 < _k82 < _kfire, (_k80, _k82, _kfire))
for phrase in ('路线作废', "提速 0' in _w_txt", "提速0' in _w_txt",
               '不碰可立直', '不吃可立直'):
    seg = src[_k82:_kfire]
    chk('H3 判据含「%s」' % phrase.split("'")[0][:6], phrase.split("'")[0] in seg
        or phrase in seg)

mod.auto_diag = _old_diag

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
