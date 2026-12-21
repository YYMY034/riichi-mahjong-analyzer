# -*- coding: utf-8 -*-
"""【r57.83 探针】分级防守（预警档 + 部分防守 + 残局才交枪）

背景（用户 2026-10-30 16:57 实盘口径）：
  "就是向听很远的时候，别人听牌了才防守，而且不能完全去防守"

三层断言：
  ① 常量存在且默认值正确（FOLD_WARN_TP=70 / FOLD_RIICHI_WALL_MAX=15）
  ② **守门阈值矩阵**：无立直局的收紧线从固定 80% 改成
     预警档 70% ⇒ 8→7、85% ⇒ 8→6；已听牌(0 向听)仍不收紧；
     有立直者走原 6/8；终盘 min 语义不被抬回；全弃态返回 0。
  ③ **弃和真值表**：有立直 + 向听>=2 ⇒ 只有牌山剩<=15 才交枪，
     中盘（剩 26~41）⇒ 不交枪（部分防守）；无立直 85% 侧同理；
     向听 0/1 永不交枪；大番豁免不交枪。
  ④ **断幺九复核**（用户"碰这个5筒，碰完不是无役吗"的正面回答）：
     手牌 33467m 0234445p 4s（0筒=赤5筒，非幺九）⇒ 碰 5筒后
     牌面**确实**成立断幺九 ⇒ 程序判"确定成立"不是 bug；
     同时确认 0筒（赤5筒）不被当成幺九。
"""
import sys, os, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import bb_sim2
mod = bb_sim2.load_mod(None)

ok = True


def ck(desc, cond, extra=''):
    global ok
    if cond:
        print('  [OK] %s %s' % (desc, extra))
    else:
        print('  [FAIL] %s %s' % (desc, extra))
        ok = False


print('=' * 72)
print(' ① 常量')
print('=' * 72)
ck('FOLD_WARN_TP 存在', hasattr(mod, 'FOLD_WARN_TP'))
ck('FOLD_WARN_TP = 70', getattr(mod, 'FOLD_WARN_TP', None) == 70,
   'got=%r' % getattr(mod, 'FOLD_WARN_TP', None))
ck('FOLD_RIICHI_WALL_MAX 存在', hasattr(mod, 'FOLD_RIICHI_WALL_MAX'))
ck('FOLD_RIICHI_WALL_MAX = 15',
   getattr(mod, 'FOLD_RIICHI_WALL_MAX', None) == 15,
   'got=%r' % getattr(mod, 'FOLD_RIICHI_WALL_MAX', None))
ck('FOLD_NO_RIICHI_WALL_MAX 仍为 15（r57.82 口径未动）',
   getattr(mod, 'FOLD_NO_RIICHI_WALL_MAX', None) == 15,
   'got=%r' % getattr(mod, 'FOLD_NO_RIICHI_WALL_MAX', None))

MT = mod.MahjongTile
app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app

print('=' * 72)
print(' ② 守门阈值矩阵（无立直局分级收紧）')
print('=' * 72)


def mk():
    """造 5 个候选，危险度分别为 0/5/7/9/9（真实 _danger_of_result 口径）"""
    rs = []
    for i, d in enumerate((0, 5, 7, 9, 9)):
        rs.append({'tile': MT('man', i + 1), 'danger_score': d,
                   'total_score': 100 - i})
    return rs


THR_CASES = [
    # (riichi, shanten, opp_tp, 期望阈值, 说明)
    (False, 1, None, 8, 'T2.1 不传 opp_tenpai ⇒ 8（零变化）'),
    (False, 1, 69.9, 8, 'T2.2 69.9% ⇒ 8（不到预警线 70）'),
    (False, 1, 70.0, 7, 'T2.3 70.0% 预警档 ⇒ 收紧到 7（部分防守）'),
    (False, 2, 75.0, 7, 'T2.4 75% 二向听 ⇒ 7'),
    (False, 3, 84.9, 7, 'T2.5 84.9% ⇒ 仍 7（85% 才再收一档）'),
    (False, 1, 85.0, 6, 'T2.6 85% ⇒ 收紧到 6（实锤听牌）'),
    (False, 1, 96.0, 6, 'T2.7 96% ⇒ 6'),
    (False, 0, 96.0, 8, 'T2.8 已听牌(0 向听) ⇒ 不收紧，仍 8'),
    (True, 1, 96.0, 6, 'T2.9 有立直者 ⇒ 原 6，不受影响'),
    (True, 0, 96.0, 8, 'T2.10 有立直 + 已听牌 ⇒ 原 8'),
]
for _ri, _sh, _tp, _want, _desc in THR_CASES:
    _r = mk()
    _thr = GUI._apply_danger_guard(_r, _ri, False, _sh, tiles_left=60,
                                   opp_tenpai=_tp)
    ck(_desc, _thr == _want, 'got=%r want=%r' % (_thr, _want))

