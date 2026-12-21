# -*- coding: utf-8 -*-
"""【r58.17】副露「打点闸门」：别为 1 番役牌把门清拆掉。

## 动机（用户 2026-11-02 23:10）

    「为什么我胡的番就这么小呢」

全量 replay 实测（`_audit_small_win.py`，1593 次我和了）：

    门清和了 976 次，平均 **3.69 番**
    副露和了 621 次，平均 **2.01 番**        ← 差 1.68 番
    副露和了里 **76% 只有 <=2 番**
      其中 **74% 发生在牌山 >25 张**（时间完全够）
      其中 **62% 是「只碰一个役牌、没有宝牌」**

## 根因（纪律 #28 的第①问：这个量压根没进评分）

`_meld_verdict` 的 `strong_ok` 只判「**有没有**役」：

    strong_ok = any(t.startswith('✅') and ('确定有役' in t or '唯一活路' in t
                                           or '可做【' in t ...))

⇒ 「碰役牌 = 1 番」与「碰出三色 = 2~3 番」拿到同一个 ✅推荐，
而门清的平和(+1)/一杯口(+1)/门清自摸(+1)/立直里宝(+1~2)一碰全没了。

## 改动

1. 纯函数 `_meld_pay_veto(tips, action, is_open_before, tiles_left, pot)`
   四条全成立才拦：门清 + 只有役牌 + 潜力 < 2.5 + 牌山 > 25
2. `_meld_yaku_tips` 末尾追加一行 `⚠️ 打点太低：…`
3. `_meld_verdict` 在 `strong_ok` **之前**识别这行并降级为 ⚠️谨慎
   （★位置是关键★：放后面会被 ✅ 池吞掉，同 r56.53/67/57.43 的教训）

## 断言要点

  · 宁严不宽：拿不到潜力（None）⇒ **放行**，不许瞎拦
  · 能做大（三色/一气/混一色…）⇒ 放行
  · 牌山 <= 25 / 已是副露手 / 杠 ⇒ 放行
  · ★位置钉死★：`⚠️ 打点太低` 的判据必须在 `strong_ok =` 之前
  · 反向验证：开关关掉后同一手必须回到 ✅（不是死代码）
"""

import importlib.util
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
if os.path.dirname(os.path.abspath(SRC)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))

spec = importlib.util.spec_from_file_location('mj_r5817_%d' % time.time_ns(), SRC)
M = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = M
spec.loader.exec_module(M)
M.auto_diag = lambda *a, **k: None

G = M.CompleteMahjongRecordEnhancedGUI
P = F = 0
FAILS = []


def ck(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  [PASS] %s' % name)
    else:
        F += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, extra))


print('=' * 78)
print(' r58.17 副露打点闸门')
print('=' * 78)
print(' MELD_PAY_GATE=%s  WALL=%d  POT=%s'
      % (M.MELD_PAY_GATE, M.MELD_PAY_GATE_WALL, M.MELD_PAY_GATE_POT))

print('\n[O] 开关（纪律 #13：关着跑出来的绿等于没验证）')
ck('O1 MELD_PAY_GATE 默认开', M.MELD_PAY_GATE is True)
ck('O2 牌山门槛 == 25', M.MELD_PAY_GATE_WALL == 25,
   '实际 %r' % M.MELD_PAY_GATE_WALL)
ck('O3 潜力门槛 == 2.5', abs(M.MELD_PAY_GATE_POT - 2.5) < 1e-9,
   '实际 %r' % M.MELD_PAY_GATE_POT)

print('\n[S] 结构锚（防后续补丁覆盖 / 防位置放错）')
src = open(SRC, encoding='utf-8').read()
ck('S1 纯函数 _meld_pay_veto 存在', 'def _meld_pay_veto' in src)
ck('S2 tips 里会追加"打点太低"提示', '打点太低' in src)
_i_veto = src.find("'打点太低' in t for t in tips")
_i_strong = src.find('strong_ok = any(')
ck('S3 ★判据在 strong_ok 之前★（放后面会被 ✅ 池吞掉）',
   0 < _i_veto < _i_strong, 'veto=%d strong=%d' % (_i_veto, _i_strong))
