# -*- coding: utf-8 -*-
"""r58.97 探针：自己立直中，分析推荐锁定为摸切牌（面板不再显示假的拆听推荐）。

用例
  S   源码结构（常量默认开 / 位置在 [FINAL] 之前 / 只读摸切字段）
  R1  立直中 + 知道刚摸的牌 + 原分析 Top1 不是它 ⇒ FINAL=摸切牌，留痕
  R2  不知道刚摸的牌 ⇒ 不锁（与回滚臂同牌）
  R3  没立直 ⇒ 不锁
  R4  开关关 ⇒ 原分析 Top1（拆听牌）
  R5  原分析 Top1 就是摸切牌 ⇒ 不动、无留痕
  R6  和了形（向听 -1）⇒ 不锁、不崩
  R7  端到端：锁定后候选池无重复、reasons 落在摸切牌上

用法：ZSMJ_NO_LOCK=1 python -X utf8 .workbuddy/tools/probe_r5897_riichi_analysis_lock.py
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


def fresh(riichi_self=False, drawn=''):
    for p in POS:
        GUI.public_discards[p] = []
        GUI.player_melds[p] = []
    GUI.riichi_players = set()
    GUI.current_dora_indicators = []
    GUI.tiles_left = 9
    GUI._last_drawn_tile = drawn
    GUI._last_candidates = []
    if riichi_self:
        GUI._my_riichi_flag = lambda: True
    else:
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
    mod.RIICHI_ANALYSIS_LOCK = bool(v)


def key(t):
    return (t.suit, t.value) if t is not None else None


def sh_of(by, t):
    c = by.get((t.suit, t.value), {})
    v = c.get('exact_shanten_after')
    if v is None:
        v = c.get('shanten_after')
    return int(v) if v is not None else None


def diag_any(msgs, s):
    return any(s in m for m in msgs)


HAND = [T('man', 1), T('man', 1), T('man', 6), T('man', 6),
        T('man', 7), T('man', 7), T('pin', 2), T('pin', 2),
        T('pin', 4), T('pin', 4), T('pin', 5), T('pin', 5),
        T('pin', 3), T('sou', 7)]
DANG_H = {('sou', 7): 9, ('pin', 3): 10, ('pin', 4): 3,
          ('pin', 2): 3, ('pin', 5): 3,
          ('man', 1): 3, ('man', 6): 3, ('man', 7): 3}
WIN_HAND = [T('man', 1), T('man', 2), T('man', 3),
            T('pin', 4), T('pin', 5), T('pin', 6),
            T('sou', 7), T('sou', 8), T('sou', 9),
            T('pin', 5), T('pin', 5),
            T('man', 5), T('man', 6), T('man', 7)]

print('=' * 72)
print('[S] 源码结构')
print('=' * 72)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read()
chk('S1 常量默认开', "ZSMJ_RIICHI_ANALYSIS_LOCK', '1'" in src)
_i_rule = src.index("'立直摸切锁定：已立直只出摸切")
_i_fin = src.index("'[FINAL] 最终出牌")
_i_live = src.index("'活听不弃：Top1")
chk('S2 位置：活听不弃 < 立直摸切锁定 < [FINAL]', _i_live < _i_rule < _i_fin)
_j = src.index('if (RIICHI_ANALYSIS_LOCK and top_recommend and results')
_k = src.index("'立直摸切锁定：已立直只出摸切", _j)
_blk = src[_j:_k]
chk('S3 锁块只读摸切字段', '_last_drawn_tile = ' not in _blk
    and '_riichi_moqie_tile' not in _blk)

print('=' * 72)
print('[R1] 立直中 + 摸切牌=7条 + 原分析=拆听牌 ⇒ FINAL=7条')
print('=' * 72)
DANG.clear()
DANG.update(DANG_H)
set_on(True)
fresh(riichi_self=True, drawn='7条')
by1, top1, msgs1, c1 = run(HAND)
chk('R1 FINAL=摸切牌', key(top1) == ('sou', 7), str(top1))
chk('R1 有锁定留痕', diag_any(msgs1, '立直摸切锁定'))
chk('R1 [FINAL] 落在摸切牌',
    diag_any(msgs1, '[FINAL] 最终出牌 7条'))
chk('R1 reasons 带已立直', '已立直' in ' '.join(by1[('sou', 7)].get('reasons') or []))
chk('R1 不触发活听不弃', not diag_any(msgs1, '活听不弃'))

print('=' * 72)
print('[R2] 立直中但不知道刚摸的牌 ⇒ 不锁')
print('=' * 72)
fresh(riichi_self=True, drawn='')
by2, top2, msgs2, c2 = run(HAND)
chk('R2 FINAL=原分析 Top1（≠摸切牌）', top2 is not None
    and key(top2) != ('sou', 7), str(top2))
chk('R2 无锁定留痕', not diag_any(msgs2, '立直摸切锁定'))

print('=' * 72)
print('[R3] 没立直 ⇒ 不锁')
print('=' * 72)
fresh(riichi_self=False, drawn='7条')
by3, top3, msgs3, c3 = run(HAND)
chk('R3 无锁定留痕', not diag_any(msgs3, '立直摸切锁定'), str(top3))

print('=' * 72)
print('[R4] 开关关 ⇒ 原分析 Top1')
print('=' * 72)
set_on(False)
fresh(riichi_self=True, drawn='7条')
by4, top4, msgs4, c4 = run(HAND)
set_on(True)
chk('R4 FINAL=原分析 Top1（≠摸切牌）', top4 is not None
    and key(top4) != ('sou', 7)
    and key(top4) == key(top2), '%s / %s' % (top4, top2))
chk('R4 无锁定留痕', not diag_any(msgs4, '立直摸切锁定'))

print('=' * 72)
print('[R5] 原分析 Top1 就是摸切牌 ⇒ 不动')
print('=' * 72)
set_on(False)
fresh(riichi_self=True, drawn='')
by5o, top5o, msgs5o, c5o = run(HAND)
set_on(True)
fresh(riichi_self=True, drawn=str(top5o))
by5, top5, msgs5, c5 = run(HAND)
chk('R5-前提 原分析 Top1 ≠ 7条（与 R1 手不同）', top5o is not None
    and key(top5o) != ('sou', 7), str(top5o))
chk('R5 FINAL=原分析 Top1', key(top5) == key(top5o), str(top5))
chk('R5 无锁定留痕', not diag_any(msgs5, '立直摸切锁定'))

print('=' * 72)
print('[R6] 和了形（向听 -1）⇒ 不锁、不崩')
print('=' * 72)
fresh(riichi_self=True, drawn='7万')
err = None
try:
    by6, top6, msgs6, c6 = run(WIN_HAND)
except Exception as e:
    err = e
chk('R6 不抛异常', err is None, repr(err))
chk('R6 无锁定留痕', not diag_any([m for _, m in _diag], '立直摸切锁定'))

print('=' * 72)
print('[R7] 端到端：候选池完整')
print('=' * 72)
fresh(riichi_self=True, drawn='7条')
by7, top7, msgs7, c7 = run(HAND)
chk('R7 _last_candidates[0]=摸切牌', bool(c7)
    and key(c7[0].get('tile')) == ('sou', 7))
chk('R7 候选无重复/无丢失',
    len({id(c) for c in c7}) == len(c7) == len(by7),
    '%d/%d' % (len(c7), len(by7)))
chk('R7 摸切字段未被改动', GUI._last_drawn_tile == '7条')

GUI._my_riichi_flag = _orig_rflag
mod.CompleteMahjongRecordEnhancedGUI._danger_of_result = _orig_danger

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
