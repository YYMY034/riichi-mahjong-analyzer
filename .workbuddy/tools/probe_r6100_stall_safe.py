# -*- coding: utf-8 -*-
"""r61.00 探针：断流兜底——改打已知安全牌（危<=2），不做盲摸切。"""
import io
import os
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util
_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
G = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile

src = open(SRC, encoding='utf-8').read()
chk('S1 常量存在且默认开', "ZSMJ_STALL_SAFE', '1'" in src
    and "ZSMJ_STALL_SAFE_MAX', '2'" in src and mod.STALL_SAFE_DISCARD is True)
i_wd = src.find('if (self._wd_opp_n >= DRAW_STUCK_OPP_N')
i_call = src.find('self._stall_safe_discard()', i_wd)
i_land = src.find("self._last_land_ts = time.time()")
i_doc = src.find('r61.00 断流兜底：摸牌流已断')
chk('S2 看门狗块内调用兜底、落地确认打时间戳、方法存在',
    0 < i_wd < i_call < i_wd + 1200 and i_land > 0 and i_doc > 0,
    (i_wd, i_call, i_land, i_doc))

DANG = {('sou', 9): 1, ('man', 5): 8, ('pin', 4): 6}
_orig_danger = G._danger_of_result
G._danger_of_result = staticmethod(lambda r, rn: DANG.get(
    (r.get('tile').suit, r.get('tile').value), 5))


class TM(object):
    def get_my_position(self):
        return 'east'


def mk(cands, hand, age=1.0, epoch=5, riichi=False, auto=True):
    g = G.__new__(G)
    calls = []
    g._auto_play_enabled = auto
    g._last_land_ts = time.time() - age
    g._auto_epoch = epoch
    g._last_candidates = list(cands)
    g.player_hands = {'east': list(hand)}
    g.turn_manager = TM()
    g._my_riichi_flag = lambda: riichi
    g._riichi_pos_set = lambda: set()
    g._fire_auto_play = lambda tile_cn, *a, **k: calls.append(str(tile_cn))
    g._stall_fired_epoch = None
    return g, calls


C = lambda s, v: {'tile': MT(s, v)}                     # noqa: E731
HAND = [MT('sou', 9), MT('man', 5), MT('pin', 4), MT('man', 2)]

print('[A] 正常：候选 [9条危1, 5万危8, 4筒危6] + 手牌齐全')
a, ca = mk([C('sou', 9), C('man', 5), C('pin', 4)], HAND)
a._stall_safe_discard()
chk('A1 打 9条（危1）', ca == ['9条'], ca)

print('[B] 全是危险牌（危>=3）⇒ 不动')
b, cb = mk([C('man', 5), C('pin', 4)], HAND)
b._stall_safe_discard()
chk('B1 不代打', cb == [], cb)

print('[C] 落地已超 12 秒（可能不是紧邻巡）⇒ 不动')
c, cc = mk([C('sou', 9)], HAND, age=30)
c._stall_safe_discard()
chk('C1 不代打', cc == [], cc)

print('[D] 我立直中 ⇒ 不动（摸切归系统）')
d, cd = mk([C('sou', 9)], HAND, riichi=True)
d._stall_safe_discard()
chk('D1 不代打', cd == [], cd)

print('[E] 同一 epoch 只打一次')
e, ce = mk([C('sou', 9)], HAND)
e._stall_safe_discard()
e._stall_safe_discard()
chk('E1 只触发一次', ce == ['9条'], ce)

print('[F] 自动出牌关 ⇒ 不动')
f, cf = mk([C('sou', 9)], HAND, auto=False)
f._stall_safe_discard()
chk('F1 不代打', cf == [], cf)

print('[G] 候选里的牌已不在手上（刚打掉的那张）⇒ 跳过、改打手上安全牌')
g, cg = mk([C('sou', 9), C('man', 5)], [MT('man', 5), MT('pin', 4)])
g._stall_safe_discard()
chk('G1 不选不在手上的 9条', cg == [], cg)

print('[H] 兜底关闭（env=0）⇒ 不动')
_old = mod.STALL_SAFE_DISCARD
try:
    mod.STALL_SAFE_DISCARD = False
    h, ch = mk([C('sou', 9)], HAND)
    h._stall_safe_discard()
    chk('H1 不代打', ch == [], ch)
finally:
    mod.STALL_SAFE_DISCARD = _old
G._danger_of_result = _orig_danger

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