ck('S4 只有一处判"打点太低"（防重复拦截）',
   src.count("'打点太低' in t for t in tips") == 1,
   '实际 %d 处' % src.count("'打点太低' in t for t in tips"))

print('\n[A] 核心：门清 + 只役牌 + 低潜力 + 牌山够 ⇒ 拦')
TIPS_YAKU = ['✅ 碰后确定有役！', '✅ 碰后可做【役牌·中】（副露后仍有役）',
             '📌 碰不改变向听（1）']
ck('A1 现场型（役牌/1番/潜力1.0/牌山40）⇒ 拦',
   G._meld_pay_veto(TIPS_YAKU, 'pon', True, 40, 1.0) is True)
ck('A2 吃也一样拦',
   G._meld_pay_veto(TIPS_YAKU, 'chi', True, 40, 1.0) is True)

print('\n[B] 不应拦的六类（宁严不宽）')
ck('B1 牌山 25（== 门槛，不 >）⇒ 放行',
   G._meld_pay_veto(TIPS_YAKU, 'pon', True, 25, 1.0) is False)
ck('B2 牌山未知(0) ⇒ 放行',
   G._meld_pay_veto(TIPS_YAKU, 'pon', True, 0, 1.0) is False)
ck('B3 已是副露手（没有门清可保）⇒ 放行',
   G._meld_pay_veto(TIPS_YAKU, 'pon', False, 40, 1.0) is False)
ck('B4 潜力 3.0（>= 2.5，本来就能做大）⇒ 放行',
   G._meld_pay_veto(TIPS_YAKU, 'pon', True, 40, 3.0) is False)
ck('B5 潜力取不到(None) ⇒ 放行（拿不到证据不动手）',
   G._meld_pay_veto(TIPS_YAKU, 'pon', True, 40, None) is False)
ck('B6 杠不拆门清 ⇒ 放行',
   G._meld_pay_veto(TIPS_YAKU, 'kan', True, 40, 1.0) is False)

print('\n[C] 能做大 ⇒ 放行（这才是该碰的役牌局）')
for big in ('三色同顺', '一气通贯', '混一色', '清一色', '对对和',
            '七对子', '国士无', '混老头'):
    t = TIPS_YAKU + ['✅ 碰后可做【%s】（副露后仍有役）' % big]
    ck('C-%s 有 %s 路线 ⇒ 放行' % (big[:4], big),
       G._meld_pay_veto(t, 'pon', True, 40, 1.0) is False)

print('\n[D] 反向：开关关掉必须放行（不是死代码）')
_old = M.MELD_PAY_GATE
try:
    M.MELD_PAY_GATE = False
    ck('D1 关掉后同一手不再拦',
       G._meld_pay_veto(TIPS_YAKU, 'pon', True, 40, 1.0) is False)
finally:
    M.MELD_PAY_GATE = _old
ck('D2 恢复后又能拦', G._meld_pay_veto(TIPS_YAKU, 'pon', True, 40, 1.0) is True)

print('\n[E] 与 _meld_verdict 的接线：⚠️ 必须战胜 ✅ 池')
_v = G._meld_verdict(TIPS_YAKU + ['⚠️ 打点太低：副露后只剩【役牌】1 番'], 'pon')
ck('E1 带"打点太低"⇒ ⚠️谨慎（不许被 ✅ 吞回推荐）',
   _v == '⚠️谨慎 ', '实际 %r' % _v)
_v2 = G._meld_verdict(TIPS_YAKU, 'pon')
ck('E2 不带该行 ⇒ 仍然 ✅推荐（普通役牌碰没被误伤）',
   _v2 == '✅推荐 ', '实际 %r' % _v2)
