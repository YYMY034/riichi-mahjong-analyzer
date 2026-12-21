#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.67 探针 —— 死听且待牌全是中张 ⇒ 罚分，不如再摸一两巡做好形。

用户 2026-11-08：
    「根本不止3次第四名吧，我觉得这还是得其他做好牌」
    「继续b，但是听的牌也得是幺九牌或者字牌意义才大」

## 实锤（11-08 全天 21 局 / 94 个小局）

    听牌快照 540 次，**59% 是进张 <=4 的死听**，好形(>=8)只占 6%
    ⇒ 全天只和 16 次（场均 0.76），**0 和牌的局占 43%（9/21）**
    ⇒ 而那 9 个 0 和牌局，**全部**是被放铳打崩的（4 次放铳 −22500 那种）

    待牌构成 vs 兑现率（30 秒内和牌）：
        全是中张    n=196  27.6%   ← 最差
        混合        n=56   55.4%
        全是幺九字  n=8    37.5%   ← 样本少，但比中张好
    ⇒ 中张待牌对手容易"留着用"（搭子/雀头），边张幺九字反而好出。

## 判据（三条同时成立才罚）

    ① 打完仍听牌（向听 0）
    ② 待牌活张 <= 3
    ③ 待牌**全是中张**（2~8 数牌）—— 有一张幺九/字牌就放过

罚分而非删除：全班都死听时仍选相对最好的。

## 关键：避开 r56.66 已接管的区间

`base_shanten==0 且 base_ukeire<=1`（纯死待）由 r56.66 的
「换听候选整体优先」处理（用户 2026-10-21：「为什么不把一万打了去听其他的」）。
本判据只在 `base_ukeire >= 2` 时生效，**与它分工不重叠**。
（不避开会实测打挂 probe_r5666 C3。）

运行：python -X utf8 .workbuddy/tools/probe_r5867_dead_wait_look.py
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
ck('A1 DEAD_WAIT_LOOK_AVOID 默认开',
   bool(mod.DEAD_WAIT_LOOK_AVOID) is True, mod.DEAD_WAIT_LOOK_AVOID)
ck('A2 活张门槛 = 3', int(mod.DEAD_WAIT_LOOK_MAX) == 3,
   mod.DEAD_WAIT_LOOK_MAX)
ck('A3 罚分 = 45（实测 18~35 不足以翻盘）',
   abs(float(mod.DEAD_WAIT_LOOK_PENALTY) - 45.0) < 1e-9,
   mod.DEAD_WAIT_LOOK_PENALTY)

print()
print('=' * 68)
print('B. 判据语义（纯逻辑复算）')
print('=' * 68)


def should_pen(sh_after, wc, waits):
    """与源码同口径：听牌 + 活张<=3 + 全中张。"""
    if sh_after != 0:
        return False
    if wc > int(mod.DEAD_WAIT_LOOK_MAX):
        return False
    for w in waits:
        if w in ('东', '南', '西', '北', '白', '发', '中'):
            return False
        if w[0] in ('1', '9'):
            return False
    return True


ck('B1 听牌 + 活2 + 全中张(3万5万) ⇒ 罚',
   should_pen(0, 2, ['3万', '5万']) is True)
ck('B2 听牌 + 活2 + 含幺九(1万) ⇒ 不罚（用户口径）',
   should_pen(0, 2, ['1万', '5万']) is False)
ck('B3 听牌 + 活2 + 含字牌(南) ⇒ 不罚',
   should_pen(0, 2, ['南', '5万']) is False)
ck('B4 听牌 + 活5（非死听）⇒ 不罚',
   should_pen(0, 5, ['3万', '6万']) is False)
ck('B5 未听牌（向听1）⇒ 不罚', should_pen(1, 2, ['3万']) is False)

print()
print('=' * 68)
print('C. ★与 r56.66 分工不重叠（关键）')
print('=' * 68)
print('    r56.66 契约：base_shanten==0 且 base_ukeire<=1 ⇒ 换听优先')
print('    本判据    ：只在 base_ukeire>=2 才生效')


def gate(base_sh, base_uk):
    return int(base_sh) == 0 and int(base_uk) >= 2


ck('C1 base_ukeire=1（r56.66 区间）⇒ 本判据不介入',
   gate(0, 1) is False)
ck('C2 base_ukeire=0 ⇒ 不介入', gate(0, 0) is False)
ck('C3 base_ukeire=2 ⇒ 本判据生效', gate(0, 2) is True)
ck('C4 向听1 ⇒ 不介入', gate(1, 5) is False)

print()
print('=' * 68)
print('D. 源码判据')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('D1 罚分逻辑存在', '_r[\'dead_wait_look_pen\'] = _dw_pen' in src)
ck('D2 避开 base_ukeire<=1 的闸门存在',
   '_dw_on = (int(base_shanten) == 0 and _base_uk >= 2)' in src)
ck('D3 全中张判据存在', "_all_mid = False" in src)
ck('D4 留痕日志存在', '死听且待牌全是中张' in src)
ck('D5 罚分而非删除（未 remove 候选）',
   'dead_wait_look_pen' in src and 'results.remove' not in
   src[src.find('死听且待牌全是中张') - 4000:
       src.find('死听且待牌全是中张')].split('_dw_hit')[-1][:2000])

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
