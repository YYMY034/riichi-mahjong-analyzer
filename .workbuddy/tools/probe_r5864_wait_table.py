#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.64 探针 —— 三样日志接上：立直待形实测表 → 引擎先验。

用户 2026-11-06：「你上面三样日志里都有，只是还没接上。接上」

## 接的三样

1. `[WAIT] … 下家[已立直]要(两面): …`   ⇒ 对手立直 + 引擎待形判断
2. `[RIICHI] 我立直落点｜…｜听:3万 6万｜牌山32张` ⇒ 我方立直**真值**
3. `[WAITFULL] 上家 全表25张 前8: 5条5/7筒3/…` ⇒ 各家要牌分布

## 实测结论

原先验硬编码 两面 0.55 / 嵌张 0.20 / 边张 0.05 / 双碰 0.15 / 单骑 0.05。
牌河更新后仍 > 0.34 报出线 ⇒ 1605 个对手立直样本里 **99.9% 报"两面"**，
这个判断等于没做。

用我方立直真值（n=51）反推待形：
    两面 49.0% / 单骑 25.5% / 双碰 23.5% / 边张 2.0% / 嵌张 0%

⇒ **单骑从 5% 变 25.5%**（差 5 倍），这是原先验最失真的一处。

运行：python -X utf8 .workbuddy/tools/probe_r5864_wait_table.py
"""

import importlib.util
import io
import json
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
MT = mod.MahjongTile

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


TABLE = os.path.join(ROOT, 'logs', 'wait_shape_table.json')

print('=' * 68)
print('A. 实测表已生成')
print('=' * 68)
ck('A1 表文件存在', os.path.exists(TABLE))
_d = None
if os.path.exists(TABLE):
    _d = json.load(io.open(TABLE, encoding='utf-8'))
    for k in ('meta', 'opp_riichi_shape', 'my_riichi_waits',
              'full_table_tiles', 'shape_prior_block'):
        ck('A2 含字段 %s' % k, k in _d)
    _m = _d.get('meta') or {}
    _t = _m.get('totals') or {}
    print('    样本：对手立直 %s ｜ 我方立直 %s ｜ WAITFULL %s'
          % (_t.get('opp'), _t.get('mine'), _t.get('full')))
    ck('A3 三样都有数据',
       all((_t.get(k) or 0) > 0 for k in ('opp', 'mine', 'full')), _t)

print()
print('=' * 68)
print('B. shape_prior 来自真值，不是循环论证')
print('=' * 68)
if _d:
    _blk = _d.get('shape_prior_block') or {}
    ck('B1 来源标注是 my_riichi_waits',
       'my_riichi_waits' in str(_blk.get('source')), _blk.get('source'))
    _sp = _d.get('shape_prior')
    ck('B2 顶层有 shape_prior', isinstance(_sp, dict) and bool(_sp), _sp)
    if isinstance(_sp, dict):
        ck('B3 单骑不再是 0.05（原硬编码）',
           abs(float(_sp.get('tanki', 0)) - 0.05) > 0.01,
           'tanki=%s' % _sp.get('tanki'))
        ck('B4 五项齐全',
           all(k in _sp for k in ('ryanmen', 'kanchan', 'penchan',
                                  'shanpon', 'tanki')), list(_sp))

print()
print('=' * 68)
print('C. 引擎读到了实测表')
print('=' * 68)
GUI._BAYES_SHAPE_PRIOR_CACHE = None      # 清缓存，强制重读
_p = dict(GUI._bayes_shape_prior())
_def = dict(GUI._BAYES_SHAPE_PRIOR_DEFAULT)
print('    硬编码：%s' % {k: round(v, 3) for k, v in _def.items()})
print('    生效  ：%s' % {k: round(v, 3) for k, v in _p.items()})
ck('C1 生效先验 != 硬编码', any(abs(_p.get(k, 0) - _def.get(k, 0)) > 0.01
                            for k in _def))
ck('C2 单骑明显高于硬编码', _p.get('tanki', 0) > _def.get('tanki', 0) + 0.1,
   '%.3f vs %.3f' % (_p.get('tanki', 0), _def.get('tanki', 0)))
ck('C3 五类齐全', all(k in _p for k in _def), list(_p))
_s = sum(_p.values())
ck('C4 归一化（和 = 1）', abs(_s - 1.0) < 1e-6, '%.6f' % _s)
ck('C5 每类都有正地板（0 类也能被证据抬起来）',
   all(v > 0 for v in _p.values()),
   min(_p.values()))

print()
print('=' * 68)
print('D. 表缺失时回退硬编码（零回归面）')
print('=' * 68)
GUI._BAYES_SHAPE_PRIOR_CACHE = None
import shutil
import tempfile
_bak = TABLE + '.probe_bak'
_had = os.path.exists(TABLE)
try:
    if _had:
        shutil.move(TABLE, _bak)
    GUI._BAYES_SHAPE_PRIOR_CACHE = None
    _fb = dict(GUI._bayes_shape_prior())
    ck('D1 表缺失 ⇒ 回退硬编码',
       all(abs(_fb.get(k, 0) - _def.get(k, 0)) < 1e-9 for k in _def),
       _fb)
finally:
    if _had and os.path.exists(_bak):
        shutil.move(_bak, TABLE)
GUI._BAYES_SHAPE_PRIOR_CACHE = None

print()
print('=' * 68)
print('E. 后验确实用上了新先验')
print('=' * 68)
_rem = {}
for _s2 in ('man', 'pin', 'sou'):
    for _v in range(1, 10):
        _rem[(_s2, _v)] = 4
for _v in range(1, 8):
    _rem[('honor', _v)] = 4


def _prof(discs):
    return {'is_riichi': True, 'melds': [],
            'discards': [MT(s, v) for s, v in discs]}


_post, _cm = GUI._bayes_wait_dist_core(_prof([]), _rem)
ck('E1 空牌河时后验 ≈ 先验',
   abs(_cm.get('ryanmen', 0) - _p.get('ryanmen', 0)) < 0.02,
   '%.3f vs %.3f' % (_cm.get('ryanmen', 0), _p.get('ryanmen', 0)))
_p2, _cm2 = GUI._bayes_wait_dist_core(
    _prof([('man', 4), ('man', 5), ('pin', 4)]), _rem)
ck('E2 牌河改变后验（两面下降）',
   _cm2.get('ryanmen', 1) < _cm.get('ryanmen', 0),
   '%.3f → %.3f' % (_cm.get('ryanmen', 0), _cm2.get('ryanmen', 0)))
ck('E3 单骑类质量非零（旧先验下它几乎不会进 Top1）',
   _cm.get('tanki', 0) > 0.1, '%.3f' % _cm.get('tanki', 0))

print()
print('=' * 68)
print('RESULT: %d PASS / %d FAIL' % (len(PASS), len(FAIL)))
print('=' * 68)
if FAIL:
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
sys.exit(0)
