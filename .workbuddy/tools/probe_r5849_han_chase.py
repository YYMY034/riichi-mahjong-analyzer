# -*- coding: utf-8 -*-
"""r58.49 探针：按分差算"要几番"，落后时不许拆大番路线。

## 用户原话（2026-11-04）

> 「就是没能根据点数实时调整要胡的番数，比如落后很多又是东4局了，
>   你胡个小番追不到第二去的啊，有时候可以是做3色同顺的为什么非要拆掉啊」

## 现状缺口（实测）

  · 追分判据全是**固定点数**：`_is_behind_chi = (rank>=3 or gap1>=10000
    or gapL>=15000)`、`KINGDOM_AL_CHASE_GAP=10000` —— 只回答"要不要搏"，
    **不回答"必须做到几番"**，也不影响"做什么牌"。
  · 全量日志 11-01~04：`拆结构` 出现 **553** 次，`保持大番路线` 只有 **36** 次
    ⇒ **15:1**，程序极度倾向拆牌。平坦局面这样没错，但"差 8 番才追得上"
    还按速度打 = 主动放弃。

## 本探针验什么

  A `han_needed_for_gap` 点数→番数换算（含亲家 1.5 倍、已番抵扣）
  B `_get_field_status` 输出 han_need / chase_mode / al_chase
  C 东4局落后 ⇒ al_chase=True；东2局同分差 ⇒ al_chase=False（非末局）
  D 领先/同分 ⇒ chase_mode=False（不许无差别触发）
  E 追分时 `_value_term` 被放大（源码断言 + 行为：理由里出现"需 N 番"）
  F 开关关掉 ⇒ 一切照旧
  G 只放大"打点方向"，不碰向听/进张/危险度

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5849_han_chase.py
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
G = mod.CompleteMahjongRecordEnhancedGUI


class _V(object):
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v


def field(scores, ju=0, chang=0, dealer=False):
    g = G.__new__(G)
    g.game_scores = list(scores)
    g.game_chang = chang
    g.game_ju = ju
    g.is_dealer_var = _V(dealer)
    g._get_my_abs_seat_num = lambda: 1
    return g._get_field_status()


print('[A] han_needed_for_gap：点数 → 番数')
_cases = [
    (1000, False, 1), (2000, False, 2), (3900, False, 3),
    (7700, False, 4), (8000, False, 5), (9600, False, 6),
    (12000, False, 6), (16000, False, 8), (24000, False, 11),
]
for gap, dealer, expect in _cases:
    got = mod.han_needed_for_gap(gap, dealer)[0]
    chk('A 差%5d⇒%d番' % (gap, expect), got == expect, '实得 %d' % got)
chk('A1 亲家比子家省番（差 5000：子 4 / 亲 3）',
    mod.han_needed_for_gap(5000, False)[0] == 4
    and mod.han_needed_for_gap(5000, True)[0] == 3)
chk('A2 已有 1 番可抵扣', mod.han_needed_for_gap(12000, False, 1) == (6, 5))
chk('A3 领先（gap<=0）⇒ 0 番', mod.han_needed_for_gap(-500)[0] == 0)
chk('A4 超过役满 ⇒ 上限 13', mod.han_needed_for_gap(999999)[0] == 13)

print('[B] _get_field_status 输出番数需求')
_f = field([25000, 12000, 25000, 25000], ju=3)
for _k in ('han_need', 'han_need_top', 'chase_mode', 'al_chase'):
    chk('B 字段 %s 存在' % _k, _k in _f)
chk('B1 我 12000、差上名 13000 ⇒ 需 8 番',
    _f['han_need'] == 8, '实得 %s' % _f['han_need'])
chk('B2 chase_mode=True', _f['chase_mode'] is True)

print('[C] all-last 判定')
_f2 = field([25000, 12000, 25000, 25000], ju=3)      # 东4局
chk('C1 东4局 + 落后 ⇒ al_chase=True', _f2['al_chase'] is True)
_f3 = field([25000, 12000, 25000, 25000], ju=1)      # 东2局
chk('C2 东2局 + 同样分差 ⇒ al_chase=False', _f3['al_chase'] is False)
chk('C3 但 chase_mode 仍为 True（追分不限于末局）',
    _f3['chase_mode'] is True)

print('[D] 领先 / 平分 ⇒ 不许无差别触发')
_f4 = field([20000, 30000, 20000, 25000], ju=3)      # 我(=idx1) 30000 是第 1
chk('D1 第 1 名 ⇒ chase_mode=False', _f4['chase_mode'] is False,
    'gap_above=%s' % _f4['gap_above'])
_f5 = field([25000, 25000, 25000, 25000], ju=3)
chk('D2 四家同分 ⇒ chase_mode=False', _f5['chase_mode'] is False)

print('[E] 追分时打点方向被放大')
src = open(SRC, encoding='utf-8').read()
_seg = src[src.find('# 【r58.49】落后需要高番'):
           src.find('# 【r58.49】落后需要高番') + 1600]
chk('E1 源码里有 chase_mode 分支', "_fs_now.get('chase_mode')" in _seg)
chk('E2 放大的是 _value_term', '_value_term *= _chase_mult' in _seg
    and '_chase_mult = float(HAN_CHASE_BOOST)' in _seg)
chk('E3 常量 HAN_CHASE_BOOST 存在（默认 2.0）',
    'HAN_CHASE_BOOST' in src and "ZSMJ_HAN_CHASE_BOOST" in src)
_reason_seg = src[src.find('# 【r58.49】追分局把'):
                  src.find('# 【r58.49】追分局把') + 900]
chk('E4 推荐理由里会写"需 N 番"', '需 %d 番才追得上' in _reason_seg)

print('[F] 开关关掉 ⇒ 照旧')
_old = mod.HAN_CHASE_ON
try:
    mod.HAN_CHASE_ON = False
    _f6 = field([25000, 12000, 25000, 25000], ju=3)
    chk('F1 chase_mode=False', _f6['chase_mode'] is False)
    chk('F2 han_need=0', _f6['han_need'] == 0)
finally:
    mod.HAN_CHASE_ON = _old

print('[G] 只放大打点方向，不碰别的项')
chk('G1 段内不出现 danger_score 赋值',
    'danger_score =' not in _seg)
chk('G2 段内不出现 shanten_change 赋值',
    'shanten_change =' not in _seg)
chk('G3 段内不出现 new_ukeire 赋值',
    'new_ukeire =' not in _seg)
chk('G4 取不到场况时静默（有 except）', 'except Exception' in _seg)


print('[H] 宝牌价值也随追分放大')
chk('H1 dora_value 乘了 _chase_mult',
    "'dora_value': dora_value * 6.0 * _chase_mult" in src)
chk('H2 dora_route 同样放大',
    "'dora_route': dora_route * 5.0 * _chase_mult" in src)
chk('H3 常态时 _chase_mult = 1.0（不改变原行为）',
    '_chase_mult = 1.0' in src)
_dseg = src[src.find('# 【r58.49】追分局宝牌价值放大'):
            src.find('# 【r58.49】追分局宝牌价值放大') + 900]
chk('H4 宝牌段有说明"唯一不花手数就能加番"',
    '唯一不花手数就能加番' in _dseg)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
