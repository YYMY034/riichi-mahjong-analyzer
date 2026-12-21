# -*- coding: utf-8 -*-
"""r58.96 探针：无人立直 + 活听 ⇒ 任何层都不许为安全牌拆听（终审层）。

用例
  S   源码结构（常量默认开 / 位置在 EV 终审之后、[FINAL] 之前 / 闸门含立直·弃和·自立直）
  T1  封闭七对听牌、保听牌危9/10、安全牌危3、墙25、无人立直 ⇒ 新臂保听，回滚臂拆听
  T2  12-04 05:27:04 复现（副露3 手 8万9万 西西 北，保听牌 北 危9）⇒ 新臂打北听7万
  T3  保听后待牌全在自家牌河（全振听）⇒ 不触发
  T4  副露无役听牌 ⇒ 不触发
  T5  对手立直 ⇒ 不触发（两臂同牌）
  T6  Top1 本来就保听 ⇒ 不触发
  T7  墙1 ⇒ 仍保听（流局罚符账）
  T8  r58.83 同时打开(MAX=6) ⇒ 仍保听，不崩
  T9  待牌活张为 0 ⇒ 不触发
  T10 门清无役听牌（可立直）⇒ 保听
  T11 我立直中 ⇒ 不触发
  T12 端到端：[FINAL] 文案与 reasons 落在保听牌上
  T13 末局首位且领先 <12000 ⇒ 让行（守位交给守门链）
  T14 末局首位且领先 >=12000 ⇒ 仍保听
  T15 非末局首位 ⇒ 仍保听
  T16 末局非首位 ⇒ 仍保听

用法：ZSMJ_NO_LOCK=1 python -X utf8 .workbuddy/tools/probe_r5896_live_tenpai_keep.py
"""
import io
import os
import re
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


def fresh(riichi=(), wall=25):
    for p in POS:
        GUI.public_discards[p] = []
        GUI.player_melds[p] = []
    GUI.riichi_players = set(riichi)
    GUI.current_dora_indicators = []
    GUI.tiles_left = wall
    GUI.game_scores = []
    GUI.game_chang = 0
    GUI.game_ju = 0
    GUI._last_candidates = []
    _diag[:] = []
    return GUI.turn_manager.get_my_position()


def run(hand, melds=None):
    my = GUI.turn_manager.get_my_position()
    GUI.player_hands[my] = list(hand)
    if melds is not None:
        GUI.player_melds[my] = [dict(m) for m in melds]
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


def set_on(v):
    mod.TENPAI_KEEP_NO_RIICHI = bool(v)


def sh_of(by, t):
    c = by.get((t.suit, t.value), {})
    v = c.get('exact_shanten_after')
    if v is None:
        v = c.get('shanten_after')
    return int(v) if v is not None else None


def key(t):
    return (t.suit, t.value) if t is not None else None


def diag_any(msgs, s):
    return any(s in m for m in msgs)


HAND_D1 = [T('man', 1), T('man', 1), T('man', 6), T('man', 6),
           T('man', 7), T('man', 7), T('pin', 2), T('pin', 2),
           T('pin', 4), T('pin', 4), T('pin', 5), T('pin', 5),
           T('pin', 3), T('sou', 7)]
DANG_D1 = {('sou', 7): 9, ('pin', 3): 10, ('pin', 4): 3,
           ('pin', 2): 3, ('pin', 5): 3,
           ('man', 1): 3, ('man', 6): 3, ('man', 7): 3}
KEEP_D1 = {('sou', 7), ('pin', 3)}

MELDS_T2 = [dict(tiles=[T('honor', 7)] * 3, type='pon', is_ankan=False),
            dict(tiles=[T('pin', 2), T('pin', 3), T('pin', 4)], type='chi',
                 is_ankan=False),
            dict(tiles=[T('pin', 5), T('pin', 6), T('pin', 7)], type='chi',
                 is_ankan=False)]
HAND_T2 = [T('man', 8), T('man', 9), T('honor', 3), T('honor', 3),
           T('honor', 4)]
DANG_T2 = {('honor', 4): 9, ('man', 9): 2, ('man', 8): 2, ('honor', 3): 2}

MELDS_T4 = [dict(tiles=[T('pin', 2), T('pin', 3), T('pin', 4)], type='chi',
                 is_ankan=False),
            dict(tiles=[T('sou', 6), T('sou', 7), T('sou', 8)], type='chi',
                 is_ankan=False),
            dict(tiles=[T('man', 3), T('man', 4), T('man', 5)], type='chi',
                 is_ankan=False)]
