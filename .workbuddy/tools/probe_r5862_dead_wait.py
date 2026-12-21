#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.62 探针 —— 「死听」不值得为它冒危9。

用户 2026-11-07「为什么又是这么多第四名啊」

## 逐次归因（4 个独立半庄，和牌 9 / 放铳 23）

22:09 那局 14 次放铳，逐条对齐决策日志后：

    有安全牌却打危险牌（危险 >= 6 且本巡最低 <= 2）：  6 次
    打了低危牌仍被荣和（MC 漏判）：                    6 次
    全候选都危险 / 立直摸切（无解）：                  2 次

## 最深的一次：00:06:28

    [危险守门] 4条(危9) → 5万(危5)
    [DEFENSE]  保向听组全是危险牌(4条)但牌山还剩 42 张
               ⇒ 维持向听优先(1→2 向听等于本局判死刑)
               保向听危险度 9 / 退向听最安全 5 / 否决门槛 9
    [守门重分区] 5万(危5) → 4条(危9)
    [UKEIRE]   拦下跨档候选 5万（进张 37 > 4，但向听会从 0 退到 1）
    [FINAL] 最终出牌 4条｜危险 9（本巡最低 5）｜向听0｜进张4.0
    [GUARD]   ★被下游层抬回★ … 放铳

    d_keep=9 d_drop=5 thr=8 ⇒ 差 4 档
    `_LIFT_VETO_GAP=6` 不成立 ⇒ 不否决

## 为什么「死听」要单独算

r57.50 那段算账的前提是「保听牌 ⇒ 20% 和牌率」，据此推出
「放铳率 < 16.7% 才该拆听牌」。**进张只有 4 张时这个前提不成立** ——
和牌率远低于 20%，保它的期望接近 0，而危9 的点炮风险是真实的。

全天计量（11-01~11-07，可解析 80 次「维持向听优先」）：
    向听0 且 进张<=5 ：27 次（其中差 4~5 有 3 次被旧门槛放过）
    向听0 且 进张>5  ： 4 次
⇒ 死听是少数，加判据影响面窄。

## 改法

`_danger_lift_veto` 增加两个可选参数（默认 None ⇒ 逐字走原逻辑）：
    base_shanten      == 0  且
    dead_wait_ukeire  <= 5  且
    差 >= DEAD_WAIT_GAP(3)
⇒ 否决「维持向听优先」。

运行：python -X utf8 .workbuddy/tools/probe_r5862_dead_wait.py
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
print('A. 常量')
print('=' * 68)
ck('A1 DEAD_WAIT_VETO 默认开', bool(G.DEAD_WAIT_VETO) is True,
   G.DEAD_WAIT_VETO)
ck('A2 DEAD_WAIT_UKEIRE = 5', int(G.DEAD_WAIT_UKEIRE) == 5,
   G.DEAD_WAIT_UKEIRE)
ck('A3 DEAD_WAIT_GAP = 3', int(G.DEAD_WAIT_GAP) == 3, G.DEAD_WAIT_GAP)
ck('A4 原 _LIFT_VETO_GAP 仍是 6（未被改动）',
   int(G._LIFT_VETO_GAP) == 6, G._LIFT_VETO_GAP)

print()
print('=' * 68)
print('B. ★00:06:28 实盘：死听改判否决★')
print('=' * 68)
print('  d_keep=9  d_drop=5  thr=8  向听0  进张4.0')
_b_old = G._danger_lift_veto(9, 5, 8)
_b_new = G._danger_lift_veto(9, 5, 8, base_shanten=0,
                             dead_wait_ukeire=4.0)
print('    旧口径 = %s   新口径 = %s' % (_b_old, _b_new))
ck('B1 旧口径不否决（复现 bug）', _b_old is False)
ck('B2 ★新口径否决（不再为死听冒危9）★', _b_new is True)

print()
print('=' * 68)
print('C. 零变化保护：三类必须逐字不变')
print('=' * 68)
ck('C1 进张 30（非死听）⇒ 不变',
   G._danger_lift_veto(9, 5, 8, base_shanten=0,
                       dead_wait_ukeire=30) is False)
ck('C2 进张 6（刚过线）⇒ 不变',
   G._danger_lift_veto(9, 5, 8, base_shanten=0,
                       dead_wait_ukeire=6) is False)
ck('C3 向听 1（未听牌）⇒ 不变',
   G._danger_lift_veto(9, 5, 8, base_shanten=1,
                       dead_wait_ukeire=4) is False)
ck('C4 向听 2 ⇒ 不变',
   G._danger_lift_veto(9, 5, 8, base_shanten=2,
                       dead_wait_ukeire=4) is False)
ck('C5 不传任何新参数 ⇒ 与旧口径一致',
   G._danger_lift_veto(9, 5, 8) is False)
ck('C6 只传向听不传进张 ⇒ 旧的 False',
   G._danger_lift_veto(9, 5, 8, base_shanten=0) is False)
ck('C7 只传进张不传向听 ⇒ 旧的 False',
   G._danger_lift_veto(9, 5, 8, dead_wait_ukeire=4) is False)

print()
print('  -- 死听分支仍要满足 ①②（不能绕过超线/安全牌判据）--')
ck('C8 死听但保向听未超线（8 vs thr8）⇒ 不否决',
   G._danger_lift_veto(8, 5, 8, base_shanten=0,
                       dead_wait_ukeire=4) is False)
ck('C9 死听但退向听没安全牌（7 vs thr8）⇒ 不否决',
   G._danger_lift_veto(9, 7, 8, base_shanten=0,
                       dead_wait_ukeire=4) is False)
ck('C10 死听但差距不足（差2）⇒ 不否决',
   G._danger_lift_veto(9, 7, 8, base_shanten=0,
                       dead_wait_ukeire=4) is False)
ck('C11 死听且差3 ⇒ 否决（新门槛边界）',
   G._danger_lift_veto(9, 6, 8, base_shanten=0,
                       dead_wait_ukeire=5) is True)

print()
print('=' * 68)
print('D. 阈值边界')
print('=' * 68)
ck('D1 进张 5（恰在门槛）⇒ 走死听', 
   G._danger_lift_veto(9, 6, 8, base_shanten=0,
                       dead_wait_ukeire=5) is True)
ck('D2 进张 5.5 ⇒ 不属死听（走旧门槛 6，差4不否决）',
   G._danger_lift_veto(9, 5, 8, base_shanten=0,
                       dead_wait_ukeire=5.5) is False)
ck('D3 thr=0（守门没启用）⇒ 恒 False',
   G._danger_lift_veto(9, 5, 0, base_shanten=0,
                       dead_wait_ukeire=4) is False)

print()
print('=' * 68)
print('E. 源码判据')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('E1 签名接受 base_shanten', 'base_shanten=None, dead_wait_ukeire=None'
   in src)
ck('E2 调用处传了 base_shanten',
   'base_shanten=base_shanten,' in src)
ck('E3 调用处传了 dead_wait_ukeire',
   'dead_wait_ukeire=_dw_uk)' in src)
ck('E4 死听分支存在', 'DEAD_WAIT_VETO' in src)
ck('E5 旧门槛 6 仍在（删了就是改过头）',
   'and (_k - _d) >= cls._LIFT_VETO_GAP)' in src)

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