# 终盘 min 语义：牌山 <=12 本身就是 6，不被抬回
_r = mk()
_thr = GUI._apply_danger_guard(_r, False, False, 1, tiles_left=10,
                               opp_tenpai=96.0)
ck('T2.11 终盘(牌山10) + 高危 ⇒ 仍 6（min 语义）', _thr == 6,
   'got=%r' % (_thr,))

# 全弃模式：不动
_r = mk()
_thr = GUI._apply_danger_guard(_r, False, True, 1, tiles_left=60,
                               opp_tenpai=96.0)
ck('T2.12 全弃模式 ⇒ 返回 0', _thr == 0, 'got=%r' % (_thr,))

# 脏数据不抛
_r = mk()
try:
    _thr = GUI._apply_danger_guard(_r, False, False, 1, tiles_left=60,
                                   opp_tenpai='abc')
    _ok = (_thr == 8)
except Exception:
    _ok = False
    _thr = 'raise'
ck('T2.13 opp_tenpai 脏数据 ⇒ 静默回落 8', _ok, 'got=%r' % (_thr,))

print('=' * 72)
print(' ③ 弃和真值表（★直接调产品 _assess_defense_state★）')
print('=' * 72)
# ★必须真调产品函数★：探针内复算镜像 = 测具失效（产品改了探针不红，
#   r57.68 的第八条老教训）。这里搭最小真实场景（MockTM + public_discards
#   + player_melds + tiles_left），让产品自己的判定说话。
import tkinter as tk


class MockTM(object):
    def __init__(self):
        self.wind_names = {'east': '东', 'south': '南',
                           'west': '西', 'north': '北'}
        self.player_wind = '东'

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {'self': 'east', 'next': 'south', 'opposite': 'west',
                'prev': 'north'}

    def get_current_player(self):
        return 'east'


def P(s):
    """'12345m 55p' -> 每字符一张"""
    S = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
    out = []
    for grp in s.split():
        su = S[grp[-1]]
        for ch in grp[:-1]:
            out.append(MT(su, int(ch)))
    return out


def make_gui(riichi_seats=(), tiles_left=60, opp_tp=None):
    """造一个能跑 _assess_defense_state 的最小 GUI 实例"""
    g = mod.CompleteMahjongRecordEnhancedGUI.__new__(
        mod.CompleteMahjongRecordEnhancedGUI)
    g.root = tk.Tk()
    g.root.withdraw()
    g.turn_manager = MockTM()
    g.round_wind_var = tk.StringVar(value='东')
    g.player_wind_var = tk.StringVar(value='东')
    g.is_dealer_var = tk.BooleanVar(value=False)
    g.player_hands = {}
    g.player_melds = {}
    g.public_discards = {}
    g.current_dora_indicators = []
    g.tiles_left = tiles_left
    g.riichi_players = set(riichi_seats)
    g._riichi_turn = {}
    # 让每个对手都有弃牌（画像读牌需要 n_discard）
    for pos in ('south', 'west', 'north'):
        g.public_discards[pos] = [MT('man', 1)] * 4
    return g


def real_fold(riichi_seats, shanten, tiles_left, opp_tp=None, big_han=False):
    """真调产品 _assess_defense_state，返回 folding 布尔"""
    g = make_gui(riichi_seats=riichi_seats, tiles_left=tiles_left)
    # 覆写听牌率取数（_max_opponent_tenpai_rate）⇒ 指定 opp_tp
    if opp_tp is not None:
        g._max_opponent_tenpai_rate = lambda: float(opp_tp)
    # 覆写大番豁免判定
    if big_han:
        g._evaluate_big_yaku_strength = lambda *a, **k: (99.0, ['测试'])
        g._estimate_han_potential = lambda *a, **k: (99.0, ['测试'])
    else:
        g._evaluate_big_yaku_strength = lambda *a, **k: (0.0, [])
        g._estimate_han_potential = lambda *a, **k: (0.0, [])
    hand = P('123456789m 123p 1s')
    try:
        _th, folding, _wp = g._assess_defense_state(hand, shanten)
    finally:
        try:
            g.root.destroy()
        except Exception:
            pass
    return bool(folding)


# 座位映射：MockTM 里 my=east(abs 0) ⇒ abs 1=south, 2=west, 3=north
# riichi_players 存**绝对座位号**
RIICHI_SOUTH = (1,)
RIICHI_WEST = (2,)

