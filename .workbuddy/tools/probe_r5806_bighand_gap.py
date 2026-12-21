# -*- coding: utf-8 -*-
"""r58.6 诊断：用户那手「两个6万 / 三暗刻」在现有打点通道里能拿几分

用户原话（2026-11-02 14:58）：
    "我觉得早巡可以不用那么快立直，刚刚是两个6万的，后面又摸到了，
     这样就三暗刻了，就是大番了吧，我觉得这种时候可以等一会再立直"

要回答的问题：
  Q1 那手牌 `_evaluate_big_yaku_strength` 给几分？路线是什么？
  Q2 `_estimate_han_potential` 给几番？
  Q3 两条通道的 max 够不够 `DEFENSE_BIG_HAN_POT = 6.5`？
  Q4 「三暗刻」在路线表里存在吗？（grep 结果：不存在）
  Q5 ⑩ 大番分支的门槛 6.5 会不会被这手触发？

用法: python probe_r5806_bighand_gap.py
"""
import io
import os
import sys
import importlib.util

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
os.environ.setdefault('ZSMJ_NO_LOCK', '1')
GUI_FILE = os.environ.get('ZSMJ_GUI_FILE') or os.path.join(
    ROOT, '日麻记牌器增强版.py')

spec = importlib.util.spec_from_file_location('zsmj_r586', GUI_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

import bb_sim2  # noqa: E402

app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app
T = mod.MahjongTile

print('=' * 74)
print('r58.6 诊断：大番潜力通道的盲区')
print('=' * 74)
print('DEFENSE_BIG_HAN_POT =', mod.DEFENSE_BIG_HAN_POT,
      '/ RIICHI_BIG_HAND_POT =', GUI.RIICHI_BIG_HAND_POT)


def mk(spec_str):
    """'4566678 8 9m 126s 777s' 这种太麻烦，直接写显式列表。"""
    return [T(s, v) for s, v in spec_str]


# 用户那手（14 张，打牌前）
HAND14 = mk([('man', 4), ('man', 5), ('man', 6), ('man', 6), ('man', 7),
             ('man', 8), ('man', 8), ('man', 9),
             ('sou', 1), ('sou', 2), ('sou', 6),
             ('sou', 7), ('sou', 7), ('sou', 7)])

# 摸到第三张 6万 之后（用户说的"后面又摸到了"）
HAND15 = HAND14 + [T('man', 6)]

# 摸到第三张 8万（另一个暗刻方向）
HAND15b = HAND14 + [T('man', 8)]


def show(name, tiles):
    pot_r, routes = GUI._evaluate_big_yaku_strength(tiles, False)
    pot_h, parts = GUI._estimate_han_potential(tiles, False)
    print('\n--- %s（%d 张）---' % (name, len(tiles)))
    print('  路线分 _evaluate_big_yaku_strength = %.2f  路线=%s'
          % (pot_r, '/'.join(routes) or '（空）'))
    print('  番数   _estimate_han_potential     = %.2f  番面=%s'
          % (pot_h, '/'.join(parts) or '（空）'))
    print('  max = %.2f  |  DEFENSE_BIG_HAN_POT=%.2f ⇒ %s'
          % (max(pot_r, pot_h), mod.DEFENSE_BIG_HAN_POT,
             '豁免' if max(pot_r, pot_h) >= mod.DEFENSE_BIG_HAN_POT
             else '★不豁免★'))
    print('  RIICHI_BIG_HAND_POT=%.2f ⇒ ⑩ %s'
          % (GUI.RIICHI_BIG_HAND_POT,
             '会拦成⚠️' if (pot_r >= GUI.RIICHI_BIG_HAND_POT and routes)
             else '★不拦，落 ⑪ ✅推荐立直★'))
    return pot_r, pot_h, routes, parts


print('\n' + '=' * 74)
print('[Q1~Q5] 用户那手的三档状态')
print('=' * 74)
show('A 打牌前 14 张（现场）', HAND14)
show('B 摸到第三张 6万（用户说的"又摸到了"）', HAND15)
show('C 摸到第三张 8万', HAND15b)

# 对照：真·三暗刻手，看现有通道认不认
print('\n' + '=' * 74)
print('[对照] 真·三暗刻雏形：3 暗刻 + 1 对子 + 2 张散牌')
print('=' * 74)
HAND_TRIPLE = mk([('man', 6), ('man', 6), ('man', 6),
                  ('sou', 7), ('sou', 7), ('sou', 7),
                  ('pin', 8), ('pin', 8), ('pin', 8),
                  ('man', 2), ('man', 2),
                  ('sou', 3), ('sou', 4)])
show('D 三暗刻已成立（3 暗刻+对子+搭子）', HAND_TRIPLE)

HAND_TRIPLE2 = mk([('man', 6), ('man', 6), ('man', 6),
                   ('sou', 7), ('sou', 7), ('sou', 7),
                   ('pin', 8), ('pin', 8),
                   ('pin', 9), ('pin', 9),
                   ('man', 2), ('man', 2), ('sou', 3)])
show('E 两暗刻+三对子（三暗刻雏形，用户那种）', HAND_TRIPLE2)

print('\n' + '=' * 74)
print('[Q6] 路线名清单里有没有"三暗刻"')
print('=' * 74)
for nm in ('三暗刻', '四暗刻', '暗刻', '对对和'):
    print('  grep "%s" 出现次数 = %d'
          % (nm, open(GUI_FILE, encoding='utf-8').read().count(nm)))

print('\n诊断结束（这是只读探针，不改任何行为）')
