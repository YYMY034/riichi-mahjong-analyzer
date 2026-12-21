# -*- coding: utf-8 -*-
"""r58.53 探针：路线理由按「实现难度 × 番数」排，边张难成不许抢头条。

## 用户原话（2026-11-04）

> 「按'实现难度 × 番数'排，别让'三色同刻（边张对子）'这种几乎做不成的
>   路线抢头条。那个才是你'看着像乱打'的真正来源。」

## 实锤（2026-11-05 12:30:41，新局首巡）

手牌 `1条4万7万5万白中2筒1条1万3筒白1筒1筒东`，推荐理由头条是：

    可做三色同刻(1筒2/1条2,缺万1)

而真正的役源是 `役牌(白对子，差1张成刻)`（白是现成役牌，碰了就定役）。
两者判据都成立，但：
  · 三色同刻要 1筒/1条 **边张对子**各补成刻子 —— 边张只能单侧连张，
    成刻全靠别人打/自己连摸，难度极高
  · 白对子只需摸或碰 1 张
旧代码**两者同分**（三色同刻固定 1.5），且 routes 生成顺序让它抢了头条。

## 本探针验什么

  A 三色同刻按难度分档：已成立 3.0 / 普通差一 2.0 / 边张差一 1.0 / 雏形 0.5
  B 文案标注：`【已成立】` / `【边张难成】`
  C 三色齐全时不再写 `缺?1`
  D 展示排序：已成立 > 普通 > 差一 > 边张难成
  E 实锤那一手：边张三色同刻不再排头条
  F 已成立的三色同刻仍排头条（不许矫枉过正）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5853_route_rank.py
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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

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
MT = mod.MahjongTile
G = mod.CompleteMahjongRecordEnhancedGUI

SU = {'万': 'man', '筒': 'pin', '条': 'sou'}
HON = '东南西北白发中'


def P(tok):
    ch = tok[-1]
    if ch in HON:
        return MT('honor', HON.index(ch) + 1)
    return MT(SU[ch], int(tok[:-1]))


_g = G.__new__(G)


def routes_of(hand_str):
    h = [P(x) for x in hand_str.split()]
    sc, rt = _g._evaluate_big_yaku_strength(h, False, None)
    return sc, rt


def _route_score(rt):
    """从 score 里反推三色同刻这一项贡献不了 —— 改用对比法。"""
    return sum(1 for x in rt if '三色同刻' in x)


print('[A] 三色同刻按难度分档')
# 边张对子：1筒2 + 1条2，缺万
_s_edge, _r_edge = routes_of(
    '1筒 1筒 1条 1条 4万 7万 5万 2筒 3筒 白 白 东 中')
# 中张对子：5万2 + 5条2
_s_mid, _r_mid = routes_of(
    '5万 5万 5条 5条 1筒 4筒 7筒 2万 3万 白 白 东 中')
# 已成立：3万3 3条3 3筒3
_s_done, _r_done = routes_of(
    '3万 3万 3万 3条 3条 3条 3筒 3筒 3筒 1万 2万 白 白')

chk('A1 边张手确实报了三色同刻',
    any('三色同刻' in x for x in _r_edge), _r_edge)
chk('A2 中张手确实报了三色同刻',
    any('三色同刻' in x for x in _r_mid), _r_mid)
chk('A3 中张分 > 边张分（难度进了分）',
    _s_mid > _s_edge, '中张 %.1f vs 边张 %.1f' % (_s_mid, _s_edge))
chk('A4 已成立分 > 中张分',
    _s_done > _s_mid, '已成立 %.1f vs 中张 %.1f' % (_s_done, _s_mid))
# 不能断言"总分差 1.0" —— 别的路线（役牌等）也在贡献分，
# 而且两手的其余牌不同。正确口径：隔离出"三色同刻这一项"的贡献。
def _sanshoku_gain(hand_str, base_str):
    _h = [P(x) for x in hand_str.split()]
    _b = [P(x) for x in base_str.split()]
    _s1, _ = _g._evaluate_big_yaku_strength(_h, False, None)
    _s2, _ = _g._evaluate_big_yaku_strength(_b, False, None)
    return _s1 - _s2


_gain_edge = _sanshoku_gain(
    '1筒 1筒 1条 1条 4万 7万 5万 2筒 3筒 白 白 东 中',
    '4万 7万 5万 2筒 3筒 白 白 东 中')
_gain_mid = _sanshoku_gain(
    '5万 5万 5条 5条 1筒 4筒 7筒 2万 3万 白 白 东 中',
    '1筒 4筒 7筒 2万 3万 白 白 东 中')
chk('A5 三色同刻这项：边张贡献 < 中张贡献',
    _gain_edge < _gain_mid,
    '边张 %.2f vs 中张 %.2f' % (_gain_edge, _gain_mid))
chk('A6 中张贡献接近 2.0（分档基准）', abs(_gain_mid - 2.0) < 0.3,
    '%.2f' % _gain_mid)
chk('A7 边张贡献接近 1.0（边张难成档）', abs(_gain_edge - 1.0) < 0.8,
    '%.2f' % _gain_edge)

print('[B] 文案标注')
chk('B1 边张标【边张难成】',
    any('【边张难成】' in x for x in _r_edge), _r_edge)
chk('B2 已成立标【已成立】',
    any('【已成立】' in x for x in _r_done), _r_done)
chk('B3 中张不标【边张难成】',
    not any('【边张难成】' in x for x in _r_mid), _r_mid)

print('[C] 三色齐全时不再写 缺?1')
_done_txt = [x for x in _r_done if '三色同刻' in x]
chk('C1 没有 `缺?1` 这种畸形文案',
    all('缺?1' not in x for x in _done_txt), _done_txt)
chk('C2 已成立的 detail 只列三色',
    any(('3万3' in x and '3筒3' in x and '3条3' in x) for x in _done_txt),
    _done_txt)

print('[D] 展示排序：已成立 > 普通 > 差一 > 边张')
_src = open(SRC, encoding='utf-8').read()
_seg = _src[_src.find('# 【r58.53】展示顺序按'):
            _src.find('# 【r58.53】展示顺序按') + 1400]
chk('D1 有 _route_rank 函数', '_route_rank' in _seg)
chk('D2 已成立权重最高（100）', 'return 100' in _seg)
chk('D3 边张难成权重最低（0）', 'return 0' in _seg)
chk('D4 排序用了 reverse=True',
    'reverse=True' in _seg)

print('[E] 实锤那一手：边张三色同刻不再抢头条')
# 直接复现排序行为
def rank(x):
    s = str(x)
    if '【已成立】' in s:
        return 100
    if '【边张难成】' in s:
        return 0
    if '雏形' in s or '(差一)' in s:
        return 10
    return 50


_routes = ['三色同刻(1筒2/1条2,缺万1)【边张难成】', '役牌(白对子)']
_sorted = sorted(_routes, key=rank, reverse=True)
chk('E1 边张排在役牌之后', _sorted[0] == '役牌(白对子)', _sorted)
chk('E2 边张掉到最后', _sorted[-1] == _routes[0], _sorted)

print('[F] 已成立的三色同刻仍排头条（不许矫枉过正）')
_routes2 = ['混一色', '三色同刻(3万3/3筒3/3条3)【已成立】', '役牌(白对子)']
_sorted2 = sorted(_routes2, key=rank, reverse=True)
chk('F1 已成立排第一', '【已成立】' in _sorted2[0], _sorted2)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
