# -*- coding: utf-8 -*-
"""【r57.36】弃和（全弃）中不许显示 `✅推荐` —— 显示与决策同源。

## 实盘锤死（2026-10-27 16:20:55 → 16:20:56）

    16:20:55  面板 `🔔 ✅推荐 可碰: 4万`
    16:20:56  `🤖 自动跳过吃/碰/杠已注入（seq=65392，非推荐…）`
    用户："为什么后面有一句说推荐碰四万又没碰了"

两行互相打脸。根因：`_fold_mode_now=True`（场况判定弃和）⇒
`_maybe_auto_meld` 的 meld_fold 分支**静默跳过**（这是决策层，本来就该跳），
但显示层只看裁决 —— `tag = "✅推荐" if recommended`。

## 两道缺口（缺任一条都拦不住）

① `_meld_disp_state(recommended, fold_now)`：裁决 ✅ + 弃和中 ⇒ 标记降成
   "仅提醒"，并要求追加"全弃不进攻"说明；
② `_meld_alert_display_text`：**旧实现遇到自带 ✅ 前缀的文本直接原样返回**
   （`if text.startswith('✅'): return text`）⇒ 就算 ① 把 recommended 置
   False，大字位照样印「✅推荐 可碰: 4万」。必须让 recommended 决定
   ✅ 前缀的去留。

## 断言
A. 非弃和 + 裁决 ✅ ⇒ 照旧 ✅推荐（不许把正常推荐一起降掉）
B. 弃和 + 裁决 ✅ ⇒ 标记 False，且要求追加"全弃"说明
C. 弃和 + 裁决本就非 ✅ ⇒ 不重复追加说明（避免每发牌都刷一行 🚫）
D. 大字位：recommended=False 时 `✅推荐` 必须消失、换成"⚠️不推荐"
E. 大字位：recommended=True 时输出与旧口径**逐字节一致**（不退化）
F. `⚠️ / ❌ / 🚨` 自带前缀的提醒不受影响（无役警告不能被改写）
G. 端到端：`_set_meld_alert(..., recommended=False)` 落库的 flag 真的驱动
   文案（不是只在调用点算完就丢）

用法：python probe_r5736_fold_disp.py [源码路径]
"""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
if os.path.dirname(os.path.abspath(SRC)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))

spec = importlib.util.spec_from_file_location('mj_fold36', SRC)
MOD = importlib.util.module_from_spec(spec)
sys.modules['mj_fold36'] = MOD
spec.loader.exec_module(MOD)
MOD.auto_diag = lambda *a, **k: None

G = MOD.CompleteMahjongRecordEnhancedGUI

P = F = 0
FAILS = []


def chk(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  [PASS] %s' % name)
    else:
        F += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, extra))


print('=' * 74)
print(' r57.36 弃和中不显示 ✅推荐 · 显示与决策同源')
print('=' * 74)

# ---------------- A~C: 显示标记判定 ----------------
print('\n[A~C] _meld_disp_state（纯函数）')
_a = G._meld_disp_state(True, False)
print('  裁决✅ + 非弃和 → %s' % (_a,))
chk('A1 非弃和照旧推荐', _a == (True, False), str(_a))

_b = G._meld_disp_state(True, True)
print('  裁决✅ + 弃和   → %s' % (_b,))
chk('B1 弃和中标记降 False', _b[0] is False, str(_b))
chk('B2 要求追加"全弃"说明', _b[1] is True, str(_b))

_c = G._meld_disp_state(False, True)
print('  裁决⚠️ + 弃和   → %s' % (_c,))
chk('C1 本来就不推荐 ⇒ 不重复追加说明', _c == (False, False), str(_c))
_d = G._meld_disp_state(False, False)
chk('C2 都不满足 ⇒ (False, False)', _d == (False, False), str(_d))

# ---------------- D~F: 大字位文案 ----------------
print('\n[D] 大字位：recommended=False 时 ✅推荐 必须消失')
_txt_bug = G._meld_alert_display_text(
    {'text': '🔔 ✅推荐 可碰: 4万', 'recommended': False})
print('    实盘那条（4万）→ %r' % _txt_bug)
chk('D1 不再出现 ✅', '✅' not in _txt_bug, _txt_bug)
chk('D2 明确写"不推荐"', '不推荐' in _txt_bug, _txt_bug)
chk('D3 保留动作信息（可碰: 4万）',
    '可碰' in _txt_bug and '4万' in _txt_bug, _txt_bug)

print('\n[E] 大字位：recommended=True 输出不许退化')
_txt_ok = G._meld_alert_display_text(
    {'text': '🔔 ✅推荐 可碰: 4万', 'recommended': True})
print('    → %r' % _txt_ok)
chk('E1 与旧口径逐字节一致（"✅推荐 可碰: 4万"）',
    _txt_ok == '✅推荐 可碰: 4万', _txt_ok)
_txt_ok2 = G._meld_alert_display_text(
    {'text': '🔔 可碰: 5筒', 'recommended': True})
print('    无裁决前缀 + 推荐 → %r' % _txt_ok2)
chk('E2 无前缀文本仍按旧口径前置"✅推荐 "',
    _txt_ok2 == '✅推荐 可碰: 5筒', _txt_ok2)

print('\n[F] ⚠️/❌/🚨 自带前缀不受影响')
for _t in ('🔔 ⚠️谨慎 可吃: 5筒', '🔔 ❌不推荐 可碰: 1万',
           '🚨 无役警告：和不了牌'):
    _o = G._meld_alert_display_text({'text': _t, 'recommended': False})
    _o2 = G._meld_alert_display_text({'text': _t, 'recommended': True})
    _want = _t[1:].lstrip() if _t.startswith('🔔') else _t.strip()
    print('    %-22r → %r / %r' % (_t, _o, _o2))
    chk('F 原样返回：%s' % _t[:_t.index('：') if '：' in _t else 8],
        _o == _o2 == _want, '%r / %r ≠ %r' % (_o, _o2, _want))

# ---------------- G: 端到端（flag 真的进提醒状态）----------------
print('\n[G] 端到端：_set_meld_alert 落库的 recommended 真的驱动文案')
_g = G.__new__(G)
_g._meld_alert_ttl = 5
_g._render_meld_alert = lambda *a, **k: None
_g._meld_alert_tick = lambda *a, **k: None
_g._shorten_meld_short_text = lambda t: t
_g._set_meld_alert('🔔 ✅推荐 可碰: 4万', 1, False)
_st = getattr(_g, '_meld_alert', None) or {}
print('    alert=%s' % ({k: v for k, v in _st.items() if k != 'expires_at'},))
chk('G1 recommended 落库为 False', _st.get('recommended') is False, str(_st))
_shown = G._meld_alert_display_text(_st)
print('    大字位最终文案 → %r' % _shown)
chk('G2 大字位不再写 ✅推荐', '✅' not in _shown, _shown)

# 反向：正常推荐仍闪亮推荐
_g._set_meld_alert('🔔 ✅推荐 可碰: 4万', 1, True)
_st2 = getattr(_g, '_meld_alert', None) or {}
_shown2 = G._meld_alert_display_text(_st2)
print('    正常推荐 → %r' % _shown2)
chk('G3 正常推荐不退化', _shown2 == '✅推荐 可碰: 4万', _shown2)

print('\n' + '=' * 74)
print(' 合计 %d PASS / %d FAIL' % (P, F))
if FAILS:
    for x in FAILS:
        print('   FAIL: %s' % x)
print('=' * 74)
sys.exit(0 if F == 0 else 1)