HAND_T4 = [T('man', 1), T('man', 2), T('pin', 5), T('pin', 5), T('sou', 9)]
DANG_T4 = {('sou', 9): 9, ('man', 1): 2, ('man', 2): 2, ('pin', 5): 2}

HAND_T10 = [T('man', 1), T('man', 2), T('man', 3),
            T('man', 6), T('man', 7), T('man', 8),
            T('pin', 6), T('pin', 7), T('pin', 8),
            T('sou', 2), T('sou', 3), T('sou', 4),
            T('sou', 5), T('man', 9)]
DANG_T10 = {('man', 9): 9, ('sou', 5): 9, ('sou', 2): 9, ('man', 6): 9}

print('=' * 72)
print('[S] 源码结构')
print('=' * 72)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read()
_m_def = re.search(r"ZSMJ_TENPAI_KEEP_NO_RIICHI', '(\d)'", src)
chk('S1 常量存在', _m_def is not None, '默认=%s' % (_m_def.group(1) if _m_def else '?'))
_i_ev = src.index("'EV 终审：Top1")
_i_rule = src.index("'活听不弃：Top1")
_i_fin = src.index("'[FINAL] 最终出牌")
chk('S2 位置：EV 终审 < 活听不弃 < [FINAL]', _i_ev < _i_rule < _i_fin)
chk('S3 闸门含 无人立直/非弃和/非自立直/已听牌',
    'and not riichi_now and not fold_mode' in src
    and 'and not self._my_riichi_flag()' in src
    and 'and int(base_shanten or 0) == 0' in src)
chk('S4 判据方法存在且带副露锁组',
    'def _live_tenpai_keep_pick' in src
    and 'locked_groups=_lk or None' in src)
chk('S5 守位让行常量默认 12000',
    "ZSMJ_TENPAI_KEEP_TOP_LEAD', '12000'" in src
    and "_is_all_last_stage(_tk_fs.get('stage'))" in src)

print('=' * 72)
print('[T1] 封闭七对听牌 · 保听牌危9/10 · 无人立直 · 墙25')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
set_on(True)
fresh()
by1, top1, msgs1 = run(HAND_D1)
chk('T1-前提 保听牌 Δ向听<=0 / 其余 >=1',
    all(sh_of(by1, MT(*k)) <= 0 for k in KEEP_D1)
    and all(sh_of(by1, MT(*k)) >= 1 for k in DANG_D1 if k not in KEEP_D1),
    {k: sh_of(by1, MT(*k)) for k in DANG_D1})
chk('T1-新 FINAL=保听牌', key(top1) in KEEP_D1, str(top1))
chk('T1-新 有活听不弃留痕', diag_any(msgs1, '活听不弃'))
chk('T1-新 [FINAL] 落在保听牌',
    diag_any(msgs1, '[FINAL] 最终出牌 %s' % str(top1)))
chk('T1-新 reasons 带保活听',
    '无人立直保活听' in ' '.join(by1[key(top1)].get('reasons') or []))
set_on(False)
fresh()
by1o, top1o, msgs1o = run(HAND_D1)
set_on(True)
chk('T1-回滚 FINAL=拆听(Δ向听>=1)',
    top1o is not None and (sh_of(by1o, top1o) or 0) >= 1
    and not diag_any(msgs1o, '活听不弃'), str(top1o))

print('=' * 72)
print('[T17] 保听牌危9/10 + 对手听牌率100% ⇒ 让行（不拆安全牌）')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
DANG.update({('sou', 7): 9, ('pin', 3): 10})
_orig_rate = GUI._max_opponent_tenpai_rate
GUI._max_opponent_tenpai_rate = lambda: 100.0
set_on(True)
fresh()
by17, top17, msgs17 = run(HAND_D1)
GUI._max_opponent_tenpai_rate = _orig_rate
chk('T17-前提 保听牌危险度 > 7', all(DANG.get(k, 0) > 7 for k in KEEP_D1),
    {k: DANG.get(k) for k in KEEP_D1})
chk('T17-让行：FINAL 退向听（>=1）', top17 is not None
    and (sh_of(by17, top17) or 0) >= 1, str(top17))
chk('T17-有让行留痕', diag_any(msgs17, '活听不弃让行'))
chk('T17-无保听留痕', not diag_any(msgs17, '活听不弃：Top1'))

