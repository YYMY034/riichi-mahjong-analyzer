# -*- coding: utf-8 -*-
"""复现用户 2026-10-30 10:4x 报的进张数问题。

局面（用户口述）：
  手牌：2万 4万  2条x2  6条x3        （7 张暗手）
  副露：吃 3万4万5万；暗杠 东x4
问：面板显示「进张 15 枚」，但关键进张（3万）场上只剩 1 枚。

测试矩阵：
  A. 杠按 3 张（标准等效）：meld=[3m4m5m, E,E,E]，n=13
  B. 杠按 4 张：meld=[3m4m5m, E,E,E,E]，n=14（走 14 分支）
  各自 x known_used（含/不含副露牌、含/不含牌河已见）→ 看哪种组合出 15。
"""
import os
import sys
from collections import Counter

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

import bb_sim2
mod = bb_sim2.load_mod(None)
app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI).app
MT = mod.MahjongTile

def T(code):
    """'2m'/'E' -> MahjongTile"""
    if code == 'E':
        return MT('honor', 1)
    if code == 'S':
        return MT('honor', 2)
    return MT('man' if code.endswith('m') else
              ('pin' if code.endswith('p') else 'sou'), int(code[0]))

hand7 = ['2m', '4m', '2s', '2s', '6s', '6s', '6s']
meld_eat = ['3m', '4m', '5m']
meld_kan3 = ['E', 'E', 'E']
meld_kan4 = ['E', 'E', 'E', 'E']

ku_base = Counter()          # 假设牌河无已见
ku_river = Counter({'3m': 2, '4m': 1})   # 假设 3万 被打过 2 张（用户"只剩1枚"）
ku_full = Counter({'3m': 3})             # 3万 已见 3（副露1+河2）→ 剩 1

def show(name, hand, meld, ku):
    tiles = [T(c) for c in hand]
    meld_t = [T(c) for c in meld]
    ku_t = Counter({T(k): v for k, v in ku.items()})
    n = len(tiles) + len(meld_t)
    try:
        sh = app._calculate_shanten_exact(tiles + meld_t)
    except Exception as e:
        sh = 'ERR %s' % e
    try:
        u = app._count_ukeire(tiles, known_used=ku_t, meld_tiles=meld_t)
    except Exception as e:
        u = 'ERR %s' % e
    print('%-46s n=%2d shanten=%s  ukeire=%s' % (name, n, sh, u))

print('== A. 杠按 3 张（等效 13 张）==')
show('A1  无 known_used', hand7, meld_eat + meld_kan3, {})
show('A2  known=副露3m1(正确做法)', hand7, meld_eat + meld_kan3, {'3m': 1})
show('A3  known=副露1+河2(用户观察)', hand7, meld_eat + meld_kan3, {'3m': 3})
show('A4  known=河2(漏算副露)', hand7, meld_eat + meld_kan3, {'3m': 2, '4m': 1})

print('== B. 杠按 4 张（等效 14 张，走 14 分支）==')
show('B1  无 known_used', hand7, meld_eat + meld_kan4, {})
show('B2  known=东4+3m1', hand7, meld_eat + meld_kan4, {'E': 4, '3m': 1})
show('B3  known=东4+3m3', hand7, meld_eat + meld_kan4, {'E': 4, '3m': 3})

print('== C. 14 张决策点模拟（7+1 摸牌，逐候选）==')
for draw in ['3m', '5m', '1m', '2s', '7s']:
    h8 = hand7 + [draw]
    print('-- 摸 %s --' % draw)
    for out in sorted(set(h8)):
        h7 = list(h8)
        h7.remove(out)
        show('   打%s' % out, h7, meld_eat + meld_kan3,
             {'3m': 1, 'E': 4})
