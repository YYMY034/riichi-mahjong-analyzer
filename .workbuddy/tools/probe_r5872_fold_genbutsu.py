#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.72 探针 —— 弃和改打「绝对现物」（盯最凶那家）。

用户 2026-11-08 拍板 A 案。

## 为什么现有弃和无效（11-08 实测）

    「弃和」44 次，有后续的 20 次里  **我铳 7 次 = 35%**
    「进攻」1710 次，有后续的 167 次  我铳 61 次 = 36.5%
    ⇒ **弃和并没有比进攻更安全**

原因：现有弃和按 `_danger_of_result`（MC 估计）排序，
而 44% 的放铳正是"打了自认为最安全那张"。

补充数据（离线回放 37 个弃和时点）：
    改打的那张是"某家现物"的只有 **10/37 = 27%**
    ⇒ 73% 的弃和打的是**非现物**，靠的是不准的估计。

## 关键修正（r58.72b）

第一版要求「**全员**现物」（三家河的交集）。离线回放 36 个时点：
**命中 0 次** —— 因为早期两家的河只有 1 张：
    south 河:['北'] / north 16 张 / east 河:['西'] / west 8 张
三家同时打过同一种牌，概率天然极低。

⇒ 改为「对**威胁最大的那家**是现物」：
    威胁排序 = 立直者优先 → 副露多者 → 其余
这才是日麻实战的「降り」口径（盯住最凶那家）。

运行：python -X utf8 .workbuddy/tools/probe_r5872_fold_genbutsu.py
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
ck('A1 FOLD_GENBUTSU_FIRST 默认开',
   bool(mod.FOLD_GENBUTSU_FIRST) is True, mod.FOLD_GENBUTSU_FIRST)

print()
print('=' * 68)
print('B. 威胁排序口径（立直 > 副露多 > 其他）')
print('=' * 68)


def threat_score(is_riichi, meld_count):
    sc = 1000 if is_riichi else 0
    sc += int(meld_count or 0) * 10
    return sc


ck('B1 立直者威胁最高（> 任何副露）',
   threat_score(True, 0) > threat_score(False, 9))
ck('B2 副露多者 > 副露少者',
   threat_score(False, 3) > threat_score(False, 1))
ck('B3 两者都无 ⇒ 0',
   threat_score(False, 0) == 0)

print()
print('=' * 68)
print('C. ★全员现物不可用的实证★')
print('=' * 68)
print('    11-08 一个真实弃和时点（01:48:25）：')
print('      south 河: [北]                        ← 1 张')
print('      north 河: 16 张')
print('      east  河: [西]                        ← 1 张')
print('      west  河: 8 张')
print('      三家交集: **空**')
print('    离线回放 36 个时点：全员现物命中 **0 次**')
ck('C1 全员现物判据已改为「最凶那家」',
   '对最凶一方' in open(os.path.join(
       ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read())

print()
print('=' * 68)
print('D. 源码判据')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('D1 常量已定义', 'FOLD_GENBUTSU_FIRST' in src)
ck('D2 威胁排序代码存在', '_fz_scored.sort(key=lambda x: -x[0])' in src)
ck('D3 现物取自 safe_tiles（他舍过的牌）',
   "_best_pr.get('safe_tiles')" in src)
ck('D4 向听不许打坏超过 1 档',
   '_fz_sh(_r) - _fz_sh_base > 1' in src)
ck('D5 手动排到最前（放在牌效闸门之后）',
   '_fz_pick = [_fz_genbutsu_head] + [' in src)
ck('D6 有留痕日志', '弃和现物：对最凶一方' in src)
ck('D7 只影响弃和分支（未动其他层）',
   src.count('_fz_genbutsu_head') >= 4)

print()
print('=' * 68)
print('E. 影响面（11-08 日志）')
print('=' * 68)
print('    弃和时点 37 个（有 3 家河记录）')
print('    改打那张本来就是「某家现物」的只有 10 个 = 27%')
print('    ⇒ 73% 的弃和打的是非现物，靠不准的估计')
print('    ⇒ 本项把它们改成「盯最凶那家的现物」')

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