print('=' * 72)
print('[T18] 保听牌危9/10 + 对手听牌率20% ⇒ 仍保听（老行为）')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
GUI._max_opponent_tenpai_rate = lambda: 20.0
set_on(True)
fresh()
by18, top18, msgs18 = run(HAND_D1)
GUI._max_opponent_tenpai_rate = _orig_rate
chk('T18-仍保听', key(top18) in KEEP_D1, str(top18))
chk('T18-有保听留痕', diag_any(msgs18, '活听不弃'))
chk('T18-无让行留痕', not diag_any(msgs18, '活听不弃让行'))

print('=' * 72)
print('[T19] 保听牌危6 + 对手听牌率100% ⇒ 仍保听（只在危>7 才让行）')
print('=' * 72)
DANG.clear()
DANG.update({k: (6 if k in KEEP_D1 else v) for k, v in DANG_D1.items()})
GUI._max_opponent_tenpai_rate = lambda: 100.0
set_on(True)
fresh()
by19, top19, msgs19 = run(HAND_D1)
GUI._max_opponent_tenpai_rate = _orig_rate
chk('T19-仍保听', key(top19) in KEEP_D1, str(top19))
chk('T19-无让行留痕', not diag_any(msgs19, '活听不弃让行'))

print('=' * 72)
print('[D] r63.00 动态上限纯函数')
print('=' * 72)
_dm = mod.CompleteMahjongRecordEnhancedGUI._keep_tenpai_dmax
chk('D1 live3/han1/wall30 = 7.0', abs(_dm(3, 1, 30) - 7.0) < 1e-9, _dm(3, 1, 30))
chk('D2 live7/han1 = 9.0（活张宽）', abs(_dm(7, 1, 30) - 9.0) < 1e-9, _dm(7, 1, 30))
chk('D3 live11 封顶 +2 = 9.0', abs(_dm(11, 1, 30) - 9.0) < 1e-9, _dm(11, 1, 30))
chk('D4 live3/han3 = 8.5（大牌）', abs(_dm(3, 3, 30) - 8.5) < 1e-9, _dm(3, 3, 30))
chk('D5 live3/han2 = 7.75', abs(_dm(3, 2, 30) - 7.75) < 1e-9, _dm(3, 2, 30))
chk('D6 live7/han3 封顶 10.0', abs(_dm(7, 3, 30) - 10.0) < 1e-9, _dm(7, 3, 30))
chk('D7 live7/han1/wall10 = 8.0（终盘收紧）', abs(_dm(7, 1, 10) - 8.0) < 1e-9, _dm(7, 1, 10))
chk('D8 缺数据容错 = 7.0', abs(_dm(None, None, 0) - 7.0) < 1e-9, _dm(None, None, 0))
chk('D9 单调：活张多 >= 活张少', _dm(9, 1, 30) >= _dm(3, 1, 30))
chk('D10 单调：番高 >= 番低', _dm(3, 3, 30) >= _dm(3, 1, 30))
chk('D11 钳下界 3 / 上界 10', _dm(0, 0, 5) >= 3.0 and _dm(20, 8, 50) <= 10.0)
_old_dyn = mod.TENPAI_KEEP_DYN
try:
    mod.TENPAI_KEEP_DYN = False
    chk('D12 动态关（env）⇒ 恒定 7.0',
        abs(_dm(7, 3, 30) - 7.0) < 1e-9 and abs(_dm(2, 1, 5) - 7.0) < 1e-9)
finally:
    mod.TENPAI_KEEP_DYN = _old_dyn

print('=' * 72)
print('[T2] 12-04 05:27:04 复现 · 副露3 · 打北听7万(役牌中)')
print('=' * 72)
DANG.clear()
DANG.update(DANG_T2)
fresh(wall=40)
by2, top2, msgs2 = run(HAND_T2, MELDS_T2)
chk('T2-前提 打北 打后听牌', sh_of(by2, T('honor', 4)) == 0,
    {str(k): sh_of(by2, MT(*k)) for k in DANG_T2})
chk('T2-新 FINAL=北', key(top2) == ('honor', 4), str(top2))
chk('T2-新 有活听不弃留痕', diag_any(msgs2, '活听不弃'))
set_on(False)
fresh(wall=40)
by2o, top2o, msgs2o = run(HAND_T2, MELDS_T2)
set_on(True)
chk('T2-回滚 FINAL≠北(拆听)',
    top2o is not None and key(top2o) != ('honor', 4), str(top2o))

