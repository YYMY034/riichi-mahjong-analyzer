# -*- coding: utf-8 -*-
"""r57.58 探针：`_riichi_craft_window` 的 `big` 出路默认关闭。

背景（用户 2026-10-29："那不就是我们做牌太慢吗，别家都一下做起来了"）：
  当日 27 次立直判断里 8 次被判「⚠️先做一手」，逐条归类 = big 8 / ty 0 / yk 0。
  这 8 次全部是 `_riichi_craft_window` 的 big 分支开的窗，而 big 分支：
    · 与 ⑩ 自述口径「听牌后本来就不该退向听追大番」直接对撞；
    · 门槛 4.0 比 ⑩ 的 `RIICHI_BIG_HAND_POT = 6.5` 还低；
    · 出牌链里 `craft_promote` / `craft_term` 只认 ty/yk ⇒ big 开窗后
      **一个动作都没有**，纯「不立直」空转。
  修法：big 默认关（`ZSMJ_RIICHI_CRAFT_BIG=1` 可恢复）。

本探针不碰真牌理，只把两个外部依赖（`_estimate_han_potential` /
`_evaluate_big_yaku_strength`）打桩，验证**开窗决策**本身。
"""
import importlib
import os
import sys

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

MOD = '日麻记牌器增强版'
M = importlib.import_module(MOD)
GUI = M.CompleteMahjongRecordEnhancedGUI

PASS = []
FAIL = []


def ck(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  PASS  ' if cond else '  FAIL  ') + name + (('  ' + extra) if extra else ''))


class Tile:
    """最小牌桩：只要 is_yaochu()。"""
    def __init__(self, suit, value):
        self.suit = suit
        self.value = value

    def is_yaochu(self):
        return self.suit == 'honor' or self.value in (1, 9)

    def __repr__(self):
        return f'{self.suit}{self.value}'


class Stub:
    """只带被测函数所需的最小环境。"""
    _riichi_craft_window = GUI._riichi_craft_window
    RIICHI_CRAFT_TY = GUI.RIICHI_CRAFT_TY
    RIICHI_CRAFT_BIG = GUI.RIICHI_CRAFT_BIG

    def __init__(self, parts, pot, routes):
        self._parts = list(parts)
        self._pot = float(pot)
        self._routes = list(routes)
        self.calls_big = 0

    def _estimate_han_potential(self, h13, is_open_hand, dora_tiles=None,
                                known_used=None):
        return (0.0, list(self._parts))

    def _evaluate_big_yaku_strength(self, hand, is_open_hand, known_used=None):
        self.calls_big += 1
        return (self._pot, list(self._routes))


def h13_mixed():
    """13 张听牌形（内容不参与 big 判定，只给 is_yaochu 用）。"""
    return [Tile('man', 1), Tile('man', 2), Tile('man', 3),
            Tile('pin', 4), Tile('pin', 5), Tile('pin', 6),
            Tile('sou', 2), Tile('sou', 3), Tile('sou', 4),
            Tile('honor', 1), Tile('honor', 1),
            Tile('pin', 9), Tile('pin', 9)]


print('=' * 72)
print('T1 常量默认值（关）')
print('=' * 72)
ck('T1.1 RIICHI_CRAFT_BIG 默认 False', GUI.RIICHI_CRAFT_BIG is False,
   f'实际={GUI.RIICHI_CRAFT_BIG}')
ck('T1.2 RIICHI_CRAFT_TY 默认 False（r57.57 已关）',
   GUI.RIICHI_CRAFT_TY is False, f'实际={GUI.RIICHI_CRAFT_TY}')

print()
print('=' * 72)
print('T2 big 默认不开窗（当日 8 次的复现条件）')
print('=' * 72)
# 当日触发条件：无役听牌 + 大番路线潜力够 + 牌山够（>=34）
s = Stub(parts=[], pot=11.8, routes=['三色同顺', '混全带幺九'])
r = s._riichi_craft_window(h13_mixed(), [], False, 60, None)
ck('T2.1 pot=11.8 routes 齐全 ⇒ 返回 None（不开窗）', r is None, f'实际={r}')
ck('T2.2 关掉 big 后仍会去算一次 big（口径未被跳过）', s.calls_big == 1,
   f'calls={s.calls_big}')

s2 = Stub(parts=[], pot=4.0, routes=['三色同顺'])
ck('T2.3 pot=4.0 边界 ⇒ 仍 None', s2._riichi_craft_window(
    h13_mixed(), [], False, 60, None) is None)

s3 = Stub(parts=[], pot=99.0, routes=['清一色'])
ck('T2.4 pot=99 极端 ⇒ 仍 None', s3._riichi_craft_window(
    h13_mixed(), [], False, 60, None) is None)

print()
print('=' * 72)
print('T3 yk 仍开窗（唯一保留的出路，防回归）')
print('=' * 72)
s4 = Stub(parts=['白对(自风)'], pot=0.0, routes=[])
r4 = s4._riichi_craft_window(h13_mixed(), [], False, 60, None)
ck('T3.1 白对 ⇒ 开窗且 kinds=[yk]',
   bool(r4) and r4.get('kinds') == ['yk'], f'实际={r4}')
ck('T3.2 yk 带出役牌牌种 honor/5（白）',
   bool(r4) and r4.get('ykuhai') == [('honor', 5)],
   f"实际={r4.get('ykuhai') if r4 else None}")
ck('T3.3 yk 的牌山门槛 = 26', bool(r4) and r4.get('min_tiles') == 26,
   f"实际={r4.get('min_tiles') if r4 else None}")

s5 = Stub(parts=['中对(仅剩1)'], pot=0.0, routes=[])
r5 = s5._riichi_craft_window(h13_mixed(), [], False, 60, None)
ck('T3.4 「仅剩1」也算开窗（口径未变）', bool(r5) and r5.get('kinds') == ['yk'])

s6 = Stub(parts=['东对(已绝,不计)'], pot=0.0, routes=[])
ck('T3.5 「已绝」不开窗（口径未变）',
   s6._riichi_craft_window(h13_mixed(), [], False, 60, None) is None)

print()
print('=' * 72)
print('T4 牌山 guard 仍生效')
print('=' * 72)
s7 = Stub(parts=['白对(自风)'], pot=0.0, routes=[])
ck('T4.1 tiles_left=25 < 26 ⇒ None',
   s7._riichi_craft_window(h13_mixed(), [], False, 25, None) is None)
ck('T4.2 tiles_left=26 ⇒ 开窗',
   bool(s7._riichi_craft_window(h13_mixed(), [], False, 26, None)))
ck('T4.3 tiles_left=0（未知）⇒ 放行',
   bool(s7._riichi_craft_window(h13_mixed(), [], False, 0, None)))

print()
print('=' * 72)
print('T5 副露手一律不开窗（口径未变）')
print('=' * 72)
s8 = Stub(parts=['白对(自风)'], pot=11.8, routes=['三色同顺'])
ck('T5.1 is_open_hand=True ⇒ None',
   s8._riichi_craft_window(h13_mixed(), [], True, 60, None) is None)

print()
print('=' * 72)
print('T6 A/B 开关：ZSMJ_RIICHI_CRAFT_BIG=1 恢复旧行为')
print('=' * 72)
_src = open(os.path.join(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))),
    MOD + '.py'), encoding='utf-8').read()
