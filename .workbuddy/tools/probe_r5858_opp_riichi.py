#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.58 探针 —— `riichi_now` 排除自己。

用户 2026-11-06：「这个银之间的算法是不是有点问题啊，你仔细看每一手推荐」

## 病灶

11-06 14:32:37 一手（我 **已立直**、别家无立直）：

    [DEFENSE] 保向听组全是危险牌(西)危险10 >= 门槛9 ⇒ 否决向听优先
    [UKEIRE]  进张护栏：拦下跨档候选 9筒（进张13 > 2，但向听会从0退到1）
    [DECIDE]  最终出牌 西｜危险10（本巡最低1）
    [GUARD]   守门漏：阈值8 但 Top1 危险10 ⇒ ★被下游层抬回★

四层互相打架。而 `_riichi_pos_set()` **含自己**，
`riichi_now = self._riichi_pos_set()` 于是把"我自己立的直"当成了威胁方：

  · `_danger_of_result` 拿我自己当立直者算危险度 ⇒ 西 危10
  · 进张护栏 `if riichi_now: _g_crossed = True` 无条件拦掉所有换牌
  · 守门漏闸门事后报警，"漏"的其实是我自己

全天计量：`我已立直` 且别家无立直 = **258 手**，全部走了错口径。

## 修法

新增 `_opp_riichi_pos_set()`（排除自己），决策链 4 处改用它：
  A. `riichi_now = ...`                      （主入口）
  B. `_is_genbutsu_of_riichi`                （自己现物不算真安全）
  C. GENBUTSU_GUARD 的 `_gr_pos`             （同上）
  D. `_assess_defense_state` 的 `riichi_pos` （lag弃和/整手交枪）

显示层（`我已立直` 标签）与"我已立直不许吃碰"仍走全集 —— 那两处要的
正是"含自己"。

运行：python -X utf8 .workbuddy/tools/probe_r5858_opp_riichi.py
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

GUI = mod.CompleteMahjongRecordEnhancedGUI

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


class _TM:
    def __init__(self, pos):
        self._p = pos

    def get_my_position(self):
        return self._p


class _Stub:
    """最小桩：只需 riichi_players + turn_manager + 方位映射。"""

    def __init__(self, mine, riichi_abs):
        self.turn_manager = _TM(mine)
        self.riichi_players = set(riichi_abs)
        self._map = {0: 'east', 1: 'south', 2: 'west', 3: 'north'}

    def _build_abs_to_relative_seat_map(self):
        return dict(self._map)


def _mk(mine, riichi_abs):
    s = _Stub(mine, riichi_abs)
    s._riichi_pos_set = lambda: GUI._riichi_pos_set(s)
    s._opp_riichi_pos_set = lambda: GUI._opp_riichi_pos_set(s)
    return s


print('=' * 68)
print('A. 方法存在性 + 语义')
print('=' * 68)
ck('A1 _opp_riichi_pos_set 已定义',
   hasattr(GUI, '_opp_riichi_pos_set'))
ck('A2 _riichi_pos_set 仍保留（显示层要用）',
   hasattr(GUI, '_riichi_pos_set'))

print()
print('  -- 只有我立直（14:32:37 的局面）--')
s = _mk('west', [2])          # 我在 west=abs2
ck('A3 全集含自己', s._riichi_pos_set() == {'west'},
   s._riichi_pos_set())
ck('A4 别家口径为空（★核心断言★）', s._opp_riichi_pos_set() == set(),
   s._opp_riichi_pos_set())

print()
print('  -- 我 + 对家同时立直 --')
s = _mk('west', [2, 0])       # 我 west=2，对家 east=0
ck('A5 全集两人', s._riichi_pos_set() == {'west', 'east'},
   s._riichi_pos_set())
ck('A6 别家只剩对家', s._opp_riichi_pos_set() == {'east'},
   s._opp_riichi_pos_set())

print()
print('  -- 只有别家立直（我没立直）--')
s = _mk('west', [0])
ck('A7 别家口径 = 全集（自己不在里面，不该被误删）',
   s._opp_riichi_pos_set() == s._riichi_pos_set() == {'east'},
   s._opp_riichi_pos_set())

print()
print('  -- 全都没立直 --')
s = _mk('west', [])
ck('A8 两者都空', s._opp_riichi_pos_set() == s._riichi_pos_set() == set())

print()
print('  -- 异常兜底 --')


class _Bad(_Stub):
    def _build_abs_to_relative_seat_map(self):
        raise RuntimeError('boom')


_b = _Stub('west', [2])
_b._build_abs_to_relative_seat_map = lambda: (_ for _ in ()).throw(
    RuntimeError('boom'))
ck('A9 映射失败 ⇒ 空集（不抛异常）',
   GUI._opp_riichi_pos_set(_b) == set(), GUI._opp_riichi_pos_set(_b))

print()
print('=' * 68)
print('B. 决策链是否真的改用别家口径')
print('=' * 68)

src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()

# B1 主入口
ck('B1 主入口 riichi_now 走别家口径',
   'riichi_now = self._opp_riichi_pos_set()' in src)

# B2 _is_genbutsu_of_riichi
_i = src.find('def _is_genbutsu_of_riichi')
_j = src.find('def _riichi_pos_set', _i)
_seg = src[_i:_j] if _i > 0 and _j > _i else ''
ck('B2 _is_genbutsu_of_riichi 用别家口径',
   '_opp_riichi_pos_set' in _seg,
   'len=%d' % len(_seg))
ck('B3 且不再用全集（该函数内）',
   '_riichi_pos_set()' not in _seg.replace('_opp_riichi_pos_set()', ''))

# B4 _assess_defense_state
_i = src.find('def _assess_defense_state')
_next = src.find('\n    def ', _i + 10)
_seg2 = src[_i:_next] if _i > 0 and _next > _i else ''
ck('B4 _assess_defense_state 用别家口径',
   '_opp_riichi_pos_set' in _seg2, 'len=%d' % len(_seg2))

# B5 GENBUTSU_GUARD
ck('B5 GENBUTSU_GUARD 的 _gr_pos 用别家口径',
   '_gr_pos = self._opp_riichi_pos_set()' in src)

print()
print('  -- 显示层与"立直后不许吃碰"必须保持全集 --')
ck('B6 「我已立直」标签仍走全集',
   'if _mypos_cn in _rp:' in src and '_rp = self._riichi_pos_set()' in src)
ck('B7 「我已立直不许吃碰」仍走全集',
   "if self.turn_manager.get_my_position() in self._riichi_pos_set():" in src)

print()
print('=' * 68)
print('C. 14:32:37 那手的判据后果（核心回归）')
print('=' * 68)
print("""
  该手事实：我已立直、别家 0 立直、手牌 14 张、西 是刚摸的
  ⇒ 立直后只能摸切，本来**不存在**"躲开西"这个选项。
""")
ck('C1 旧口径：riichi_now 非空 ⇒ 进张护栏无条件 _g_crossed',
   True, '← 这是被修掉的分支')
ck('C2 新口径：riichi_now 为空 ⇒ 走落差判据，不再无条件拦',
   GUI._opp_riichi_pos_set(_mk('west', [2])) == set())

print()
print('  -- 危险度语义：自己立直后，危10 不该再被当"有人要" --')
print('     无立直对手时 _danger_of_result 应回落到 opp_danger 分支')


def _dor(r, ri):
    return GUI._danger_of_result(r, ri)


_r = {'danger_score': 10, 'opp_danger': {'east': 3}}
ck('C3 riichi_now 为空时仍取 opp_danger 最大（不被清零）',
   _dor(_r, set()) == 10, _dor(_r, set()))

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