print('=' * 72)
print('[T3] 保听后待牌全在自家牌河（全振听）⇒ 不触发')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
fresh()
GUI.public_discards[GUI.turn_manager.get_my_position()] = [
    T('pin', 3), T('sou', 7)]
by3, top3, msgs3 = run(HAND_D1)
chk('T3-新 FINAL=拆听', top3 is not None
    and (sh_of(by3, top3) or 0) >= 1, str(top3))
chk('T3-新 无活听不弃留痕', not diag_any(msgs3, '活听不弃'))

print('=' * 72)
print('[T4] 副露无役听牌 ⇒ 不触发')
print('=' * 72)
DANG.clear()
DANG.update(DANG_T4)
fresh(wall=30)
by4, top4, msgs4 = run(HAND_T4, MELDS_T4)
chk('T4-前提 打9条 打后听牌', sh_of(by4, T('sou', 9)) == 0,
    {str(k): sh_of(by4, MT(*k)) for k in DANG_T4})
chk('T4-新 FINAL=拆听', top4 is not None
    and (sh_of(by4, top4) or 0) >= 1, str(top4))
chk('T4-新 无活听不弃留痕', not diag_any(msgs4, '活听不弃'))

print('=' * 72)
print('[T5] 对手立直 ⇒ 不触发（两臂同牌）')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
fresh(riichi=(2,))
_opp5 = GUI._opp_riichi_pos_set()
by5, top5, msgs5 = run(HAND_D1)
set_on(False)
fresh(riichi=(2,))
by5o, top5o, msgs5o = run(HAND_D1)
set_on(True)
chk('T5-前提 决策链认出 1 家立直', _opp5 == {'west'}, str(_opp5))
chk('T5-新 无活听不弃留痕', not diag_any(msgs5, '活听不弃'))
chk('T5-两臂同牌', key(top5) == key(top5o), '%s / %s' % (top5, top5o))

print('=' * 72)
print('[T6] Top1 本来就保听 ⇒ 不触发')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
DANG[('sou', 7)] = 2
DANG[('pin', 3)] = 2
fresh()
by6, top6, msgs6 = run(HAND_D1)
set_on(False)
fresh()
by6o, top6o, msgs6o = run(HAND_D1)
set_on(True)
chk('T6-新 FINAL=保听牌', key(top6) in KEEP_D1, str(top6))
chk('T6-新 无活听不弃留痕', not diag_any(msgs6, '活听不弃'))
chk('T6-两臂同牌', key(top6) == key(top6o))

print('=' * 72)
print('[T7] 墙1 · 无人立直 ⇒ 仍保听')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
fresh(wall=1)
by7, top7, msgs7 = run(HAND_D1)
chk('T7-新 FINAL=保听牌', key(top7) in KEEP_D1, str(top7))
set_on(False)
fresh(wall=1)
by7o, top7o, msgs7o = run(HAND_D1)
set_on(True)
chk('T7-回滚 FINAL=拆听', top7o is not None
    and (sh_of(by7o, top7o) or 0) >= 1, str(top7o))

print('=' * 72)
print('[T8] r58.83 同时打开(MAX=6) ⇒ 仍保听')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
_rk = mod.REGRESS_KEEP_MAX
mod.REGRESS_KEEP_MAX = 6
fresh()
by8, top8, msgs8 = run(HAND_D1)
mod.REGRESS_KEEP_MAX = _rk
chk('T8-新 FINAL=保听牌', key(top8) in KEEP_D1, str(top8))
chk('T8-新 有活听不弃留痕', diag_any(msgs8, '活听不弃'))

print('=' * 72)
print('[T9] 待牌活张为 0 ⇒ 不触发')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
fresh()
others = [p for p in POS if p != GUI.turn_manager.get_my_position()]
for p in others[:3]:
    GUI.public_discards[p] = [T('pin', 3), T('sou', 7)]
by9, top9, msgs9 = run(HAND_D1)
chk('T9-新 无活听不弃留痕', not diag_any(msgs9, '活听不弃'), str(top9))

print('=' * 72)
print('[T10] 门清无役听牌（四种保听牌全危9）⇒ 保听')
print('=' * 72)
DANG.clear()
DANG.update(DANG_T10)
fresh(wall=30)
by10, top10, msgs10 = run(HAND_T10)
chk('T10-前提 14张', len(HAND_T10) == 14, len(HAND_T10))
chk('T10-前提 打9万/打5条/打2条/打6万 打后听牌',
    sh_of(by10, T('man', 9)) == 0 and sh_of(by10, T('sou', 5)) == 0
    and sh_of(by10, T('sou', 2)) == 0 and sh_of(by10, T('man', 6)) == 0,
    {str(k): sh_of(by10, MT(*k)) for k in DANG_T10})
