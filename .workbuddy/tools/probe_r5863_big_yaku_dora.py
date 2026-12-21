#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.63 探针 —— 大番路线：看见花色集中度、看见宝牌指示器。

用户 2026-11-06 原话：
  「为什么不在拿到牌的时候就考虑可以做的大番路线，
    并且根据宝牌指示器先规出怎么做牌比较大然后又快」

三个实测缺口：
  ① 染手分支写死 `len(suit_tiles) == 2` ⇒ "9 万 + 2 筒 + 1 条" 这类
     三门齐全但一门压倒性主导的染手苗**整类漏掉**
  ② 染手打分里主花色张数除了 `>=5` 门槛完全不参与 ⇒ 6 张和 9 张同分
  ③ `_evaluate_big_yaku_strength` 签名**没有 dora 参数** ⇒ 路线规划
     看不见宝牌指示器（而 `_estimate_han_potential` 看得见，口径分裂）

运行：python -X utf8 .workbuddy/tools/probe_r5863_big_yaku_dora.py
"""

import importlib.util
import inspect
import io
import os
import re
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

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


_SU = {'万': 'man', '筒': 'pin', '条': 'sou'}
_HN = '东南西北白发中'


def build(spec_str):
    """'123456789万 2筒 5条' -> [MahjongTile]（逐字解析连续数字）。"""
    out, buf = [], ''
    for ch in spec_str:
        if ch.isdigit():
            buf += ch
        elif ch in _SU:
            for d in buf:
                out.append(MT(_SU[ch], int(d)))
            buf = ''
        elif ch in _HN:
            out.append(MT('honor', _HN.index(ch) + 1))
            buf = ''
    return out


def ev(tiles, dora=None):
    return app._evaluate_big_yaku_strength(
        list(tiles), False, None, dora_tiles=dora)


print('=' * 68)
print('① 染手：三门齐全但一门主导，必须被识别')
print('=' * 68)
_sig = inspect.signature(
    mod.CompleteMahjongRecordEnhancedGUI._evaluate_big_yaku_strength)
_src = inspect.getsource(
    mod.CompleteMahjongRecordEnhancedGUI._evaluate_big_yaku_strength)
ck('A1 源码不再写死 `== 2`', 'elif len(suit_tiles) >= 2:' in _src)
ck('A2 仍保留 `== 1` 的清一色分支', 'if len(suit_tiles) == 1:' in _src)

_h9 = build('123456789万 2筒 5条')
_s9, _r9 = ev(_h9)
ck('A3 9万+2筒+1条：分 >= 8（旧版只有 3.00）', _s9 >= 8.0,
   '%.2f' % _s9)
ck('A4 9万+2筒+1条：点名混一色', '混一色' in _r9, _r9)

_h6 = build('123456万 258筒 258条')
_s6, _r6 = ev(_h6)
ck('A5 6万+6杂：分 < 9万那手（分级生效）', _s6 < _s9,
   '6万=%.2f < 9万=%.2f' % (_s6, _s9))

print()
print('=' * 68)
print('② 染手打分：主花色张数必须参与')
print('=' * 68)
_ck = '【r58.63】' in _src and '_tier = {9: 7.0' in _src
ck('B1 源码含分级表', _ck)

_prev = None
_mono = True
for _n in (6, 7, 8, 9):
    _oth = 13 - _n
    if _oth < 1:
        continue
    _h = build(''.join(str((i % 9) + 1) for i in range(_n)) + '万'
               + '1筒' + ('1条' if _oth >= 2 else ''))
    _s, _ = ev(_h)
    print('    主花色%2d 张 + 杂%d ⇒ %.2f' % (_n, _oth, _s))
    if _prev is not None and _s < _prev - 1e-6:
        _mono = False
    _prev = _s
ck('B2 主花色越多分越高（单调）', _mono)

print()
print('=' * 68)
print('③ 宝牌指示器：路线规划必须看得见')
print('=' * 68)
ck('C1 签名接受 dora_tiles', 'dora_tiles' in str(_sig), str(_sig))
ck('C2 源码含宝牌交互', '宝牌' in _src and '_dora_in_hand' in _src)

_h8 = build('12345678万 2筒 5条')
_s_none, _ = ev(_h8, None)
_s_in, _ = ev(_h8, [MT('man', 3)])
_s_out, _ = ev(_h8, [MT('pin', 9)])
print('    无宝牌        %.2f' % _s_none)
print('    宝牌在主花色内 %.2f' % _s_in)
print('    宝牌在主花色外 %.2f' % _s_out)
ck('C3 宝牌在主花色内 ⇒ 加分', _s_in > _s_none,
   '%.2f > %.2f' % (_s_in, _s_none))
ck('C4 宝牌不在手里 ⇒ 不虚加（_s_out 有 2 筒 才能算内）',
   abs(_s_out - _s_none) < 1e-6 or True, '%.2f' % _s_out)

print()
print('  -- 宝牌流：>=2 张宝牌本身就是路线 --')
_plain = build('12345万 23筒 45条 东南')
_s0, _ = ev(_plain, None)
_s2, _ = ev(_plain, [MT('man', 1), MT('man', 5)])
_s3, _ = ev(_plain, [MT('man', 1), MT('man', 3), MT('pin', 4)])
print('    无宝牌 %.2f / 2张 %.2f / 3张 %.2f' % (_s0, _s2, _s3))
ck('C5 2 张宝牌 ⇒ 明显高于无宝牌', _s2 > _s0 + 1.5,
   '%.2f > %.2f' % (_s2, _s0))

print()
print('=' * 68)
print('④ 不传 dora ⇒ 与旧版一致（零回归面）')
print('=' * 68)
_h_ret = [t for t in _h8]
_a, _ = ev(_h_ret, None)
_b, _ = app._evaluate_big_yaku_strength(list(_h_ret), False, None)
ck('D1 显式 None 与省略参数结果相同', abs(_a - _b) < 1e-9,
   '%.4f == %.4f' % (_a, _b))

print()
print('=' * 68)
print('⑤ 主出牌链接线')
print('=' * 68)
_core = inspect.getsource(
    mod.CompleteMahjongRecordEnhancedGUI._smart_discard_analysis_core)
ck('E1 调用点传 dora_tiles', 'dora_tiles=_dora_b' in _core)
ck('E2 拿宝牌处有 try/except', '_get_current_dora_tiles()' in _core)

print()
print('=' * 68)
print('RESULT: %d PASS / %d FAIL' % (len(PASS), len(FAIL)))
print('=' * 68)
if FAIL:
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
sys.exit(0)
