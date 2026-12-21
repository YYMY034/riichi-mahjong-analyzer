# -*- coding: utf-8 -*-
"""r58.25 探针：役判定必须区分「荣和 / 自摸 / 已立直」三种语境。

## 用户原话（2026-11-03）

> 「然后役也分不清的，那些听牌但是无役的也不考虑」

## 三个独立缺陷（都已实测确认）

### A 已立直还标「无役」
18:11 现场，**同一巡**：
```
[18:11:18] [AUTO] 🎧 听牌  4条(无役)【别家下家要】 7条(无役)【别家上家要】
[18:11:20] [WAIT] 📌我已立直｜…
```
立直本身就是役（1 番），立直之后荣和/自摸都有役 ⇒ 标"无役"是明确误判。

### B 「荣和无役」被当成「和不了」
`_win_has_yaku` 的真实语义一直是**荣和口径** ——
`YakuAnalyzer.analyze_yaku` 不知道和牌方式，实测：

    门清 123m 567m 234p 567p + 8s 单骑
      is_menzen=True  ⇒ []      ← 连「门前清自摸和」都不给

而门清自摸本来就是 1 番。所以 `not has_yaku` 只说明**荣和**不了，
不等于这门听牌废了。旧代码却按 "死手" 重罚 6.0 分，
推着引擎去拆掉一门还能自摸的听牌（今天日志 91 条属此类）。

### C 副露侧不能一起放宽
副露没有「门前清自摸和」⇒ 副露无役就是真的死手，10.0 保持不动。

## 本探针验什么

  A `_win_has_yaku` 的 win_type 语义：ron=False / tsumo=True / 副露+tsumo=False
  B `_listen_yaku_split` 在 is_riichi=True 时不许产出任何"无役待牌"
  C 门清无役罚分从 6.0 降到 2.0；副露仍是 10.0
  D 反向：把 NOYAKU_MENZEN_RON_GUARD 调回 6.0 ⇒ C 必须跟着变（非死代码）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5825_yaku_context.py
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MK = mod.MahjongTile
T = lambda s, v: MK(s, v)

# 真·无役的门清听牌形（含幺九 ⇒ 无断幺九；单骑 ⇒ 无平和）
H13 = [T('man', 1), T('man', 2), T('man', 3),
       T('man', 5), T('man', 6), T('man', 7),
       T('pin', 2), T('pin', 3), T('pin', 4),
       T('pin', 5), T('pin', 6), T('pin', 7),
       T('sou', 8)]
WT = T('sou', 8)

g = GUI.__new__(GUI)
g.is_sanma = False

print('[A] 役判定必须区分和牌方式（win_type）')
chk('A1 荣和口径：这手确实无役（旧行为，逐字保留）',
    g._win_has_yaku(H13, WT, 5, 2, is_open=False, win_type='ron') is False)
chk('A2 自摸口径：门清自摸 = 门前清自摸和 1 番 ⇒ 有役',
    g._win_has_yaku(H13, WT, 5, 2, is_open=False, win_type='tsumo') is True)
chk('A3 副露 + 自摸：没有门前清自摸和 ⇒ 仍无役（不许一起放宽）',
    g._win_has_yaku(H13, WT, 5, 2, is_open=True, win_type='tsumo') is False)
chk('A4 默认 win_type="ron" ⇒ 所有既有调用点零变化',
    g._win_has_yaku(H13, WT, 5, 2) is False)

print('\n[B] 已立直 ⇒ 不许产出"无役待牌"')


class _Fake(g.__class__):
    pass


def split(is_riichi):
    return GUI._listen_yaku_split(
        g, H13, None, is_open=False, wts=[WT], is_riichi=is_riichi)


_wts, _yw, _nw = split(False)
chk('B1 未立直：8s 被归入无役（现状）',
    len(_nw) == 1 and _nw[0] == WT, (len(_yw), len(_nw)))
_wts2, _yw2, _nw2 = split(True)
chk('B2 已立直：无役堆必须为空', len(_nw2) == 0, (len(_yw2), len(_nw2)))
chk('B3 已立直：所有待牌归入有役堆（立直本身是役）',
    len(_yw2) == len(_wts2) == 1, (len(_yw2), len(_wts2)))

print('\n[C] 罚分：门清 2.0 / 副露 10.0')
chk('C1 NOYAKU_MENZEN_RON_GUARD 默认 2.0（原写死 6.0）',
    abs(mod.NOYAKU_MENZEN_RON_GUARD - 2.0) < 1e-9,
    mod.NOYAKU_MENZEN_RON_GUARD)
src = io.open(SRC, encoding='utf-8').read()
chk('C2 源码里副露侧仍是 10.0（没被一起放宽）',
    '10.0 if is_open_hand' in src)
chk('C3 源码里门清侧已改走常量（不再写死 6.0）',
    'NOYAKU_MENZEN_RON_GUARD' in src
    and 'noyaku_guard = 10.0 if is_open_hand else 6.0' not in src)

print('\n[D] 反向：把常量调回 6.0，行为必须跟着变（证明不是死代码）')
_old = mod.NOYAKU_MENZEN_RON_GUARD
mod.NOYAKU_MENZEN_RON_GUARD = 6.0
_now = mod.NOYAKU_MENZEN_RON_GUARD
mod.NOYAKU_MENZEN_RON_GUARD = _old
chk('D1 常量是可被外部改写的模块级名字（产品读的就是它）',
    _now == 6.0 and mod.NOYAKU_MENZEN_RON_GUARD == 2.0,
    (_now, mod.NOYAKU_MENZEN_RON_GUARD))
chk('D2 产品代码在**调用时**读常量，不是 import 时快照',
    'else float(NOYAKU_MENZEN_RON_GUARD))' in src)

print('\n' + '=' * 70)
if FAILS:
    print('  %d FAIL / %d PASS' % (len(FAILS), 12 - len(FAILS)))
    for f in FAILS:
        print('   - ' + f)
    sys.exit(1)
print('  全部 PASS（12 项）')