chk('T10-新 FINAL 打后听牌', top10 is not None
    and sh_of(by10, top10) == 0, str(top10))
chk('T10-新 有活听不弃留痕', diag_any(msgs10, '活听不弃'))
set_on(False)
fresh(wall=30)
by10o, top10o, msgs10o = run(HAND_T10)
set_on(True)
chk('T10-回滚 FINAL=拆听', top10o is not None
    and (sh_of(by10o, top10o) or 0) >= 1, str(top10o))

print('=' * 72)
print('[T11] 我立直中 ⇒ 不触发')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
fresh()
_orig_rflag = GUI._my_riichi_flag
GUI._my_riichi_flag = lambda: True
by11, top11, msgs11 = run(HAND_D1)
GUI._my_riichi_flag = _orig_rflag
chk('T11-新 无活听不弃留痕', not diag_any(msgs11, '活听不弃'), str(top11))

print('=' * 72)
print('[T12] 端到端：新臂 [FINAL] 与注入候选一致（T1 手）')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
fresh()
by12, top12, msgs12 = run(HAND_D1)
cands12 = GUI._last_candidates
chk('T12 _last_candidates[0] 即保听牌',
    bool(cands12) and key(cands12[0].get('tile')) == key(top12)
    and key(top12) in KEEP_D1, str(top12))
chk('T12 候选池无重复/无丢失',
    len({id(c) for c in cands12}) == len(cands12) == len(by12),
    '%d/%d' % (len(cands12), len(by12)))

def set_stage(scores, chang, ju):
    GUI.game_scores = list(scores)
    GUI.game_chang = chang
    GUI.game_ju = ju


print('=' * 72)
print('[T13] 末局首位 · 领先 3000 ⇒ 让行')
print('=' * 72)
DANG.clear()
DANG.update(DANG_D1)
fresh()
set_stage([28000, 25000, 25000, 25000], 1, 3)
_fs13 = GUI._get_field_status()
by13, top13, msgs13 = run(HAND_D1)
chk('T13-前提 顺位1 / 南4局 / 我方座位可定位',
    _fs13.get('rank') == 1 and '南4' in str(_fs13.get('stage'))
    and isinstance(GUI._get_my_abs_seat_num(), int), str(_fs13))
chk('T13 FINAL=拆听', top13 is not None
    and (sh_of(by13, top13) or 0) >= 1, str(top13))
chk('T13 有让行留痕', diag_any(msgs13, '活听不弃让行'))
chk('T13 无保听留痕', not any(m.startswith('活听不弃：') for m in msgs13))

print('=' * 72)
print('[T14] 末局首位 · 领先 13000 ⇒ 仍保听')
print('=' * 72)
fresh()
set_stage([38000, 25000, 25000, 25000], 1, 3)
by14, top14, msgs14 = run(HAND_D1)
chk('T14 FINAL=保听牌', key(top14) in KEEP_D1, str(top14))
chk('T14 有保听留痕', any(m.startswith('活听不弃：') for m in msgs14))

print('=' * 72)
print('[T15] 非末局首位（东1）· 领先 3000 ⇒ 仍保听')
print('=' * 72)
fresh()
set_stage([28000, 25000, 25000, 25000], 0, 0)
by15, top15, msgs15 = run(HAND_D1)
chk('T15 FINAL=保听牌', key(top15) in KEEP_D1, str(top15))
chk('T15 有保听留痕', any(m.startswith('活听不弃：') for m in msgs15))

print('=' * 72)
print('[T16] 末局非首位（2 位）⇒ 仍保听')
print('=' * 72)
fresh()
set_stage([28000, 30000, 25000, 25000], 1, 3)
_fs16 = GUI._get_field_status()
by16, top16, msgs16 = run(HAND_D1)
chk('T16-前提 顺位2', _fs16.get('rank') == 2, str(_fs16))
chk('T16 FINAL=保听牌', key(top16) in KEEP_D1, str(top16))
chk('T16 有保听留痕', any(m.startswith('活听不弃：') for m in msgs16))

mod.CompleteMahjongRecordEnhancedGUI._danger_of_result = _orig_danger

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
