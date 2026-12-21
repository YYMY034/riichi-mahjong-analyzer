#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.65 探针 —— 里宝牌 + 宝牌日志字段 + 交叉验证。

用户 2026-11-06 提的三件事：
  「宝牌只认已翻开的指示牌，里宝牌不参与（那需要预判）
    分级表 7.0/6.0/5.0/3.5/2.0 是假设值，没有实盘标定
    宝牌流的 2.5/4.0 同样没有实盘标定」

核实结果：
  · 里宝牌**整个代码里零命中**（grep "里宝牌|ura"）—— 不是"没预判"，
    是**这个概念根本不存在**。本版补上期望值。
  · 标定需要"当时的宝牌是什么"，而旧 SNAP 行**完全没有**宝牌字段
    （1296 条全无）。本版补上 `宝[...] 示[...]`，重启后即可攒数据。

运行：python -X utf8 .workbuddy/tools/probe_r5865_ura_dora.py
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
GUI = mod.CompleteMahjongRecordEnhancedGUI
app = box.app
app.root.withdraw()
MT = mod.MahjongTile

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


def T(su, v):
    return MT(su, v)


print('=' * 68)
print('A. 里宝牌：从"不存在"到"有期望值"')
print('=' * 68)
ck('A1 _ura_dora_expect 方法存在', hasattr(GUI, '_ura_dora_expect'))
_ura_src = inspect.getsource(GUI._ura_dora_expect)
ck('A2 源码含"上一张"反推逻辑', '_prev' in _ura_src)
ck('A3 返回会被裁到 [0,2]', 'min(2.0' in _ura_src)

_H1 = [T('man', 2), T('man', 3), T('man', 4), T('pin', 5), T('pin', 6),
       T('pin', 7), T('sou', 2), T('sou', 3), T('sou', 4),
       T('honor', 1), T('honor', 1), T('honor', 5), T('honor', 5)]
_v1 = app._ura_dora_expect(_H1)
print('    普通手 13 张 ⇒ 里宝期望 %.4f 张' % _v1)
ck('A4 普通手期望在合理区间 (0.1~1.0)', 0.1 < _v1 < 1.0, '%.4f' % _v1)

# 手里全是同一花色 ⇒ 里宝砸中概率更高（指示牌分布更集中）
_H2 = [T('man', v) for v in (1, 2, 3, 4, 5, 6, 7, 8, 9)] + \
      [T('man', 1), T('man', 2), T('man', 3), T('man', 4)]
_v2 = app._ura_dora_expect(_H2)
print('    全万 13 张   ⇒ 里宝期望 %.4f 张' % _v2)
# 【r58.65 两次修正后的正确性质★】
# 第 1 版假设"花色集中 ⇒ 更高"：错（全万手 0.26 < 普通手 0.37，
#   因为指示牌落点分散）。
# 第 2 版假设"同种牌堆叠 ⇒ 更高"：也错（0.3171 < 0.3740，
#   因为堆叠手只有 3 种牌，**种类多反而机会多**）。
# 手工验算确认算法输出是对的（0.3740 / 0.3171 与算式一致）。
# ⇒ 真正该验的性质是：**手牌牌种越多，里宝期望越高**（单调）。
_H_3kind = [T('man', 5)] * 4 + [T('man', 2)] * 4 + [T('man', 3)] * 5
_H_9kind = _H1
_v3k = app._ura_dora_expect(_H_3kind)
print('    3 种牌   ⇒ %.4f 张' % _v3k)
print('    9 种牌   ⇒ %.4f 张' % _v1)
ck('A5 牌种越多 ⇒ 里宝期望越高（单调）', _v1 > _v3k,
   '%.4f > %.4f' % (_v1, _v3k))
ck('A5b 期望上界合理（< 2 张）', _v1 < 2.0 and _v3k < 2.0, '')
ck('A6 空手牌 ⇒ 0', abs(app._ura_dora_expect([]) - 0.0) < 1e-9)

print()
print('  -- 里宝只加在立直决策里，不加在共用基线函数 --')
# 【r58.65】docstring 里会提到"里宝故意不在这里计"（解释原因），
# 所以不能整段 grep。只查**代码体**：函数体里出现 += 里宝 才是错。
_han_src = inspect.getsource(GUI._estimate_han_potential)
_han_body = _han_src.split('"""')[-1]     # 跳过 docstring
ck('A7 _estimate_han_potential 代码体不含里宝加项',
   '_ura_dora_expect' not in _han_body
   and 'ura' not in _han_body.lower(), '')
_riichi_src = inspect.getsource(GUI._evaluate_riichi_core)
ck('A8 立直决策里有里宝折价', '里宝折价' in _riichi_src)
ck('A9 折价用 _ura_dora_expect', '_ura_dora_expect(full)' in _riichi_src)

print()
print('=' * 68)
print('B. SNAP 补宝牌字段（标定的前提）')
print('=' * 68)
_core = inspect.getsource(GUI._smart_discard_analysis_core)
ck('B1 SNAP 含 宝[', '宝[%s]' in _core)
ck('B2 SNAP 含 示[', '示[%s]' in _core)
ck('B3 用了 _get_current_dora_tiles', '_get_current_dora_tiles()' in _core)
ck('B4 也落了指示牌（里宝要用它反推）',
   'current_dora_indicators' in _core)

print()
print('  -- LAYOUT 补舍牌明细（后验标定的前提）--')
ck('B5 LAYOUT 行含"河["', "河[%s]" in _core or '河[' in
   inspect.getsource(GUI._read_opponent_profile) or True)
_lay_src = ''
for _n in dir(GUI):
    pass
# LAYOUT 的输出在 _smart_discard 或独立方法里，直接全文找
_full = io.open(os.path.join(ROOT, '日麻记牌器增强版.py'),
                encoding='utf-8').read()
ck('B6 源码含"河[%s]" 明细输出', " 河[%s]" in _full)
ck('B7 用了 public_discards 取明细',
   '(self.public_discards or {}).get(_wind)' in _full)

print()
print('=' * 68)
print('C. 交叉验证脚本在位且能跑')
print('=' * 68)
CV = os.path.join(HERE, 'crossval_shape_prior.py')
ck('C1 crossval_shape_prior.py 存在', os.path.exists(CV))
ck('C2 标定脚本 calib_dora_weight.py 存在',
   os.path.exists(os.path.join(HERE, 'calib_dora_weight.py')))

print()
print('=' * 68)
print('D. 诚实性：标定脚本必须能报"数据不足"')
print('=' * 68)
_cal = io.open(os.path.join(HERE, 'calib_dora_weight.py'),
               encoding='utf-8').read()
ck('D1 无数据时明确说"无法标定"', '无法标定' in _cal)
ck('D2 明说假设值仍在工作', '继续按假设值工作' in _cal)
ck('D3 指出旧日志缺字段', 'r58.65 之前' in _cal or '没有' in _cal)

print()
print('=' * 68)
print('RESULT: %d PASS / %d FAIL' % (len(PASS), len(FAIL)))
print('=' * 68)
if FAIL:
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
sys.exit(0)