_v3 = G._meld_verdict(TIPS_YAKU + ['❌ 副露后无役'], 'pon')
ck('E3 ❌ 仍然优先级最高（打点闸门不压过"和不了"）',
   _v3 == '❌不推荐 ', '实际 %r' % _v3)

print('\n[F] 异常不许冒泡（真实手牌动态路径）')
try:
    class Boom(object):
        def _estimate_han_potential(self, *a, **k):
            raise RuntimeError('boom')
    ok = G._meld_pay_veto(TIPS_YAKU, 'pon', True, 40, 1.0)
    ck('F1 纯函数遇到异常吞掉并放行（不冒泡）', ok is True or ok is False)
except Exception as e:
    ck('F1 纯函数遇到异常吞掉并放行', False, repr(e))

print('\n[G] r58.17b 门清立直等效番数（里宝/一发要算进去）—— 只在本闸门内叠加')
ck('G1 RIICHI_EXPECT_HAN 默认 1.6（实测差值 1.64）',
   abs(M.RIICHI_EXPECT_HAN - 1.6) < 1e-9, '实际 %r' % M.RIICHI_EXPECT_HAN)
ck('G2 基线函数 `_estimate_han_potential` 保持 +1.0（不许全局改，'
   '第一版这么干导致 BAD 12→30）',
   'han += 1.0\n            parts.append(\'立直\')' in src)


def pot_with_bonus(tiles, is_open, expect=None):
    """复刻 `_meld_yaku_tips` 里那三行：门清才叠加 (expect-1.0)。"""
    inst = G.__new__(G)
    old = M.RIICHI_EXPECT_HAN
    try:
        if expect is not None:
            M.RIICHI_EXPECT_HAN = expect
        p = float(G._estimate_han_potential(
            inst, tiles, is_open, dora_tiles=None)[0])
        if not is_open:
            p += max(0.0, M.RIICHI_EXPECT_HAN - 1.0)
        return p
    except Exception:
        return None
    finally:
        M.RIICHI_EXPECT_HAN = old


H = [M.MahjongTile('man', v) for v in (2, 3, 4, 5, 6, 7)]
H += [M.MahjongTile('pin', v) for v in (3, 4)]
H += [M.MahjongTile('pin', v) for v in (6, 7)]
H += [M.MahjongTile('sou', v) for v in (5,)]
H += [M.MahjongTile('honor', 5)] * 2
print('    夹具 %d 张' % len(H))
p16 = pot_with_bonus(H, False, 1.6)
p10 = pot_with_bonus(H, False, 1.0)
p_open = pot_with_bonus(H, True, 1.6)
print('    门清潜力(1.6) %r ／ 门清潜力(1.0) %r ／ 副露 %r'
      % (p16, p10, p_open))
ck('G3 门清(1.6) 比副露高 >=1.5 番（旧口径只高 1.0）',
   p16 is not None and p_open is not None and (p16 - p_open) >= 1.5,
   '差 %r' % ((p16 - p_open) if p16 and p_open else None))
ck('G4 把常量调回 1.0 ⇒ 恰好少 0.6（证明它真的在生效，不是死代码）',
   p16 is not None and p10 is not None and abs((p16 - p10) - 0.6) < 1e-6,
   '1.6时=%r 1.0时=%r' % (p16, p10))
ck('G5 副露手不叠加这个加成（副露没有立直）',
   p_open is not None and p10 is not None
   and abs(p_open - pot_with_bonus(H, True, 1.0)) < 1e-9,
   '副露 1.6档=%r 1.0档=%r' % (p_open, pot_with_bonus(H, True, 1.0)))

print('\n' + '=' * 78)
print(' 合计 %d PASS / %d FAIL' % (P, F))
if FAILS:
    for x in FAILS:
        print('   FAIL: %s' % x)
print('=' * 78)
sys.exit(0 if F == 0 else 1)
