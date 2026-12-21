#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.61 探针 —— 终盘取消「进张翻倍」豁免。

用户 2026-11-07：「为什么又是这么多第四名啊」

## 先看结果（4 个独立半庄，去重后）

    名次    和牌   放铳
     4       5     14
     3       1      2
     3       1      3
     4       2      4
    ─────────────────
    合计     9     23      每和 1 次牌放 2.6 次铳

正常雀魂战绩约 1:0.6。这里是 2.6，高 4 倍多。

## 逐次归因（11:32 那局，4 次放铳）

    11:36:54  6筒 危7  本巡最低7  → 全候选都危险，无解
    11:40:38  5万 摸切           → 立直后规则限制，无解
    11:46:49  1万 危7  本巡最低0  → ★有安全牌却打危险牌★
    11:52:52  2条                → 回放截断

## 11:46:49 的完整链条（唯一可修的一次）

    牌山只剩 5 张
      [进张护栏] 9条(危0,进11) → 3筒(危6,进23)   「进张翻倍」豁免
                   23 >= 2×11=22 ⇒ 翻倍成立 ⇒ 不拦
      [退向听闸门] 3筒(危6) → 1万(危7)            只差1档 ⇒ r58.4 放行
      [FINAL] 打 1万 ⇒ 3 秒后放铳

    同一巡 DEFENSE 已经算过：
      「保向听组全是危险牌(1万/8筒,危险7)但牌山仅剩 5 张（终盘）：
        听牌已来不及兑现，退向听换安全牌(危险0，差 7 档 >= 5)」
    ⇒ 防守判断是对的，被进张护栏覆盖。

## 改法

牌山 <= `UKEIRE_ENDGAME_WALL`(10) 时，取消「进张翻倍」豁免：
    「进张 23 张」在牌山剩 5 张时是纸面数字（摸不到）
    「危险 0→6」是能立即兑现的点炮风险
只关豁免，不改 `SAFE_REL_GAP` 落差判据 ⇒ 非终盘逐位不变。

运行：python -X utf8 .workbuddy/tools/probe_r5861_ukeire_endgame.py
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


GAP = int(mod.SAFE_REL_GAP)
WALL = int(mod.UKEIRE_ENDGAME_WALL)


def crossed(d_old, d_new, uk_old, uk_new, tiles_left, riichi=False):
    """与源码同口径复算 `_g_crossed`（终盘取消翻倍豁免）。"""
    if riichi:
        return True
    eg = (0 < tiles_left <= WALL
          and bool(mod.UKEIRE_ENDGAME_NO_DOUBLE))
    dbl = (uk_old >= 4 and uk_new >= 2 * uk_old)
    if (d_new - d_old) < GAP:
        return False
    if dbl and not eg:
        return False
    return True


print('=' * 68)
print('A. 常量')
print('=' * 68)
ck('A1 SAFE_REL_GAP = 3', GAP == 3, GAP)
ck('A2 UKEIRE_ENDGAME_WALL = 10', WALL == 10, WALL)
ck('A3 开关默认开', bool(mod.UKEIRE_ENDGAME_NO_DOUBLE) is True,
   mod.UKEIRE_ENDGAME_NO_DOUBLE)

print()
print('=' * 68)
print('B. ★11:46:49 实盘：终盘不再放行★')
print('=' * 68)
print('  9条(危0,进11) → 3筒(危6,进23)，牌山 5 张')
_b_old = crossed(0, 6, 11, 23, 60)
_b_new = crossed(0, 6, 11, 23, 5)
print('    非终盘(牌山60): crossed=%s  （应 False＝走豁免，与旧行为一致）'
      % _b_old)
print('    终盘  (牌山 5): crossed=%s  （应 True ＝拦住）' % _b_new)
ck('B1 非终盘仍走豁免（零变化）', _b_old is False)
ck('B2 ★终盘改为拦住★', _b_new is True)

print()
print('=' * 68)
print('C. 非终盘逐位不变（回归保护）')
print('=' * 68)
for tl in (60, 40, 30, 20, 15, 11):
    _c = crossed(0, 6, 11, 23, tl)
    ck('C 牌山%-3d 张 ⇒ 仍走豁免' % tl, _c is False, _c)

print()
print('=' * 68)
print('D. 终盘边界')
print('=' * 68)
ck('D1 牌山 10（恰在墙内）⇒ 拦', crossed(0, 6, 11, 23, 10) is True)
ck('D2 牌山 11（刚出墙）⇒ 走豁免', crossed(0, 6, 11, 23, 11) is False)
ck('D3 牌山 0（未知）⇒ 走豁免（不启用）',
   crossed(0, 6, 11, 23, 0) is False)
ck('D4 终盘但进张未翻倍 ⇒ 仍拦（原本就拦）',
   crossed(0, 6, 11, 15, 5) is True)
ck('D5 终盘但危险落差不足 ⇒ 不拦',
   crossed(0, 2, 11, 40, 5) is False)
ck('D6 有人立直 ⇒ 一律拦（不受终盘影响）',
   crossed(0, 1, 11, 40, 60, riichi=True) is True)

print()
print('=' * 68)
print('E. 源码判据')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('E1 常量已定义', 'UKEIRE_ENDGAME_NO_DOUBLE' in src)
ck('E2 终盘判定分支存在',
   '_uk_endgame = bool(' in src)
ck('E3 豁免与终盘联动',
   'and not (_uk_double' in src and 'and not _uk_endgame' in src)
ck('E4 留痕日志存在', '终盘(牌山剩%d张)不适用' in src)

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
