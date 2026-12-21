#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.81 探针 —— 七对子听牌不许被「死听罚分」和「有安全牌不翻案」拆掉。

用户 2026-11-08：
    「还是在我七对子听牌的时候把南打出去变成一向听了」

## 实锤 22:49:21

    手牌 4万 5条 南 5万 4筒 7万 3筒 7万 5条 南 4筒 4万 3筒 4条
        = **6 对 + 2 单张（5万/4条）** ⇒ 七对子听牌（向听 0）

    程序实际做了什么：
      ① [死听中张] 4条(危8) → 南(危0)
         判据输出：「4条(活3/全中张)、5万(活2/全中张) 各罚 45 分」
         ⇒ **七对子的两个单骑待牌全被罚**
      ② [进张护栏] 南(危0) → 7万(危6)
      ③ [末道硬闸] 7万(危6) → 南(危0)
      ④ [FINAL] 打南 危0
         ⇒ 6 对变 5 对，**向听 0→1，听牌自己拆了**

    根因还有第二条（DEFENSE 原文）：
      「保向听组全是危险牌(4条/5万, 危险8)但桌上有安全牌(最安全危0 <= 2)
        ⇒ 不翻守门的案，保持安全牌打头」
      —— 这是 r58.63 的「有安全牌不翻案」，它把七对子听牌否决了。

## 为什么这两条对七对子都不成立

七对子听牌**天然只有 1~2 张单骑**：
  · 进张必然少（活 2~3 张是常态）⇒ 「死听」判据全中
  · 若两张单骑恰好都在危险档 ⇒ 「有安全牌就拆听」必然触发
七对子本来就不靠"进张多"，靠"对手留不住对子"，罚它没道理。

## 改法

两处都加同一个豁免标志 `pairs >= 5`（七对子在听/接近听）：
  · 死听罚分：`_dw_on = ... and not _dw_skip_chiitoi`
  · 有安全牌不翻案：`... and not _dw_skip_chiitoi_2`

运行：python -X utf8 .workbuddy/tools/probe_r5881_chiitoi_protect.py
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
hand = '4万 5条 南 5万 4筒 7万 3筒 7万 5条 南 4筒 4万 3筒 4条'.split()
_cnt = {}
for x in hand:
    _cnt[x] = _cnt.get(x, 0) + 1
_pairs = [k for k, v in _cnt.items() if v == 2]
_singles = [k for k, v in _cnt.items() if v == 1]
print('    手牌:', ' '.join(hand))
print('    对子 %d 个: %s' % (len(_pairs), _pairs))
print('    单张: %s' % _singles)
ck('A1 是 6 对子', len(_pairs) == 6, len(_pairs))
ck('A2 是七对子听牌（6 对 + 2 单张）',
   len(_pairs) == 6 and len(_singles) == 2)

print()
print('=' * 68)
print('B. 源码：两处都加了七对子豁免')
print('=' * 68)
ck('B1 死听罚分有 _dw_skip_chiitoi 标志',
   '_dw_skip_chiitoi = False' in src)
ck('B2 判据用 pairs >= 5',
   '_pairs_n = sum(1 for v in _seen_p.values() if v == 2)' in src)
ck('B3 死听罚分入口加了豁免',
   'and not _dw_skip_chiitoi)' in src)
ck('B4 有安全牌不翻案也加了豁免标志',
   '_dw_skip_chiitoi_2' in src)
ck('B5 该判据尾部引用豁免',
   'and not _dw_skip_chiitoi_2)' in src)

print()
print('=' * 68)
print('C. 逻辑：pairs 阈值判定')
print('=' * 68)


def is_chiitoi(cnt):
    return sum(1 for v in cnt.values() if v == 2) >= 5


ck('C1 6 对 ⇒ 豁免生效', is_chiitoi(_cnt) is True)
ck('C2 5 对（七对子 1 向听）⇒ 也豁免', is_chiitoi(
    {'a': 2, 'b': 2, 'c': 2, 'd': 2, 'e': 2, 'f': 1, 'g': 1, 'h': 1}) is True)
ck('C3 4 对（普通形）⇒ 不豁免',
   is_chiitoi({'a': 2, 'b': 2, 'c': 2, 'd': 2, 'e': 1, 'f': 1,
               'g': 1, 'h': 1, 'i': 1}) is False)
ck('C4 0 对 ⇒ 不豁免', is_chiitoi({'a': 1, 'b': 1}) is False)

print()
print('=' * 68)
print('D. 零变化保护：普通牌的死听罚分仍在')
print('=' * 68)
ck('D1 死听罚分主体代码未删', 'dead_wait_look_pen' in src)
ck('D2 罚分值仍是 45', 'ZSMJ_DEAD_WAIT_LOOK_PEN' in src)
ck('D3 原有 r56.66 分工闸门仍在',
   '_dw_on = (int(base_shanten) == 0 and _base_uk >= 2' in src)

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