FOLD_CASES = [
    # (riichi_seats, shanten, tl, tp, big_han, 期望fold, 说明)
    (RIICHI_SOUTH, 2, 30, None, False, False,
     'T3.1 有立直+向听2+牌山剩30 ⇒ 不交枪（部分防守）'),
    (RIICHI_SOUTH, 2, 26, None, False, False,
     'T3.2 有立直+向听2+剩26 ⇒ 不交枪'),
    (RIICHI_SOUTH, 2, 15, None, False, True,
     'T3.3 有立直+向听2+剩15 ⇒ 交枪（残局）'),
    (RIICHI_SOUTH, 3, 41, None, False, False,
     'T3.4 有立直+向听3+剩41 ⇒ 不交枪'),
    (RIICHI_SOUTH, 3, 12, None, False, True,
     'T3.5 有立直+向听3+剩12 ⇒ 交枪（残局）'),
    (RIICHI_SOUTH, 1, 10, None, False, False,
     'T3.6 有立直+向听1 ⇒ 永不交枪（r57.82）'),
    (RIICHI_SOUTH, 0, 10, None, False, False,
     'T3.7 有立直+已听牌 ⇒ 永不交枪'),
    (RIICHI_SOUTH, 2, 30, None, True, False,
     'T3.8 大番豁免 ⇒ 不交枪'),
    ((), 2, 30, 90.0, False, False,
     'T3.9 无立直+85%上+向听2+剩30 ⇒ 不交枪'),
    ((), 2, 15, 90.0, False, True,
     'T3.10 无立直+85%上+向听2+剩15 ⇒ 交枪（残局）'),
    ((), 3, 41, 98.0, False, False,
     'T3.11 无立直+98%+向听3+剩41 ⇒ 不交枪（r57.83 放开）'),
    ((), 3, 29, 98.0, False, False,
     'T3.12 无立直+98%+向听3+剩29 ⇒ 不交枪'),
    ((), 4, 12, 99.0, False, True,
     'T3.13 无立直+99%+向听4+剩12 ⇒ 交枪（真残局）'),
    ((), 2, 30, 70.0, False, False,
     'T3.14 无立直+仅70%+向听2 ⇒ 不交枪'),
    # 【r57.83 边界】牌山剩余未知（0）⇒ 按旧口径保守交枪
    (RIICHI_SOUTH, 3, 0, None, False, True,
     'T3.16 有立直+向听3+牌山未知 ⇒ 保守交枪（立直是硬信号）'),
    ((), 3, 0, 98.0, False, True,
     'T3.17 无立直+98%+向听3+牌山未知 ⇒ 保守交枪'),
    ((), 2, 0, 98.0, False, False,
     'T3.18 无立直+98%+向听2+牌山未知 ⇒ 不交枪（向听2 仍需残局门槛）'),
]
for _ri, _sh, _tl, _tp, _bh, _want, _desc in FOLD_CASES:
    _got = real_fold(_ri, _sh, _tl, _tp, _bh)
    ck(_desc, _got == _want, 'got=%r want=%r' % (_got, _want))

# 旧口径回退：FOLD_RIICHI_WALL_MAX=None ⇒ 有立直即交枪
print('-' * 72)
_saved = mod.FOLD_RIICHI_WALL_MAX
try:
    mod.FOLD_RIICHI_WALL_MAX = None
    _got = real_fold(RIICHI_SOUTH, 2, 30, None, False)
    ck('T3.15 RFW=None ⇒ 退回旧口径（有立直即交枪）', _got is True,
       'got=%r' % (_got,))
finally:
    mod.FOLD_RIICHI_WALL_MAX = _saved

print('=' * 72)
print(' ④ 断幺九复核：碰 5筒 后到底是不是无役')
print('=' * 72)
# 16:32:13 实盘那手：手牌 33467m 0234445p 4s，碰 5筒（西家刚出）
hand = [MT('man', 3), MT('man', 3), MT('man', 4), MT('man', 6),
        MT('man', 7), MT('pin', 5), MT('pin', 2), MT('pin', 3),
        MT('pin', 4), MT('pin', 4), MT('pin', 4), MT('pin', 5),
        MT('sou', 4)]
# 0筒 = 赤5筒（value=5, is_red=True）⇒ 替换掉手里那张普通5筒
hand[5] = MT('pin', 5)
hand[5].is_red = True

_yaochu = [t for t in hand if t.is_yaochu()]
ck('T4.1 手里幺九牌数 = 0（0筒=赤5筒，value=5 不是幺九）',
   len(_yaochu) == 0, 'n=%d' % len(_yaochu))
ck('T4.2 赤5筒 is_yaochu() 为 False',
   (not hand[5].is_yaochu()))
# 碰 5筒后：手牌去掉两张5筒，牌面仍无幺九 ⇒ 断幺九成立
after_pon = [t for t in hand if not (t.suit == 'pin' and t.value == 5)]
_yaochu_after = [t for t in after_pon if t.is_yaochu()]
ck('T4.3 碰 5筒 后幺九牌数 = 0 ⇒ 牌面断幺九成立',
   len(_yaochu_after) == 0, 'n=%d' % len(_yaochu_after))
ck('T4.4 碰后手牌 11 张（13-2）', len(after_pon) == 11,
   'n=%d' % len(after_pon))

print('=' * 72)
print('PROBE_RESULT:', 'ALL_OK' if ok else 'FAILED')
sys.exit(0 if ok else 1)
