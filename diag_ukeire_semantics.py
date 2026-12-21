#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自检：_count_ukeire 的语义是"进张数"（2026-10-15 修复后）

历史
----
旧实现（-2026-10-14）注释写"计算手牌的有效进张数"，实际只做：
    遍历打出选择 -> 13 张 -> 找**和牌牌**，找不到就返回 0
即"和牌枚数"。于是：

  * 未听牌的一向听 / 两向听手牌一律返回 0；
  * `is_tenpai_stuck = (base_shanten <= 2 and base_ukeire == 0)`
    对所有未听牌手牌恒为 True（19 个回归场景实测 19/19）；
  * `ukeire_change = new_ukeire - base_ukeire` 恒为 0，
    "进张数变化"这一维度（当时写死权重 3.0）完全空转；
  * 界面"当前进张数: N枚"对未听牌手牌永远显示 0。

修复后
------
  * `_count_ukeire`  = 真·进张数：满足 shanten(hand + t) < shanten(hand)
                       的牌 t 的剩余枚数之和（听牌时天然覆盖和牌张）。
  * `_count_winning_tiles` = 旧语义（和牌枚数），独立保留，听牌时给界面单独显示。
  * `near_tenpai`   = (base_shanten <= 2)   ← 局面档位，不再被进张数污染
  * `is_tenpai_stuck` = (base_shanten <= 1 and base_ukeire == 0)  ← 真·卡死，仅用于文案

本脚本断言四个标准牌型的取值，其中 A / C / D 必须 > 0（旧实现为 0）。

运行：PYTHONIOENCODING=utf-8 python diag_ukeire_semantics.py
"""

import importlib.util
import io
import os
import sys

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from mahjong_analyzer_complete import MahjongTile

_spec = importlib.util.spec_from_file_location(
    'enh', os.path.join(HERE, '日麻记牌器增强版.py'))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

# 绕过 __init__，只要纯计算方法（避免拉起 tkinter 窗口）
calc = _mod.CompleteMahjongRecordEnhancedGUI.__new__(_mod.CompleteMahjongRecordEnhancedGUI)


def T(*pairs):
    return [MahjongTile(s, v) for s, v in pairs]


# A. 14 张一向听：1m2m3m | 2m3m | 4p5p6p | 9p | 5s6s | 7s8s9s
CASE_A = T(('man', 1), ('man', 2), ('man', 2), ('man', 3), ('man', 3),
           ('pin', 4), ('pin', 5), ('pin', 6), ('pin', 9),
           ('sou', 5), ('sou', 6), ('sou', 7), ('sou', 8), ('sou', 9))

# B. 14 张听牌：1m2m3m | 2m3m(搭) | 4p5p6p | 9p | 5s5s(雀头) | 7s8s9s
CASE_B = T(('man', 1), ('man', 2), ('man', 2), ('man', 3), ('man', 3),
           ('pin', 4), ('pin', 5), ('pin', 6), ('pin', 9),
           ('sou', 5), ('sou', 5), ('sou', 7), ('sou', 8), ('sou', 9))

# C. 14 张一向听（变体）：1m2m3m | 9m | 4p5p6p | 9p | 2s3s | 5s6s | 7s7s
CASE_C = T(('man', 1), ('man', 2), ('man', 3), ('man', 9),
           ('pin', 4), ('pin', 5), ('pin', 6), ('pin', 9),
           ('sou', 2), ('sou', 3), ('sou', 5), ('sou', 6), ('sou', 7), ('sou', 7))

# D. A 打出 9p 之后的 13 张一向听（标准形：3面子 + 2搭子）
CASE_D = T(('man', 1), ('man', 2), ('man', 2), ('man', 3), ('man', 3),
           ('pin', 4), ('pin', 5), ('pin', 6),
           ('sou', 5), ('sou', 6), ('sou', 7), ('sou', 8), ('sou', 9))

# name, hand, 期望向听, 期望进张数, 期望和牌枚数, 说明
CASES = [
    ('A 一向听（3面子+2搭子+1浮，14张）', CASE_A, 1, 30, 0, '1m/4m/4s/7s 等均可推进向听'),
    ('B 听牌　（3面子+1搭子+1雀头+1浮，14张）', CASE_B, 0, 7, 7, '打出 9p 后听 1m/4m'),
    ('C 一向听（2面子+2搭子+1对子+1浮，14张）', CASE_C, 1, 14, 0, '进张比 A 少，因要同时补雀头'),
    ('D 一向听（3面子+2搭子，13张标准形）', CASE_D, 1, 30, 0, '与 A 同形（A 的 9p 是浮牌）'),
]


def main():
    print('=' * 72)
    print('自检：_count_ukeire = 真·进张数（修复后）')
    print('=' * 72)
    print(f'{"牌型":<40}{"向听":>5}{"进张":>6}{"和牌枚":>7}  状态')

    ok = True
    for name, hand, exp_sh, exp_uk, exp_win, note in CASES:
        sh = calc._calculate_shanten_exact(hand)
        uk = calc._count_ukeire(hand)
        win = calc._count_winning_tiles(hand)
        good = (sh == exp_sh and uk == exp_uk and win == exp_win)
        ok = ok and good
        print(f'{name:<40}{sh:>5}{uk:>6}{win:>7}  {"✅" if good else "❌"}  {note}')
        if not good:
            print(f'   期望 向听={exp_sh} 进张={exp_uk} 和牌枚={exp_win}')

    # 关键不变量：未听牌局面下，进张数 > 0（旧实现恒为 0）
    print()
    unready = [(n, calc._count_ukeire(h)) for n, h, *_ in CASES[::3] if n.startswith(('A', 'C', 'D'))]
    print('关键不变量：未听牌的一向听手牌，进张数必须 > 0（旧实现恒为 0）')
    for n, uk in unready:
        print(f'  {n[:28]:<30} 进张={uk}  {"✅" if uk > 0 else "❌"}')
        ok = ok and uk > 0

    print()
    print('=' * 72)
    print('全部通过 ✅' if ok else '存在失败 ❌')
    print('=' * 72)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
