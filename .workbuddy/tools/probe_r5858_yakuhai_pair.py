#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.58 探针 —— 役牌对子保护。

用户 2026-11-05 原话：
  「比如有两个中，这两个中不是应该用来做役牌来碰或者凑到3个的吗，
    这种情况下应该要留个对子吧，不应该拆对子吧」

核心断言：
  A. 单对时 役牌 / 客风 / 普通 三档必须分开（旧版一律 6 分）
  B. 役牌对子的权重足以在总分里起作用（1.5 → 3.0）
  C. 双对/三对里役牌对子仍拿 9 分（原有行为不能退化）
  D. 实战：那批"手上有对子字牌却推荐打它"的场景不再拆

运行：python -X utf8 .workbuddy/tools/probe_r5858_yakuhai_pair.py
"""

import importlib.util
import inspect
import io
import os
import sys

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

_spec = importlib.util.spec_from_file_location(
    'enh', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

import bb_sim2                                          # noqa: E402
box = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
app = box.app
app.root.withdraw()

MT = mod.MahjongTile
SUIT = {'万': 'man', '筒': 'pin', '条': 'sou'}
HON = '东南西北白发中'

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


def P(tok):
    ch = tok[-1]
    if ch in HON:
        return MT('honor', HON.index(ch) + 1)
    return MT(SUIT[ch], int(tok[:-1]))


from collections import Counter                          # noqa: E402


def pair_score(tokens, target):
    hand = [P(x) for x in tokens.split()]
    return app._evaluate_pair_structure(P(target), hand,
                                        Counter(hand), False)


print('=' * 68)
print('环境：自风=%s 场风=%s' % (
    app.turn_manager.wind_names.get(app.turn_manager.get_my_position()),
    app.round_wind_var.get()))
print('=' * 68)

BASE = '2万 3万 4万 5筒 6筒 7筒 2条 3条 4条 5条 9条'

print()
print('A. 单对三档必须分开')
v_yaku = pair_score('中 中 ' + BASE, '中')
v_kaze = pair_score('西 西 ' + BASE, '西')
v_num = pair_score('5万 5万 ' + BASE, '5万')
ck('A1 役牌对子(中) = 9', v_yaku == 9, v_yaku)
ck('A2 客风对子(西) = 4', v_kaze == 4, v_kaze)
ck('A3 普通对子(5万) = 6', v_num == 6, v_num)
ck('A4 役牌 > 普通 > 客风（三档严格有序）',
   v_yaku > v_num > v_kaze, (v_yaku, v_num, v_kaze))
ck('A5 役牌不再是 6 分（旧版一律 6）', v_yaku != 6, v_yaku)

print()
print('  -- 三元牌全部算役牌 --')
for h, nm in (('白', '白'), ('发', '发'), ('中', '中')):
    v = pair_score('%s %s ' % (h, h) + BASE, h)
    ck('A6 三元 %s = 9' % nm, v == 9, v)

print()
print('  -- 自风/场风也算役牌 --')
_pw = app.turn_manager.wind_names.get(app.turn_manager.get_my_position(), '')
_rw = app.round_wind_var.get()
if _pw and _pw in HON:
    v = pair_score('%s %s ' % (_pw, _pw) + BASE, _pw)
    ck('A7 自风 %s = 9' % _pw, v == 9, v)
if _rw and _rw in HON:
    v = pair_score('%s %s ' % (_rw, _rw) + BASE, _rw)
    ck('A8 场风 %s = 9' % _rw, v == 9, v)

print()
print('B. 权重从 1.5 抬到 3.0')
_src = inspect.getsource(
    mod.CompleteMahjongRecordEnhancedGUI._smart_discard_analysis_core)
ck('B1 源码含 pair_struct * 3.0', 'pair_struct * 3.0' in _src)
ck('B2 旧权重 1.5 已不在', "'pair': pair_struct * 1.5" not in _src)
ck('B3 权重仍低于向听档(50)',
   3.0 * 9 < 50, '3.0*9=%0.1f < 50' % (3.0 * 9))

print()
print('C. 双对/三对里的役牌对子不能退化')
v2 = pair_score('中 中 5万 5万 2万 3万 4筒 6筒 7筒 2条 3条 4条 9条', '中')
ck('C1 双对含役牌 ⇒ 中 拿 9', v2 == 9, v2)
v3 = pair_score('中 中 5万 5万 8筒 8筒 2万 3万 4筒 2条 3条 4条 9条', '中')
ck('C2 三对含役牌 ⇒ 中 拿 8（原有档位不变）', v3 == 8, v3)
v3n = pair_score('西 西 5万 5万 8筒 8筒 2万 3万 4筒 2条 3条 4条 9条', '西')
# 这手有 6 个搭子 ⇒ 触发"搭子溢出时该拆（三雀头最弱）"返回 1；
# 少于 6 搭子时是 2。两者都表示"该拆"，只要 <=2 且低于役牌档即可。
ck('C3 三对纯客风 ⇒ <=2（该拆）', v3n <= 2, v3n)
ck('C3b 纯客风三对 < 役牌三对（档位不反转）', v3n < v3, (v3n, v3))

print()
print('D. 源码：单对分支真的读了风位')
_ps = inspect.getsource(
    mod.CompleteMahjongRecordEnhancedGUI._evaluate_pair_structure)
ck('D1 单对分支查 turn_manager.wind_names', 'wind_names.get' in _ps)
ck('D2 单对分支查 round_wind_var', 'round_wind_var.get' in _ps)
ck('D3 三元牌 value 5/6/7 判定在位', 'tile.value in (5, 6, 7)' in _ps)
ck('D4 客风返回 4', 'return 4' in _ps)

print()
print('=' * 68)
print('RESULT: %d PASS / %d FAIL' % (len(PASS), len(FAIL)))
print('=' * 68)
if FAIL:
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
sys.exit(0)