ck('T6.1 源码读环境变量 ZSMJ_RIICHI_CRAFT_BIG',
   "ZSMJ_RIICHI_CRAFT_BIG" in _src)
ck('T6.2 默认值字符串为 0',
   "os.environ.get('ZSMJ_RIICHI_CRAFT_BIG', '0')" in _src)
ck('T6.3 big 分支已被开关 gate',
   "if self.RIICHI_CRAFT_BIG and (_bp >= 4.0 and _broutes):" in _src)
ck('T6.4 旧的裸条件已不存在',
   "            if (_bp >= 4.0 and _broutes):\n                _kinds.append('big')"
   not in _src)

# 模拟开关打开：直接改类属性再跑一次
_old = Stub.RIICHI_CRAFT_BIG
Stub.RIICHI_CRAFT_BIG = True
s9 = Stub(parts=[], pot=11.8, routes=['三色同顺'])
r9 = s9._riichi_craft_window(h13_mixed(), [], False, 60, None)
ck('T6.5 开关打开后 big 恢复开窗',
   bool(r9) and 'big' in (r9.get('kinds') or []), f'实际={r9}')
ck('T6.6 开关打开后 big 牌山门槛 = 34',
   bool(r9) and r9.get('min_tiles') == 34)
Stub.RIICHI_CRAFT_BIG = _old

print()
print('=' * 72)
print('T7 与 ⑩ 门槛口径的一致性')
print('=' * 72)
ck('T7.1 ⑩ 用的 RIICHI_BIG_HAND_POT = 6.5',
   abs(GUI.RIICHI_BIG_HAND_POT - 6.5) < 1e-9,
   f'实际={GUI.RIICHI_BIG_HAND_POT}')
ck('T7.2 craft 的 big 门槛仍是 4.0（只做 gate，不改数字 ⇒ 可 A/B）',
   '(_bp >= 4.0 and _broutes)' in _src)

print()
print('=' * 72)
print(f'结果：{len(PASS)} PASS / {len(FAIL)} FAIL')
if FAIL:
    for f in FAIL:
        print('  FAILED:', f)
    sys.exit(1)
print('全部通过')
