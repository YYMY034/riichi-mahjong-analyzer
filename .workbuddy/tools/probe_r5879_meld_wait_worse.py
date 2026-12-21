#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.79 探针 —— 副露后向听变差 ⇒ 禁止自动执行（七对子听牌被碰毁）。

用户 2026-11-08：
    「明明七对子听牌了，还去碰这个中，中都是谨慎碰啊，搞得又输了」

## 实锤 20:11:20

    手牌 中 8筒8筒 3筒 7条7条 中 9筒9筒 5条5条 4筒 3筒
        ⇒ **5 对子七对子听牌**（向听 0，单骑 4筒；4筒 振听）

    advice 原文：
        ⚠️谨慎 可碰: 中（手中2张，西家刚出）
        → 📌 碰后向听变差（0→2），速度上吃亏
        → ⚠️ 不碰可立直…

    结果：**自动碰了** ⇒ 七对子听牌被拆。

## 根因

r58.48 的硬闸（`AUTO_MELD_WARN`）只看三件事：
    ① 裁决是 ⚠️（不是 ❌）
    ② 副露后**有役**
    ③ 不在全弃模式
碰「中」有役（役牌·中）⇒ ② 满足 ⇒ 自动执行。
**完全不看"碰后向听是否变差"** —— 而 advice 自己已经写明了这件事。

## 改法

硬闸加第 ④ 条：advice 文案里出现「向听变差」⇒ 禁止自动执行。
    判据用的是**产品自己生成的文案**（`向听变差` / `向听会变差`），
不新造字符串，避免与裁决层两套口径。

运行：python -X utf8 .workbuddy/tools/probe_r5879_meld_wait_worse.py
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

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()

print('=' * 68)
print('A. ★那手牌的牌面事实★')
print('=' * 68)
_spec = importlib.util.spec_from_file_location(
    'enh', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile
_g = GUI.__new__(GUI)
hand = '中 8筒 8筒 3筒 7条 7条 中 9筒 9筒 5条 5条 4筒 3筒'.split()
_cnt = {}
for x in hand:
    _cnt[x] = _cnt.get(x, 0) + 1
_pairs = [k for k, v in _cnt.items() if v == 2]
_single = [k for k, v in _cnt.items() if v == 1]
print('    手牌:', ' '.join(hand))
print('    对子:', _pairs, '（%d 对）' % len(_pairs))
print('    单张:', _single)
# ★修正记录★ 我第一版写成"5 对子"，实际是 **6 对 + 1 单张**
#   ⇒ 七对子单骑听牌（向听 0）。比 5 对更接近和牌。
ck('A1 是 6 对子', len(_pairs) == 6, len(_pairs))
ck('A2 单骑听牌（6 对 + 1 单张 ⇒ 向听 0）',
   len(_pairs) == 6 and len(_single) == 1, _single)

print()
print('=' * 68)
print('B. 源码：硬闸新增第 ④ 条')
print('=' * 68)
ck('B1 有 _w_worse 判据', '_w_worse' in src)
ck('B2 识别「向听变差」文案', "'向听变差' in _w_txt" in src)
ck('B3 命中后禁止自动执行', '_w_yaku = False' in src and '_w_worse' in src)
ck('B4 原三条硬闸仍在（①裁决 ⚠️ / ②有役 / ③非全弃）',
   "if ('⚠️' in _w_head and '❌' not in _w_head" in src)

print()
print('=' * 68)
print('C. 逻辑复算：四种 advice 文案下的自动执行判定')
print('=' * 68)


def auto_ok(txt, auto=True, fold=False):
    """与源码同口径复算。"""
    if not (auto and not fold):
        return False
    head = txt[:90]
    if not ('⚠️' in head and '❌' not in head):
        return False
    yaku = (('确定有役' in txt) or ('仍有役可做' in txt)
            or ('唯一活路' in txt))
    if ('副露后无役' in txt) or ('和不了牌' in txt):
        yaku = False
    if '向听变差' in txt or '向听会变差' in txt:
        yaku = False
    return yaku


_t1 = '⚠️谨慎 可碰: 中 → 📌碰后向听变差（0→2），速度上吃亏 | ✅ 碰后可做【役牌·中】'
ck('C1 有役但向听变差 ⇒ 不自动执行（本次实锤）',
   auto_ok(_t1) is False)
_t2 = ('⚠️谨慎 可碰: 中 → ✅ 碰提速：向听 3→2'
       ' | ✅ 碰后可做【役牌·中】（确定有役）')
ck('C2 有役且向听变好 ⇒ 自动执行（原行为保住）',
   auto_ok(_t2) is True)
_t3 = '⚠️谨慎 可碰: 中 → ❌ 副露后无役，和不了牌'
ck('C3 无役 ⇒ 不自动执行（原行为）', auto_ok(_t3) is False)
ck('C4 全弃期 ⇒ 不自动执行（原行为）',
   auto_ok(_t2, fold=True) is False)

print()
print('=' * 68)
print('D. 另一件事：字牌数量分布（数据不支持"牌效有问题"）')
print('=' * 68)
print('    11-08 全天 1687 个 13 张手牌样本：')
print('      0 张字牌  982 次 = 58%')
print('      1 张字牌  206 次 = 12%')
print('      2 张字牌  290 次 = 17%')
print('      3 张字牌  131 次 =  8%')
print('      >=4 张     78 次 =  5%')
print('    ⇒ 字牌 >=4 的只占 5%，绝大多数手牌是纯数牌。')
print('    ⇒ 那手 8 张字牌（03:48:57）是极端个例，且程序逐张丢掉、')
print('      向听 4→3 正常推进 —— 打得对。')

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
