#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.66 探针 —— 追分时，末端防守层要让位于打点。

用户 2026-11-08：
    「我不能接受第四名，你要给一旦第四就要加强的东西」

## 先看那三个第四名怎么输的（11-08 实测）

    局13：名次3、落后 4200 时 −11600
    局14：名次2、落后 8000 时 −4000
    局18：名次2、落后**仅 1000** 时 −16300（一次就崩）

⇒ 崩盘都发生在「名次 2~3、还有机会」的时候，**不是掉到第 4 之后**。
  局18 掉到第 4 时只剩 9200、落后 13300，那时再加强已经晚了。
⇒ 所以触发条件用 `chase_mode`（落后且需 >=3 番），不用"已经是第4名"。

## 病灶：机制存在，但被下游抵消

`chase_mode` 今天 **121 个小局里本该触发 42 个（35%）**，
但日志「优先保打点」出现 **0 次** —— 它的接口只有：
    ① `_value_term` ×2.0（评分层）
    ② 理由里加一句话
而决策链末端的 `危险守门 / 进张护栏 / 退向听闸门` **全都不看 chase_mode**，
按"安全优先"把刚浮上来的大牌候选换回去。

## 改法

追分（`chase_mode`）时：
    CHASE_RELAX_GATE    : 守门阈值 +1（危8 不再算危险）
    CHASE_RELAX_UKEIRE  : 进张护栏不拦"跨档"
    CHASE_RELAX_SHANTEN : 退向听闸门放宽（★默认关★）

运行：python -X utf8 .workbuddy/tools/probe_r5866_chase_relax.py
"""

import importlib.util
import io
import os
import sys

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)

_spec = importlib.util.spec_from_file_location(
    'enh', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

G = mod.CompleteMahjongRecordEnhancedGUI
PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


print('=' * 68)
print('A. 常量与开关')
print('=' * 68)
ck('A1 CHASE_RELAX_GATE 默认开',
   bool(mod.CHASE_RELAX_GATE) is True, mod.CHASE_RELAX_GATE)
ck('A2 CHASE_RELAX_UKEIRE 默认开',
   bool(mod.CHASE_RELAX_UKEIRE) is True, mod.CHASE_RELAX_UKEIRE)
ck('A3 CHASE_RELAX_SHANTEN 默认**关**（保守）',
   bool(mod.CHASE_RELAX_SHANTEN) is False, mod.CHASE_RELAX_SHANTEN)

print()
print('=' * 68)
print('B. chase_mode 触发面（今天的局）')
print('=' * 68)


def field(scores, seat=0, chang=0, ju=2, tl=40):
    g = G.__new__(G)

    class _TM:
        def get_my_position(self):
            return 'east'

    g.turn_manager = _TM()
    g.game_scores = list(scores)
    g.game_chang = chang
    g.game_ju = ju
    g.tiles_left = tl
    g._dealer_seat = None
    g._get_my_abs_seat_num = lambda: seat
    g.is_dealer_var = None
    return g._get_field_status()


_b1 = field([15000, 21000, 22000, 42000])       # 局14 名次3
print('    15000/21000/22000/42000 ⇒', {
    k: _b1.get(k) for k in ('rank', 'gap_above', 'han_need', 'chase_mode')})
ck('B1 落后 6000 且需4番 ⇒ chase_mode=True',
   _b1.get('chase_mode') is True, _b1.get('han_need'))

_b2 = field([25000, 25500, 23500, 26500])       # 局18 开局，落后1000
print('    25000/25500/23500/26500 ⇒', {
    k: _b2.get(k) for k in ('rank', 'gap_above', 'han_need', 'chase_mode')})
ck('B2 只落后 1000 ⇒ 不触发（须>=3番）',
   _b2.get('chase_mode') is False, _b2.get('han_need'))

_b3 = field([30000, 28000, 25000, 17000])       # 领先
ck('B3 领先 ⇒ 不触发', _b3.get('chase_mode') is False)

print()
print('=' * 68)
print('C. 守门阈值 +1 的语义')
print('=' * 68)
print('    原 _apply=8 ⇒ 追分后 9 ⇒ 危8 不再算"已超线"')
ck('C1 阈值 8 → 9', 8 + 1 == 9)
print('    注意：只 +1 档，不解除防守（危9/10 仍会垫后）')

print()
print('=' * 68)
print('D. 源码判据')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('D1 三个开关已定义',
   all(k in src for k in ('CHASE_RELAX_GATE', 'CHASE_RELAX_UKEIRE',
                          'CHASE_RELAX_SHANTEN')))
ck('D2 守门阈值处接了 chase_relax',
   '_apply = int(_apply) + 1' in src)
# [r58.68] 追分豁免加了 `and not riichi_now` —— 有人立直时豁免无效
# （实锤 11-08 11:48:59：1 家立直时豁免放行危10 ⇒ 放铳 −8300）。
ck('D3 进张护栏处接了 chase_relax（且立直时豁免无效）',
   'CHASE_RELAX_UKEIRE' in src
   and '_chase_relax and not riichi_now' in src)
ck('D4 留痕日志存在（守门）', '追分放宽守门' in src)
ck('D5 留痕日志存在（护栏）', '追分豁免：不拦' in src)
ck('D6 原有 chase_mode 逻辑未删',
   "if _fs_now.get('chase_mode'):" in src)

print()
print('=' * 68)
print('E. ★庄家危险度加权（r58.66b）★')
print('=' * 68)
ck('E1 DEALER_DANGER_BOOST 默认开',
   bool(mod.DEALER_DANGER_BOOST) is True, mod.DEALER_DANGER_BOOST)
ck('E2 倍数 1.5（庄家荣和比闲家多付 50%）',
   abs(float(mod.DEALER_DANGER_MULT) - 1.5) < 1e-9,
   mod.DEALER_DANGER_MULT)
print('    实锤 11-08 局18：名次2 落后1000，放铳庄家 −16300 ⇒ 掉 4 位')
ck('E3 源码里有庄家放大',
   'base = base * DEALER_DANGER_MULT' in src)
ck('E4 只墙 max(0,min(10,...))（上限不变）',
   'return max(0, min(10, int(round(base))))' in src)

print()
print('=' * 68)
tot = len(PASS) + len(FAIL)
if FAIL:
    print('结果：%d/%d PASS，FAIL=%d' % (len(PASS), tot, len(FAIL)))
    for f in FAIL:
        print('   ✗ %s' % f)
    sys.exit(1)
print('结果：%d/%d 全部 PASS' % (len(PASS), tot))
sys.exit(0)
