# -*- coding: utf-8 -*-
"""r58.94 探针：终盘(墙<=13)已听牌+无立直 ⇒ 退听只许换真安全牌(危<=2)。

## 实锤（auto_debug_20261120.log 22:04:23，东1，流局未听 -3,000）

  手牌 6 对 + 3筒 + 7条（七对子听 3筒，活 3），
  保向听组 7条(危9)/3筒(危10) 全危险，退听组最安全 危3（差 6 档 >= 5）
  ⇒ r58.16 旧口径直接拆听打 危5 ⇒ 流局 3 家听我 1 家不听，罚符 -3,000。
  保听只需打 危9：点炮期望 ~0.21xL vs 罚符 ~0.7x3000，保听明显占优。

## 层间耦合（为什么必须两处一起改）

  只拦 r58.16 分支 ⇒ Top1=7条(危9) ⇒ 末道硬闸 gap 9-3=6>=6、墙9<=15
  ⇒ 照样换到危3 拆听 —— 单点修复被下游中和。r58.68 的两个实锤
  （11:48:59 / 05:21:05）都是立直在场，本改动只豁免「无立直+已听牌」，
  对 r58.68 证据面零触碰。

## 用例

  P1  东1 复现：新口径 FINAL=7条(保听)+终盘保听让行；回滚 99 ⇒ 退听危3
  P2  真安全牌(危2)在场：两臂都退听（r58.16 原实锤 20:50:04 口径不回归）
  P3  1 家立直：两臂都退听（riichi OR 项，r58.37/r58.46 域不变；桩必须传
       绝对座位号，传方位名决策链不认）
  P4  1 向听(非听牌)：两臂都退听（base_shanten>=1 直通，无罚符 stake）
  P5  墙 25(未终盘)：硬闸照旧换安全牌（改动只限墙<=13）

## r58.96 之后的契约

  r58.96（无人立直 + 活听 ⇒ 任何层不许拆听）挂在更下游，本文件里
  「无人立直 + 活听」的拆听臂只有关掉 TENPAI_KEEP_NO_RIICHI 才看得到。
  每个场景先断言 r58.96 开着时的结果（保听），再关掉它复验 r58.94 原口径。

用法：ZSMJ_NO_LOCK=1 python -X utf8 .workbuddy/tools/probe_r5894_endgame_noten.py
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.chdir(ROOT)
os.environ.setdefault('ZSMJ_NO_LOCK', '1')

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import bb_sim2                                            # noqa: E402
mod = bb_sim2.load_mod(None)
app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app
POS = ('east', 'south', 'west', 'north')
MT = mod.MahjongTile


def T(s, v):
    return MT(s, v)


DANG = {}
_orig_danger = mod.CompleteMahjongRecordEnhancedGUI._danger_of_result
mod.CompleteMahjongRecordEnhancedGUI._danger_of_result = staticmethod(
    lambda r, rn: DANG.get((r.get('tile').suit, r.get('tile').value), 1))
_diag = []


mod.auto_diag = lambda m, tag='AUTO': _diag.append((tag, str(m)))


def fresh(riichi=(), wall=9):
    for p in POS:
        GUI.public_discards[p] = []
        GUI.player_melds[p] = []
    GUI.riichi_players = set(riichi)
    assert not riichi or GUI._opp_riichi_pos_set() == {'west'}
    GUI.current_dora_indicators = []
    GUI.tiles_left = wall
    GUI._last_candidates = []
    _diag[:] = []
    return GUI.turn_manager.get_my_position()


def run(hand):
    my = GUI.turn_manager.get_my_position()
    GUI.player_hands[my] = list(hand)
    GUI._analysis_hand_snapshot = tuple(
        sorted((t.suit, t.value) for t in hand))
    GUI._last_candidates = []
    GUI._smart_discard_analysis_core()
    cands = getattr(GUI, '_last_candidates', None) or []
    by = {}
    for c in cands:
        t = c.get('tile')
        if t is not None:
            by[(t.suit, t.value)] = c
    top = cands[0]['tile'] if cands else None
    return by, top, [m for _, m in _diag]


def set_safe_max(v):
    mod.ENDGAME_DROP_TENPAI_SAFE_MAX = v


def set_keep(v):
    mod.TENPAI_KEEP_NO_RIICHI = bool(v)


set_keep(True)


def diag_any(msgs, key):
    return any(key in m for m in msgs)


HAND_D1 = [T('man', 1), T('man', 1), T('man', 6), T('man', 6),
           T('man', 7), T('man', 7), T('pin', 2), T('pin', 2),
           T('pin', 4), T('pin', 4), T('pin', 5), T('pin', 5),
           T('pin', 3), T('sou', 7)]
DANG_D1 = {('sou', 7): 9, ('pin', 3): 10, ('pin', 4): 5,
           ('pin', 2): 3, ('pin', 5): 3,
           ('man', 1): 3, ('man', 6): 3, ('man', 7): 3}

print('=' * 72)
print('[S] 源码结构')
print('=' * 72)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read()
chk('S1 常量默认 2', "ZSMJ_ENDGAME_DROP_TENPAI_SAFE_MAX', '2'" in src)
chk('S2 _ed_hit 含真安全线 OR 立直 OR 非听牌',
    'or int(_n_riichi_now or 0) >= 1' in src
    and 'or int(base_shanten or 0) >= 1' in src)
chk('S3 硬闸让行块存在', '末道硬闸让行' in src and "_trace_mark('终盘保听')" in src)
chk('S4 r58.16 原文案未动', '退向听换安全牌' in src)

print('=' * 72)
print('[P1] 东1 复现（22:04:23）')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
fresh()
by, top, msgs = run(HAND_D1)
chk('P1-前提 7条/3筒 保听(Δ向听<=0)',
    (by.get(('sou', 7), {}).get('shanten_change', 9) <= 0)
    and (by.get(('pin', 3), {}).get('shanten_change', 9) <= 0),
    {k: v.get('shanten_change') for k, v in by.items()})
chk('P1-前提 4筒 退听(Δ向听>=1)',
    by.get(('pin', 4), {}).get('shanten_change', -1) >= 1)
chk('P1-新 FINAL=保听牌(7条/3筒)', top is not None
    and (top.suit, top.value) in {('sou', 7), ('pin', 3)}, str(top))
chk('P1-新 有硬闸让行', diag_any(msgs, '末道硬闸让行'))
chk('P1-新 有罚符账注记', diag_any(msgs, '流局罚符账保听'))
chk('P1-新 无旧退听文案', not diag_any(msgs, '退向听换安全牌'))
set_safe_max(99)
set_keep(False)
fresh()
by9, top9, msgs9 = run(HAND_D1)
set_keep(True)
set_safe_max(2)
chk('P1-回滚 FINAL=退听牌(危3)',
    top9 is not None and (top9.suit, top9.value) in
    {('pin', 2), ('pin', 5), ('man', 1), ('man', 6), ('man', 7)}, str(top9))
chk('P1-回滚 有旧退听文案', diag_any(msgs9, '退向听换安全牌'))

print('=' * 72)
print('[P2] 真安全牌在场 ⇒ 两臂都退听（r58.16 原口径）')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
DANG[('man', 7)] = 2
fresh()
by2, top2, msgs2 = run(HAND_D1)
chk('P2-r58.96开 FINAL=保听牌（真安全牌也不换）', top2 is not None
    and (top2.suit, top2.value) in {('sou', 7), ('pin', 3)}, str(top2))
chk('P2-r58.96开 有活听不弃留痕', diag_any(msgs2, '活听不弃'))
set_keep(False)
fresh()
by2, top2, msgs2 = run(HAND_D1)
chk('P2-新 FINAL=退听牌(Δ向听>=1)', top2 is not None
    and by2.get((top2.suit, top2.value), {}).get('shanten_change', 0) >= 1,
    str(top2))
chk('P2-新 退听文案在', diag_any(msgs2, '退向听换安全牌'))
set_safe_max(99)
fresh()
by2o, top2o, msgs2o = run(HAND_D1)
set_safe_max(2)
set_keep(True)
chk('P2-回滚 同一张', top2o is not None and top2 is not None
    and (top2o.suit, top2o.value) == (top2.suit, top2.value), str(top2o))

print('=' * 72)
print('[P3] 1 家立直 ⇒ 两臂都退听（立直域不变）')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
fresh(riichi=(2,))
by3, top3, msgs3 = run(HAND_D1)
chk('P3-新 FINAL=退听牌(Δ向听>=1)', top3 is not None
    and by3.get((top3.suit, top3.value), {}).get('shanten_change', 0) >= 1,
    str(top3))
chk('P3-新 退听文案在', diag_any(msgs3, '退向听换安全牌'))
chk('P3-新 无硬闸让行', not diag_any(msgs3, '末道硬闸让行'))
chk('P3-新 无活听不弃（立直域归守门链）', not diag_any(msgs3, '活听不弃'))
set_safe_max(99)
fresh(riichi=(2,))
by3o, top3o, msgs3o = run(HAND_D1)
set_safe_max(2)
chk('P3-回滚 同一张', top3o is not None
    and (top3o.suit, top3o.value) == (top3.suit, top3.value), str(top3o))

print('=' * 72)
print('[P4] 1 向听（非听牌）⇒ 两臂都退听（无罚符 stake，不改）')
print('=' * 72)
HAND_1AWAY = [T('man', 1), T('man', 1), T('man', 6), T('man', 6),
              T('man', 7), T('man', 7), T('pin', 2), T('pin', 2),
              T('pin', 5), T('pin', 5), T('pin', 3), T('sou', 7),
              T('pin', 8), T('man', 9)]
DANG.clear()
DANG.update({('sou', 7): 10, ('pin', 3): 9, ('pin', 8): 9, ('man', 9): 9,
             ('pin', 2): 4, ('pin', 5): 4,
             ('man', 1): 4, ('man', 6): 4, ('man', 7): 4})
fresh()
by4, top4, msgs4 = run(HAND_1AWAY)
chk('P4-前提 单张保听/对子退听',
    (by4.get(('sou', 7), {}).get('shanten_change', 9) <= 0)
    and (by4.get(('pin', 2), {}).get('shanten_change', -1) >= 1),
    {k: v.get('shanten_change') for k, v in by4.items()})
chk('P4-新 FINAL=退听牌(Δ向听>=1)', top4 is not None
    and by4.get((top4.suit, top4.value), {}).get('shanten_change', 0) >= 1,
    str(top4))
set_safe_max(99)
fresh()
by4o, top4o, msgs4o = run(HAND_1AWAY)
set_safe_max(2)
chk('P4-回滚 同一张', top4o is not None and top4 is not None
    and (top4o.suit, top4o.value) == (top4.suit, top4.value), str(top4o))

print('=' * 72)
print('[P5] 墙 25（未终盘）⇒ 硬闸照旧换安全牌（改动只限墙<=13）')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
fresh(wall=25)
by5, top5, msgs5 = run(HAND_D1)
chk('P5-r58.96开 FINAL=保听牌', top5 is not None
    and (top5.suit, top5.value) in {('sou', 7), ('pin', 3)}, str(top5))
chk('P5-r58.96开 有活听不弃留痕', diag_any(msgs5, '活听不弃'))
set_keep(False)
fresh(wall=25)
by5, top5, msgs5 = run(HAND_D1)
set_keep(True)
chk('P5-新 FINAL=安全牌(危3)', top5 is not None
    and (top5.suit, top5.value) in
    {('pin', 2), ('pin', 5), ('man', 1), ('man', 6), ('man', 7)}, str(top5))
chk('P5-新 无硬闸让行', not diag_any(msgs5, '末道硬闸让行'))

mod.CompleteMahjongRecordEnhancedGUI._danger_of_result = _orig_danger

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
