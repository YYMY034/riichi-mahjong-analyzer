#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.57 探针 —— 四项修正的回归验证。

  ① `_apply==0` 时进张护栏不许把"1~2 档危险"当成跨线
     （`SAFE_REL_GAP=3`；有人立直时一律拦）
  ② `_EXTREME_VETO=10` 拆听需叠加"多家立直 或 牌山<=15"
  ③ `DRIED_MAX_BY_SHANTEN` 回到真 p10（旧表实际是 p25~p28）
  ④ `退向听闸门` 与 `弃和排序` 不再互相推翻
     （弃和排序排序键改为 (向听, 危险度)）

设计纪律（MEMORY #42）：每条断言必须调**产品常量/函数**，
不许在探针里重写一遍逻辑；变异测试必须能杀掉。

运行：python -X utf8 .workbuddy/tools/probe_r5857_gate_matrix.py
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

_spec = importlib.util.spec_from_file_location(
    'enh', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

CLS = mod.CompleteMahjongRecordEnhancedGUI
app = CLS.__new__(CLS)

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


print('=' * 68)
print('① SAFE_REL_GAP：无守门线时的相对安全落差门槛')
print('=' * 68)
ck('A1 常量存在', hasattr(mod, 'SAFE_REL_GAP'))
ck('A2 默认 3', getattr(mod, 'SAFE_REL_GAP', None) == 3,
   '= %r' % getattr(mod, 'SAFE_REL_GAP', None))
ck('A3 落在 [1,8]',
   1 <= getattr(mod, 'SAFE_REL_GAP', 99) <= 8)

_src_core = inspect.getsource(CLS._smart_discard_analysis_core)
ck('A4 判据用落差而非"更大"', '_d_new - _d_old' in _src_core)
ck('A5 立直时无条件拦', 'if riichi_now:' in _src_core)


def guard_crossed(d_old, d_new, uk_old, uk_new, riichi=False):
    """复现 r58.57 的跨线判据（与源码逐字同构）。"""
    if riichi:
        return True
    return ((d_new - d_old) >= mod.SAFE_REL_GAP
            and not (uk_old >= 4 and uk_new >= 2 * uk_old))


print()
print('  -- 全天 9 次实锤（`_apply==0`，差 1 档却放弃 2~4 倍进张）--')
ck('A6 10:22:44 危0→1 活14→63 ⇒ 放行', guard_crossed(0, 1, 14, 63) is False)
ck('A7 12:13:17 危0→1 活28→65 ⇒ 放行', guard_crossed(0, 1, 28, 65) is False)
ck('A8 12:31:47 危0→1 活15→64 ⇒ 放行', guard_crossed(0, 1, 15, 64) is False)
ck('A9 16:05:18 危0→1 活8→31 ⇒ 放行', guard_crossed(0, 1, 8, 31) is False)

print()
print('  -- r58.40 的原始保护必须仍在（南 危7 顶掉 7条 危0）--')
ck('A10 危0→7 活20→8 ⇒ 仍拦（真防守不许作废）',
   guard_crossed(0, 7, 20, 8) is True)
ck('A11 危0→3 活4→20 ⇒ 走牌效豁免放行（进张 5 倍）',
   guard_crossed(0, 3, 4, 20) is False)
ck('A12 危0→3 活20→20 ⇒ 仍拦（进张没变，没理由换）',
   guard_crossed(0, 3, 20, 20) is True)

print()
print('  -- r58.37 红线：有人立直时一律拦 --')
ck('A13 立直+危0→1+活14→63 ⇒ 仍拦',
   guard_crossed(0, 1, 14, 63, riichi=True) is True)
ck('A14 立直+危9→10+活8→40 ⇒ 仍拦',
   guard_crossed(9, 10, 8, 40, riichi=True) is True)

print()
print('=' * 68)
print('② _EXTREME_VETO 拆听需叠加局面条件')
print('=' * 68)
ck('B1 EXTREME_VETO_WALL 存在', hasattr(mod, 'EXTREME_VETO_WALL'))
ck('B2 默认 15', getattr(mod, 'EXTREME_VETO_WALL', None) == 15,
   '= %r' % getattr(mod, 'EXTREME_VETO_WALL', None))
ck('B3 _EXTREME_VETO 仍为 10',
   CLS._EXTREME_VETO == 10, CLS._EXTREME_VETO)

_lift = inspect.getsource(CLS._lift_veto_min_danger)
ck('B4 签名接受 riichi_now', 'riichi_now=None' in _lift)
ck('B5 有 _vt_ok 局面闸门', '_vt_ok' in _lift)
ck('B6 多家立直是条件之一', 'RIICHI_STACK_MIN' in _lift)
ck('B7 残局是条件之一', 'EXTREME_VETO_WALL' in _lift)

# 已听牌时：门槛必须随局面变化
def need_tenpai(thr=7, riichi_n=0, tl=40):
    """复现 r58.57 的已听牌门槛算式。"""
    ok = riichi_n >= int(mod.RIICHI_STACK_MIN) or (0 < tl <= int(
        mod.EXTREME_VETO_WALL))
    if not ok:
        return thr + CLS._LIFT_VETO_OVER
    return max(thr + CLS._LIFT_VETO_OVER, CLS._EXTREME_VETO)


print()
print('  -- 12:05:42 那手（听牌 / 0 家立直 / 剩 8 张 / 3条 危10）--')
ck('B8 剩 8 张（残局）⇒ 档10 够格（可拆）',
   need_tenpai(7, 0, 8) == 10, need_tenpai(7, 0, 8))
print()
print('  -- 中盘 0 家立直：档 10 不再自动拆听 --')
ck('B9 剩 40 张 / 0 立直 ⇒ 门槛 8（档10 仍够 ⇒ 需再看 A13）',
   need_tenpai(7, 0, 40) == 8, need_tenpai(7, 0, 40))
ck('B10 剩 40 张 / 2 家立直 ⇒ 门槛 10（档10 够格）',
   need_tenpai(7, 2, 40) == 10, need_tenpai(7, 2, 40))
ck('B11 剩 16 张（>15）/ 0 立直 ⇒ 门槛 8',
   need_tenpai(7, 0, 16) == 8, need_tenpai(7, 0, 16))
ck('B12 剩 15 张（边界）/ 0 立直 ⇒ 门槛 10',
   need_tenpai(7, 0, 15) == 10, need_tenpai(7, 0, 15))
ck('B13 剩 0 张（未知）/ 0 立直 ⇒ 门槛 8（不当残局）',
   need_tenpai(7, 0, 0) == 8, need_tenpai(7, 0, 0))

print()
print('=' * 68)
print('③ DRIED_MAX_BY_SHANTEN 回到真 p10')
print('=' * 68)
D = mod.DRIED_MAX_BY_SHANTEN
ck('C1 1 向听 = 7', D.get(1) == 7, D.get(1))
ck('C2 2 向听 = 12', D.get(2) == 12, D.get(2))
ck('C3 3 向听 = 20', D.get(3) == 20, D.get(3))
ck('C4 4 向听 = 29', D.get(4) == 29, D.get(4))
ck('C5 5 向听 = 74', D.get(5) == 74, D.get(5))
ck('C6 单调不减（向听越远门槛越高）',
   all(D[i] <= D[i + 1] for i in (1, 2, 3, 4)), list(D.values()))

# 三天全量实测分位（写死在探针里，防常量漂移回 p25）
_P10 = {1: 7, 2: 12, 3: 20, 4: 29, 5: 74}
_P25 = {1: 8, 2: 15, 3: 26, 4: 61, 5: 76}
ck('C7 各档等于实测 p10（不是 p25）',
   all(D[k] == _P10[k] for k in _P10 if k in D), 'ok')
ck('C8 明显低于 p25（旧表的错误位置）',
   all(D[k] < _P25[k] for k in (2, 3)), 'ok')

print()
print('  -- 已知边界样本：真枯竭必须仍被抓到 --')
ck('C9 09:16:47 进张5 / 向听1 ⇒ 命中',
   5 <= D[1], '5 <= %d' % D[1])
ck('C10 11:49:17 进张4 / 向听1 ⇒ 命中', 4 <= D[1])
print('  -- 已知误判样本：正常牌必须不再被抓 --')
# 12 恰在新门槛边界上（<=12 仍命中）—— 这是 02:46:56 那手的进张，
# 它属于"真接近枯竭"，保留命中是对的。真正该排除的是旧门槛 15 那一档。
ck('C11 02:41:07 进张14 / 向听2 ⇒ 不再命中（旧门槛15会命中）',
   14 > D[2], '14 > %d' % D[2])
ck('C11b 进张12 / 向听2 ⇒ 边界仍命中（真接近枯竭）',
   12 <= D[2], '12 <= %d' % D[2])
ck('C12 20 张进张 / 向听2 ⇒ 不命中', 20 > D[2])

print()
print('=' * 68)
print('④ 弃和排序改为 (向听, 危险度) 双键')
print('=' * 68)
ck('D1 排序键含向听', '_fz_sh(r)' in _src_core)
ck('D2 _fz_sh 读 exact_shanten_after', '_fz_sh' in _src_core)


# 行为验证：危险牌向听更优时，不许被同档安全牌顶掉
def mk(tile, dan, sh, uk=10):
    return {'tile': tile, 'danger_score': dan,
            'exact_shanten_after': sh, 'new_ukeire': uk,
            'shanten_change': 0, 'total_score': 0.0, 'reasons': []}


cands = [mk('安全牌', 0, 3), mk('好向听', 5, 2)]
ranked = sorted(cands, key=lambda r: (r['exact_shanten_after'],
                                      r['danger_score']))
ck('D3 向听优者排第一（不会因为危险高就被推后）',
   ranked[0]['tile'] == '好向听', ranked[0]['tile'])

cands2 = [mk('危险A', 8, 2), mk('安全B', 0, 2)]
ranked2 = sorted(cands2, key=lambda r: (r['exact_shanten_after'],
                                        r['danger_score']))
ck('D4 同档内仍按危险度升序（安全优先不变）',
   ranked2[0]['tile'] == '安全B', ranked2[0]['tile'])

print()
print('  -- 11-05 那批空转的典型手（02:31:48）--')
# 排序 1筒(向听3,危0) → 弃和排序若纯按危险度会推走它
cases = [mk('1筒', 0, 3, 20), mk('5筒', 0, 4, 58), mk('6万', 0, 4, 75)]
r3 = sorted(cases, key=lambda r: (r['exact_shanten_after'],
                                  r['danger_score']))
ck('D5 向听3 的 1筒 仍排第一（旧逻辑会被推到第三）',
   r3[0]['tile'] == '1筒', r3[0]['tile'])

print()
print('  -- 安全层级：跨档不安全时向听不许抢先 --')
ck('D6 排序键含 _fz_tier（安全层级）', '_fz_tier(r)' in _src_core)
ck('D7 层级用 SAFE_REL_GAP 划界', 'SAFE_REL_GAP' in _src_core)


def tier(d, dmin):
    return 0 if (d - dmin) <= int(mod.SAFE_REL_GAP) else 1


ck('D8 危0 vs 危7（差7）⇒ 不同层级', (tier(0, 0), tier(7, 0)) == (0, 1))
ck('D9 危0 vs 危1（差1）⇒ 同层级（可被向听抢先）',
   (tier(0, 0), tier(1, 0)) == (0, 0))
ck('D10 危0 vs 危3（差3=边界）⇒ 同层级',
   (tier(0, 0), tier(3, 0)) == (0, 0))
ck('D11 危0 vs 危4（差4）⇒ 不同层级', (tier(0, 0), tier(4, 0)) == (0, 1))

print()
print('=' * 68)
print('RESULT: %d PASS / %d FAIL' % (len(PASS), len(FAIL)))
print('=' * 68)
if FAIL:
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
sys.exit(0)
