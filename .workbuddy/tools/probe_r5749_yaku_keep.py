# -*- coding: utf-8 -*-
"""r57.49 回归探针 —— 「保役豁免」：危险守门不许拿零危险换永久无役。

背景（2026-10-28 21:40:58 实盘，用户原话）：
  > 「本来是234万，你进1万把四万打出去了，6筒还无役了，然后9筒本来就无役，
  >   这种该赢的局没把握住就是最大的问题」

现场（日志逐行对得上）：
  副露手（碰 7条），暗手 1万2万3万4万 6万6万 4条5条6条 7筒8筒，听 6筒/9筒。
    · 打 1万 ⇒ 234万 + 66万 + 456条 + 78筒 ⇒ 全手无幺 ⇒ 断幺九成立
      ⇒ 6筒 活听有役（和 6筒 = 678筒）；
    · 打 4万 ⇒ 123万，1万 卡在手里 ⇒ 断幺九永久破 ⇒ 6筒 变无役；
      副露手不能立直 ⇒ 整手死牌（21:41:18 日志自认"做不出任何役种"）。
  21:40:58.563 [TOPTRACE] 排序 4万 → 役可达性 1万 → 危险守门 4万 ↩回退:危险守门
  ⇒ `役可达性` 已正确选 1万，`危险守门`（1万 危险度 10 >= 阈值 8）把它推翻。

跑法（必须用带 tkinter 的 3.14；.workbuddy-ai 的 3.13 没有 tkinter）：
  C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe \
      .workbuddy/tools/probe_r5749_yaku_keep.py
退出码：0 = 全 PASS；1 = 有 FAIL
"""
import importlib.util
import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))
spec = importlib.util.spec_from_file_location('mj_probe_r5749', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5749'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
MT = CUR.MahjongTile
GUI = CUR.CompleteMahjongRecordEnhancedGUI

FAILS = []
NPASS = [0]


def ck(name, cond, extra=''):
    if cond:
        NPASS[0] += 1
        print('[PASS] %s' % name)
    else:
        FAILS.append(name)
        print('[FAIL] %s %s' % (name, extra))


class MockTM:
    def __init__(self):
        self.wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        self.player_wind = '东'

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {}

    def get_current_player(self):
        return 'east'


g = GUI.__new__(GUI)
g.root = tk.Tk()
g.root.withdraw()
g.turn_manager = MockTM()
g.round_wind_var = tk.StringVar(value='东')
g.player_wind_var = tk.StringVar(value='东')
g.is_dealer_var = tk.BooleanVar(value=False)
g.player_hands = {}
g.player_melds = {}
g.public_discards = []
g.current_dora_indicators = []
g.tiles_left = 60


def P(s):
    """'12345m 55p 777s' -> 每字符一张"""
    S = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
    out = []
    for grp in s.split():
        su = S[grp[-1]]
        for ch in grp[:-1]:
            out.append(MT(su, int(ch)))
    return out


def cand(tile, danger, reach_after, ukeire=8):
    return {'tile': tile, 'danger_score': danger, 'opp_danger': {},
            'yaku_reach_after': reach_after,
            'new_ukeire': ukeire, 'advance_count': ukeire,
            'shanten_change': 0, 'total_score': 0.0}


# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T1  真实手牌：打 1万 保役、打 4万 破役（21:40:58 现场重建）')
print('=' * 72)
MELD_7S = [{'type': 'pon', 'tiles': P('777s')}]
HAND11 = P('1234m 66m 456s 78p')      # 11 张暗手 + 碰7条 = 14 张
assert len(HAND11) == 11, len(HAND11)

_reach_before = g._yaku_reach(HAND11, MELD_7S, known_used={})
print('  reach_before(打前) = %r' % (_reach_before,))
ck('T1.0 打前无役（reach_before > 0）',
   isinstance(_reach_before, int) and _reach_before > 0,
   'reach=%r' % (_reach_before,))

H_AFTER_1M = [t for t in HAND11]
H_AFTER_1M.remove(MT('man', 1))
_reach_1m = g._yaku_reach(H_AFTER_1M, MELD_7S, known_used={})
print('  打1万 后手牌 = %s ⇒ reach=%r'
      % (' '.join(str(t) for t in H_AFTER_1M), _reach_1m))
ck('T1.1 打 1万 ⇒ 打后即有役（reach_after == 0）', _reach_1m == 0,
   'reach=%r' % (_reach_1m,))

H_AFTER_4M = [t for t in HAND11]
H_AFTER_4M.remove(MT('man', 4))
_reach_4m = g._yaku_reach(H_AFTER_4M, MELD_7S, known_used={})
print('  打4万 后手牌 = %s ⇒ reach=%r'
      % (' '.join(str(t) for t in H_AFTER_4M), _reach_4m))
ck('T1.2 打 4万 ⇒ 打后仍无役（reach_after > 0）',
   isinstance(_reach_4m, int) and _reach_4m > 0,
   'reach=%r' % (_reach_4m,))

ck('T1.3 两者的差就是「保役 vs 破役」', _reach_1m == 0 and _reach_4m > 0,
   '1万=%r 4万=%r' % (_reach_1m, _reach_4m))

# 役种点名的直接证据：打 1万 后 routes 含「断幺九」
_r1m = g._open_hand_yaku_routes(H_AFTER_1M, MELD_7S, known_used={})
_r4m = g._open_hand_yaku_routes(H_AFTER_4M, MELD_7S, known_used={})
print('  打1万 routes = %r' % (_r1m.get('routes'),))
print('  打4万 routes = %r  dead=%r' % (_r4m.get('routes'), _r4m.get('dead')))
ck('T1.4 打 1万 ⇒ routes 含「断幺九」',
   '断幺九' in (_r1m.get('routes') or []), 'routes=%r' % (_r1m.get('routes'),))
ck('T1.5 打 4万 ⇒ routes 不含「断幺九」',
   '断幺九' not in (_r4m.get('routes') or []), 'routes=%r' % (_r4m.get('routes'),))

# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T2  _yaku_keep_ids_for_guard 判据（九条边界）')
print('=' * 72)
RS = [cand('1万', 10, 0), cand('4条', 8, 3), cand('3万', 7, 3),
      cand('2万', 5, 3), cand('4万', 0, 3), cand('6万', 0, 3),
      cand('8筒', 0, 3)]
ID1M = id(RS[0])
ID4M = id(RS[4])

_k = g._yaku_keep_ids_for_guard(RS, _reach_before, 0, False, False, 60)
ck('T2.1 现场条件 ⇒ 豁免集恰好是 1万',
   _k == {ID1M}, 'keep=%r' % ([r['tile'] for r in RS if id(r) in _k],))

_k = g._yaku_keep_ids_for_guard(RS, None, 0, False, False, 60)
ck('T2.2 门清手（reach_before=None）⇒ 空集（门清能立直，无死手）', _k == set(),
   'keep=%r' % (_k,))

_k = g._yaku_keep_ids_for_guard(RS, 0, 0, False, False, 60)
ck('T2.3 打前已有役（reach_before=0）⇒ 空集', _k == set(), 'keep=%r' % (_k,))

_k = g._yaku_keep_ids_for_guard(RS, _reach_before, 1, False, False, 60)
ck('T2.4 未听牌（base_shanten=1）⇒ 空集（还没到不可逆的地步）', _k == set(),
   'keep=%r' % (_k,))

_k = g._yaku_keep_ids_for_guard(RS, _reach_before, 0, True, False, 60)
ck('T2.5 对手立直 ⇒ 空集（立直局面弃和更合理）', _k == set(), 'keep=%r' % (_k,))

_k = g._yaku_keep_ids_for_guard(RS, _reach_before, 0, False, True, 60)
ck('T2.6 全弃模式 ⇒ 空集（安全第一）', _k == set(), 'keep=%r' % (_k,))

_k = g._yaku_keep_ids_for_guard(RS, _reach_before, 0, False, False, 4)
ck('T2.7 牌山见底（4 张）⇒ 空集（没未来，同 r56.60 口径）', _k == set(),
   'keep=%r' % (_k,))

_k = g._yaku_keep_ids_for_guard(RS, _reach_before, 0, False, False, 0)
ck('T2.8 牌山未知（0）⇒ 仍豁免（手动调试路径）', _k == {ID1M},
   'keep=%r' % (_k,))

# 全都有役 ⇒ 无冲突 ⇒ 空集
RS_ALL_OK = [cand('1万', 10, 0), cand('4万', 0, 0), cand('6万', 0, 0)]
_k = g._yaku_keep_ids_for_guard(RS_ALL_OK, 1, 0, False, False, 60)
ck('T2.9 无「打后无役」候选 ⇒ 空集（守门怎么排都不丢役）', _k == set(),
   'keep=%r' % (_k,))

# 有役候选是死听（活张 0）⇒ 空集
RS_DEAD = [cand('1万', 10, 0, ukeire=0), cand('4万', 0, 3)]
_k = g._yaku_keep_ids_for_guard(RS_DEAD, 1, 0, False, False, 60)
ck('T2.10 有役候选活张 0（死听）⇒ 空集（不值得为它冒险）', _k == set(),
   'keep=%r' % (_k,))

# 多张有役 ⇒ 取危险度最低那张
RS_MULTI = [cand('1万', 10, 0), cand('2万', 4, 0), cand('4万', 0, 3)]
_k = g._yaku_keep_ids_for_guard(RS_MULTI, 1, 0, False, False, 60)
ck('T2.11 多张有役 ⇒ 只豁免危险度最低的 2万（保留守门挑最安全的能力）',
   _k == {id(RS_MULTI[1])},
   'keep=%r' % ([r['tile'] for r in RS_MULTI if id(r) in _k],))

# 异常输入不许抛
for _bad in (None, [], [None, 1, 'x'], [{'tile': 'x'}], [cand('1万', 10, True)]):
    try:
        _k = g._yaku_keep_ids_for_guard(_bad, 1, 0, False, False, 60)
        _ok = isinstance(_k, set)
    except Exception as _e:
        _ok = False
    ck('T2.12 异常输入 %r ⇒ 不抛且返回 set' % (type(_bad).__name__,), _ok)

# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T3  _apply_danger_guard 的 keep_ids（生效 + 回归）')
print('=' * 72)


def _mk():
    return [cand('1万', 10, 0), cand('4条', 8, 3), cand('3万', 7, 3),
            cand('2万', 5, 3), cand('4万', 0, 3), cand('6万', 0, 3),
            cand('8筒', 0, 3)]


# 3.1 旧行为：不传 keep_ids ⇒ 1万 被判 dead 垫到 safe 段之后（Top1 不再是 1万）
r_old = _mk()
thr_old = GUI._apply_danger_guard(r_old, False, False, 0, tiles_left=60)
ck('T3.1 不传 keep_ids ⇒ Top1 不再是 1万（危险度 10 被垫后）',
   str(r_old[0].get('tile')) != '1万',
   'Top1=%r thr=%r order=%r'
   % (r_old[0].get('tile'), thr_old, [x.get('tile') for x in r_old]))
_old_idx = [i for i, x in enumerate(r_old) if str(x.get('tile')) == '1万']
ck('T3.2 不传 keep_ids ⇒ 1万 掉进 dead 段（safe 段之后）',
   bool(_old_idx) and _old_idx[0] >= 5,
   '1万 index=%r / 共 %d' % (_old_idx, len(r_old)))

# 3.3 新行为：传 keep_ids ⇒ 1万 留在队首
r_new = _mk()
_keep = g._yaku_keep_ids_for_guard(r_new, _reach_before, 0, False, False, 60)
thr_new = GUI._apply_danger_guard(r_new, False, False, 0, tiles_left=60,
                                  keep_ids=_keep)
ck('T3.3 传 keep_ids ⇒ Top1 = 1万（保役优先，危险度 10 也豁免）',
   str(r_new[0].get('tile')) == '1万',
   'Top1=%r thr=%r' % (r_new[0].get('tile'), thr_new))
ck('T3.4 传 keep_ids ⇒ 4万 退到安全组内（不再夺冠）',
   str(r_new[0].get('tile')) != '4万',
   'order=%r' % ([x.get('tile') for x in r_new],))
ck('T3.5 阈值不受 keep_ids 影响（仍返回 8）', thr_new == thr_old,
   'thr_new=%r thr_old=%r' % (thr_new, thr_old))
ck('T3.6 候选一个不丢（长度守恒）',
   len(r_new) == len(r_old) == 7, '%d / %d' % (len(r_new), len(r_old)))

# 3.7 keep_ids=None / 空集 时与旧行为逐位一致（回归）
_base = _mk()
GUI._apply_danger_guard(_base, False, False, 0, tiles_left=60)
_same = True
for _kv in (None, set(), frozenset()):
    _r = _mk()
    GUI._apply_danger_guard(_r, False, False, 0, tiles_left=60, keep_ids=_kv)
    if [x.get('tile') for x in _r] != [x.get('tile') for x in _base]:
        _same = False
        break
ck('T3.7 keep_ids 为 None/空集 ⇒ 与旧行为逐位一致', _same)

# 3.8 全弃时不传 keep_ids（调用方保证），但即便误传，guard 直接 return 0
_r = _mk()
_thr = GUI._apply_danger_guard(_r, False, True, 0, tiles_left=60,
                               keep_ids={id(_r[0])})
ck('T3.8 全弃 ⇒ 守门仍直接 return 0（keep_ids 不改变这条）', _thr == 0,
   'thr=%r' % (_thr,))

# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T4  源码在位（调用点接线，防"改了函数没接上"）')
print('=' * 72)
with open(SRC, 'r', encoding='utf-8') as f:
    _src = f.read()

ck('T4.1 调用点把 keep_ids 传进 _apply_danger_guard',
   'keep_ids=_yaku_keep_ids' in _src)
ck('T4.2 调用点先算 _yaku_keep_ids_for_guard',
   '_yaku_keep_ids_for_guard(' in _src)
ck('T4.3 _dead_ids 排除保役豁免',
   'and id(r) not in _yaku_keep_ids}' in _src)
ck('T4.4 极端危险层的 _nx 收留保役豁免',
   'or id(r) in _yaku_keep_ids]' in _src)
ck('T4.5 极端危险层的 _ex 排除保役豁免',
   'and id(r) not in _yaku_keep_ids]' in _src)
ck('T4.6 有保役豁免的诊断日志',
   '保役豁免：' in _src)
# 【r57.52】签名尾部新增 opp_tenpai ⇒ 断言改成"含 keep_ids 形参"，
# 不再匹配完整尾巴（否则每加一个可选参数就要改一次探针）。
ck('T4.7 _apply_danger_guard 签名含 keep_ids',
   'tiles_left=0, keep_ids=None' in _src)

# ══════════════════════════════════════════════════════════════════════
print()
print('=' * 72)
print(' 合计：PASS %d / %d' % (NPASS[0], NPASS[0] + len(FAILS)))
if FAILS:
    print(' FAIL %d 项：' % len(FAILS))
    for _f in FAILS:
        print('   - %s' % _f)
print('=' * 72)
try:
    g.root.destroy()
except Exception:
    pass
sys.exit(1 if FAILS else 0)
