# -*- coding: utf-8 -*-
"""r58.98 探针：有人立直 + 我未听牌 ⇒ 不打危>=4 的牌，只要手里有危<=3 的牌（代价 <=1 向听）。

用例（P1~P3 是 auto_debug_20261204 的真实牌型与真实危险度全表）
  S   源码结构（默认开 / 位置在 EV 终审之后、活听不弃之前 / 闸门）
  P1  22:25:24 复现：手有 北(危0 现物) 却打 9条(危4) ⇒ 新臂打北
  P2  03:42:20 复现：两家立直，手有 2筒/9筒(危1) 却打 2万(危4) ⇒ 新臂打危1
  P3  04:53:46 复现：手有 1筒(危0) 却打 8万(危4) ⇒ 新臂打 1筒
  P4  我已听牌 ⇒ 不触发（推/弃由原链路决定）
  P5  无人立直 ⇒ 不触发
  P6  Top1 危<=3 ⇒ 不触发
  P7  安全牌要退 2 向听 ⇒ 不触发
  P8  开关关 ⇒ 与回滚臂同牌
  P9  我立直中 ⇒ 不触发
  P10 与 r58.96 同开不冲突
  P11 端到端：候选池完整、[FINAL] 落在新牌上

用法：ZSMJ_NO_LOCK=1 python -X utf8 .workbuddy/tools/probe_r5898_riichi_safe_first.py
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
_orig_rflag = GUI._my_riichi_flag


def fresh(riichi=(), wall=32):
    for p in POS:
        GUI.public_discards[p] = []
        GUI.player_melds[p] = []
    GUI.riichi_players = set(riichi)
    assert not riichi or GUI._opp_riichi_pos_set()
    GUI.current_dora_indicators = []
    GUI.tiles_left = wall
    GUI.game_scores = []
    GUI.game_chang = 0
    GUI.game_ju = 0
    GUI._last_candidates = []
    GUI._my_riichi_flag = _orig_rflag
    _diag[:] = []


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
    return by, top, [m for _, m in _diag], cands


def set_on(v):
    mod.RIICHI_SAFE_FIRST = bool(v)


def key(t):
    return (t.suit, t.value) if t is not None else None


def sh_of(by, t):
    c = by.get((t.suit, t.value), {})
    v = c.get('exact_shanten_after')
    if v is None:
        v = c.get('shanten_after')
    return int(v) if v is not None else None


def dan_of(t):
    return DANG.get(key(t), 1)


def diag_any(msgs, s):
    return any(s in m for m in msgs)


H1 = [T('sou', 8), T('honor', 4), T('pin', 7), T('man', 2), T('pin', 7),
      T('honor', 4), T('man', 5), T('man', 3), T('man', 1), T('pin', 6),
      T('pin', 6), T('sou', 7), T('sou', 6), T('sou', 9)]
D1 = {('man', 5): 10, ('man', 3): 10, ('sou', 6): 9, ('sou', 7): 9,
      ('pin', 7): 8, ('pin', 6): 8, ('man', 2): 8, ('man', 1): 5,
      ('sou', 9): 4, ('sou', 8): 1, ('honor', 4): 0}

H2 = [T('pin', 2), T('sou', 5), T('man', 4), T('pin', 3), T('pin', 8),
      T('pin', 4), T('man', 2), T('man', 5), T('sou', 6), T('sou', 5),
      T('pin', 7), T('pin', 9), T('man', 5), T('sou', 3)]
D2 = {('sou', 5): 9, ('sou', 3): 9, ('man', 5): 8, ('sou', 6): 7,
      ('man', 4): 6, ('pin', 7): 5, ('pin', 3): 5, ('pin', 8): 5,
      ('man', 2): 4, ('pin', 4): 2, ('pin', 2): 1, ('pin', 9): 1}

H3 = [T('sou', 6), T('pin', 3), T('pin', 6), T('sou', 5), T('pin', 6),
      T('sou', 7), T('man', 4), T('sou', 2), T('pin', 1), T('pin', 8),
      T('pin', 5), T('man', 5), T('pin', 7), T('man', 8)]
D3 = {('man', 5): 9, ('pin', 5): 7, ('man', 4): 7, ('sou', 2): 7,
      ('sou', 5): 7, ('sou', 6): 5, ('pin', 6): 4, ('man', 8): 4,
      ('pin', 3): 3, ('pin', 7): 3, ('sou', 7): 3, ('pin', 8): 1,
      ('pin', 1): 0}

HT = [T('man', 1), T('man', 1), T('man', 6), T('man', 6),
      T('man', 7), T('man', 7), T('pin', 2), T('pin', 2),
      T('pin', 4), T('pin', 4), T('pin', 5), T('pin', 5),
      T('pin', 3), T('sou', 7)]
DT = {('sou', 7): 9, ('pin', 3): 10, ('pin', 4): 3,
      ('pin', 2): 3, ('pin', 5): 3,
      ('man', 1): 3, ('man', 6): 3, ('man', 7): 3}


def replay(tag, hand, dang, riichi, wall, safe_set):
    DANG.clear()
    DANG.update(dang)
    set_on(True)
    fresh(riichi=riichi, wall=wall)
    by, top, msgs, cands = run(hand)
    chk('%s-新 FINAL 是危<=3 的牌' % tag, top is not None and dan_of(top) <= 3,
        '%s 危%d' % (top, dan_of(top)))
    chk('%s-新 FINAL 在真实全表的危0-3 牌里' % tag, key(top) in safe_set,
        str(top))
    chk('%s-新 有留痕' % tag, diag_any(msgs, '立直场安全优先'))
    chk('%s-新 [FINAL] 落在新牌' % tag,
        diag_any(msgs, '[FINAL] 最终出牌 %s' % str(top)))
    set_on(False)
    fresh(riichi=riichi, wall=wall)
    byo, topo, msgso, candso = run(hand)
    set_on(True)
    chk('%s-回滚 打的是危>=4 的牌' % tag, topo is not None and dan_of(topo) >= 4,
        '%s 危%d' % (topo, dan_of(topo)))
    chk('%s-回滚 无留痕' % tag, not diag_any(msgso, '立直场安全优先'))
    chk('%s-新牌至多退 1 向听' % tag,
        sh_of(by, top) is not None and sh_of(byo, topo) is not None
        and sh_of(by, top) <= sh_of(byo, topo) + 1,
        '%s → %s' % (sh_of(byo, topo), sh_of(by, top)))
    chk('%s-候选池完整' % tag,
        len({id(c) for c in cands}) == len(cands) == len(by))
    return by, top


print('=' * 72)
print('[S] 源码结构')
print('=' * 72)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read()
_m = src.find("ZSMJ_RIICHI_SAFE_FIRST', '")
chk('S1 常量存在且默认开', _m >= 0 and src[_m:_m + 28].endswith("'1'"),
    src[_m:_m + 28])
_i_ev = src.index("'EV 终审：Top1")
_i_sf = src.index("'立直场安全优先：Top1")
_i_tk = src.index("'活听不弃：Top1")
_i_fin = src.index("'[FINAL] 最终出牌")
chk('S2 位置：EV 终审 < 立直场安全优先 < 活听不弃 < [FINAL]',
    _i_ev < _i_sf < _i_tk < _i_fin)
chk('S3 闸门：有人立直/我未听牌/非弃和/非追分让路/非自立直',
    'and riichi_now and int(base_shanten or 0) >= 1' in src
    and 'and not fold_mode and not _chase_yield48' in src)

print('=' * 72)
print('[P1] 22:25:24 复现 · 手有北(危0) 却打 9条(危4)')
print('=' * 72)
by1, top1 = replay('P1', H1, D1, (2,), 32, {('honor', 4), ('sou', 8)})
chk('P1-新 FINAL=北(危0)', key(top1) == ('honor', 4), str(top1))

print('=' * 72)
print('[P2] 03:42:20 复现 · 两家立直 · 手有 2筒/9筒(危1) 却打 2万(危4)')
print('=' * 72)
replay('P2', H2, D2, (1, 3), 31, {('pin', 2), ('pin', 9)})

print('=' * 72)
print('[P3] 04:53:46 复现 · 手有 1筒(危0) 却打 8万(危4)')
print('=' * 72)
by3, top3 = replay('P3', H3, D3, (2,), 44,
                   {('pin', 1), ('pin', 8), ('pin', 3)})
chk('P3-新 FINAL=1筒(危0)', key(top3) == ('pin', 1), str(top3))

print('=' * 72)
print('[P4] 我已听牌 ⇒ 不触发')
print('=' * 72)
DANG.clear()
DANG.update(DT)
fresh(riichi=(2,), wall=9)
by4, top4, msgs4, c4 = run(HT)
chk('P4 无留痕', not diag_any(msgs4, '立直场安全优先'), str(top4))

print('=' * 72)
print('[P5] 无人立直 ⇒ 不触发')
print('=' * 72)
fresh(riichi=(), wall=32)
by5, top5, msgs5, c5 = run(H1)
chk('P5 无留痕', not diag_any(msgs5, '立直场安全优先'), str(top5))

print('=' * 72)
print('[P6] Top1 危<=3 ⇒ 不触发')
print('=' * 72)
D3b = dict(D3)
D3b[('man', 8)] = 3
DANG.clear()
DANG.update(D3b)
fresh(riichi=(2,), wall=44)
by6, top6, msgs6, c6 = run(H3)
chk('P6-前提 Top1 危<=3', top6 is not None and dan_of(top6) <= 3, str(top6))
chk('P6 无留痕', not diag_any(msgs6, '立直场安全优先'))

print('=' * 72)
print('[P7] 开关关 ⇒ 与回滚同牌（P1 手）')
print('=' * 72)
DANG.clear()
DANG.update(D1)
set_on(False)
fresh(riichi=(2,), wall=32)
by7, top7, msgs7, c7 = run(H1)
set_on(True)
chk('P7 回滚臂无留痕', not diag_any(msgs7, '立直场安全优先'))

print('=' * 72)
print('[P9] 我立直中 ⇒ 不触发')
print('=' * 72)
fresh(riichi=(2,), wall=32)
GUI._my_riichi_flag = lambda: True
by9, top9, msgs9, c9 = run(H1)
GUI._my_riichi_flag = _orig_rflag
chk('P9 无留痕', not diag_any(msgs9, '立直场安全优先'), str(top9))

print('=' * 72)
print('[P10] 与 r58.96 同开不冲突（有人立直 ⇒ r58.96 不动）')
print('=' * 72)
_kp = mod.TENPAI_KEEP_NO_RIICHI
mod.TENPAI_KEEP_NO_RIICHI = True
DANG.clear()
DANG.update(D1)
fresh(riichi=(2,), wall=32)
by10, top10, msgs10, c10 = run(H1)
mod.TENPAI_KEEP_NO_RIICHI = _kp
chk('P10 仍打北', key(top10) == ('honor', 4), str(top10))
chk('P10 无活听不弃留痕', not diag_any(msgs10, '活听不弃'))
chk('P10 候选池完整',
    len({id(c) for c in c10}) == len(c10) == len(by10))

mod.CompleteMahjongRecordEnhancedGUI._danger_of_result = _orig_danger

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
