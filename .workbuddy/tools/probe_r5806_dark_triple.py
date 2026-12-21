# -*- coding: utf-8 -*-
"""r58.6 探针：暗刻骨架通道 + 早巡大番门槛

用户原话（2026-11-02 14:58）：
    "我觉得早巡可以不用那么快立直，刚刚是两个6万的，后面又摸到了，
     这样就三暗刻了，就是大番了吧，我觉得这种时候可以等一会再立直"

修两件事：
  ① `_evaluate_big_yaku_strength` 补「暗刻骨架」通道
     —— 旧实现 11 条路线里**没有一条看得见暗刻**（真·三暗刻手只给 0.75）
  ② 立直判断 ⑩ 的门槛按牌山分档：早巡 6.5→5.0
     —— 旧实现一个固定数，牌山剩 60 张和剩 20 张用同一个门槛

断言：
  A `_evaluate_big_yaku_strength` 暗刻分档表（0/1/2/3/4 暗刻 × 对子数）
  B 用户那手三档（现场 5.75 / 摸第三张 6.75 / 三暗刻已成立 3.75）
  C 端到端 ⑩：早巡拦、中盘不拦、已成立不误伤
  D 门槛分档纯逻辑
  E 默认值与开关回退

用法: python probe_r5806_dark_triple.py
"""
import io
import os
import sys
import importlib.util

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
os.environ.setdefault('ZSMJ_NO_LOCK', '1')
GUI_FILE = os.environ.get('ZSMJ_GUI_FILE') or os.path.join(
    ROOT, '日麻记牌器增强版.py')

spec = importlib.util.spec_from_file_location('zsmj_r586', GUI_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

import bb_sim2  # noqa: E402

app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app
T = mod.MahjongTile

FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print('  ✅ %s' % name)
    else:
        print('  ❌ %s  %s' % (name, detail))
        FAILS.append(name)


def mk(pairs):
    return [T(s, v) for s, v in pairs]


BIG = GUI._evaluate_big_yaku_strength

print('=' * 74)
print('r58.6 探针：暗刻骨架 + 早巡大番门槛')
print('=' * 74)
print('DARK_TRIPLE_GUARD =', mod.DARK_TRIPLE_GUARD,
      '/ DONE =', mod.DARK_TRIPLE_DONE,
      '/ NEAR =', mod.DARK_TRIPLE_NEAR)
print('RIICHI_BIG_HAND_POT =', GUI.RIICHI_BIG_HAND_POT,
      '/ EARLY_WALL =', mod.RIICHI_EARLY_WALL_MIN,
      '/ RELIEF =', mod.RIICHI_EARLY_POT_RELIEF)

# ══════════════════════════════════════════════════════════════════
# A 暗刻分档表
# ══════════════════════════════════════════════════════════════════
print('\n[A] `_evaluate_big_yaku_strength` 暗刻分档（只看相对差）')

# A1 无暗刻（4 组搭子，无对子）—— 不应出现任何「三暗刻」字样
_h0 = mk([('man', 2), ('man', 3), ('pin', 5), ('pin', 6),
          ('sou', 8), ('sou', 9), ('man', 5), ('man', 6),
          ('pin', 2), ('pin', 3), ('sou', 4), ('sou', 5), ('man', 8)])
_s0, _r0 = BIG(_h0, False)
ck('A1 0 暗刻 ⇒ routes 里没有三暗刻',
   not any('三暗刻' in x for x in _r0), 'routes=%r' % (_r0,))

# A2 1 暗刻 + 2 对子（用户那手的骨架）⇒ 雏形
_h1 = mk([('sou', 7), ('sou', 7), ('sou', 7),
          ('man', 6), ('man', 6), ('man', 8), ('man', 8),
          ('man', 4), ('man', 5), ('sou', 1), ('sou', 2),
          ('pin', 3), ('pin', 4)])
_s1, _r1 = BIG(_h1, False)
ck('A2 1 暗刻+2 对子 ⇒ routes 含「三暗刻(雏形)」',
   any('三暗刻(雏形)' in x for x in _r1), 'routes=%r' % (_r1,))

# A3 2 暗刻 + 1 对子 ⇒ 差一
_h2 = mk([('sou', 7), ('sou', 7), ('sou', 7),
          ('man', 6), ('man', 6), ('man', 6),
          ('man', 8), ('man', 8),
          ('man', 4), ('man', 5), ('sou', 1), ('sou', 2), ('pin', 3)])
_s2, _r2 = BIG(_h2, False)
ck('A3 2 暗刻+1 对子 ⇒ routes 含「三暗刻(差一)」',
   any('三暗刻(差一)' in x for x in _r2), 'routes=%r' % (_r2,))

# A4 3 暗刻 ⇒ 已成立
_h3 = mk([('man', 6), ('man', 6), ('man', 6),
          ('sou', 7), ('sou', 7), ('sou', 7),
          ('pin', 8), ('pin', 8), ('pin', 8),
          ('man', 2), ('man', 2), ('sou', 3), ('sou', 4)])
_s3, _r3 = BIG(_h3, False)
ck('A4 3 暗刻 ⇒ routes 含「三暗刻」（不带后缀）',
   '三暗刻' in _r3, 'routes=%r' % (_r3,))

# A5 4 暗刻门清 ⇒ 四暗刻
_h4 = mk([('man', 6), ('man', 6), ('man', 6),
          ('sou', 7), ('sou', 7), ('sou', 7),
          ('pin', 8), ('pin', 8), ('pin', 8),
          ('man', 2), ('man', 2), ('man', 2), ('sou', 3)])
_s4, _r4 = BIG(_h4, False)
ck('A5 4 暗刻 + 门清 ⇒ routes 含「四暗刻」',
   '四暗刻' in _r4, 'routes=%r' % (_r4,))

# A6 4 暗刻但副露 ⇒ 不算四暗刻（役满要门清）
_s5, _r5 = BIG(_h4, True)
ck('A6 4 暗刻 + 副露 ⇒ 不算四暗刻',
   '四暗刻' not in _r5, 'routes=%r' % (_r5,))
ck('A6b 4 暗刻 + 副露 ⇒ 仍算三暗刻（刻子密集方向）',
   any('三暗刻' in x for x in _r5), 'routes=%r' % (_r5,))

# A7 单调性：暗刻越多分越高（同一骨架递进）
ck('A7 分档单调：雏形 < 差一 < 已成立',
   _s1 < _s2 < _s3,
   '雏形=%.2f 差一=%.2f 已成立=%.2f' % (_s1, _s2, _s3))

# A8 开关回退
_old = mod.DARK_TRIPLE_GUARD
try:
    mod.DARK_TRIPLE_GUARD = False
    _s3o, _r3o = BIG(_h3, False)
finally:
    mod.DARK_TRIPLE_GUARD = _old
ck('A8 `ZSMJ_DARK_TRIPLE=0` ⇒ 三暗刻完全不参与（回旧口径）',
   not any('三暗刻' in x for x in _r3o) and _s3o < _s3,
   'off: %.2f %r / on: %.2f %r' % (_s3o, _r3o, _s3, _r3))

# ══════════════════════════════════════════════════════════════════
# B 用户那手三档
# ══════════════════════════════════════════════════════════════════
print('\n[B] 用户那手（14:43 现场）三档')

USER14 = mk([('man', 4), ('man', 5), ('man', 6), ('man', 6), ('man', 7),
             ('man', 8), ('man', 8), ('man', 9),
             ('sou', 1), ('sou', 2), ('sou', 6),
             ('sou', 7), ('sou', 7), ('sou', 7)])
# 摸到第三张 6万 后打掉**孤张 1条**（不是 9万！）—— 14 张
# ★为什么不能打 9万★：9万 是一气通顺 789 段的第三张，打掉它
#   `_evaluate_big_yaku_strength` 的一气会从「两段 3.0」掉到「一段 0.75」
#   （-2.25），而三暗刻差一只给 +2.0 ⇒ 净 −0.25，评分反而变差。
#   这是**正确**的经济学：为了暗刻拆掉一气，不划算。
#   打孤张 1条 才是"纯赚"的那一手：一气两段保住，暗刻 +1 张。
USER14_B = mk([('man', 4), ('man', 5), ('man', 6), ('man', 6), ('man', 6),
               ('man', 7), ('man', 8), ('man', 8), ('man', 9),
               ('sou', 2), ('sou', 6),
               ('sou', 7), ('sou', 7), ('sou', 7)])

_sa, _ra = BIG(USER14, False)
_sb, _rb = BIG(USER14_B, False)
print('  现场 14 张            ⇒ %.2f  %r' % (_sa, _ra))
print('  摸第三张 6万后打 9万  ⇒ %.2f  %r' % (_sb, _rb))
print('  三暗刻已成立（对照）  ⇒ %.2f  %r' % (_s3, _r3))

ck('B1 现场那手：旧口径 4.75 → 新口径 5.75（多出雏形 1.0）',
   abs(_sa - 5.75) < 1e-6, 'got %.2f' % _sa)
ck('B2 ★摸到第三张 6万 ⇒ 6.75，越过 ⑩ 的 6.5 门槛★',
   _sb >= GUI.RIICHI_BIG_HAND_POT,
   'got %.2f / 门槛 %.2f' % (_sb, GUI.RIICHI_BIG_HAND_POT))
ck('B3 三暗刻已成立的手只有 3.75 ⇒ 不该被 ⑩ 拦（不误伤）',
   _s3 < GUI.RIICHI_BIG_HAND_POT,
   'got %.2f / 门槛 %.2f' % (_s3, GUI.RIICHI_BIG_HAND_POT))
ck('B4 ★摸到第三张后比摸之前高（旧口径两者完全相同 = 4.75）★',
   _sb > _sa, '%.2f vs %.2f' % (_sb, _sa))

# ══════════════════════════════════════════════════════════════════
# C 端到端 ⑩
# ══════════════════════════════════════════════════════════════════
print('\n[C] 端到端：`_evaluate_riichi_core` 的 ⑩ 分支')

GUI_CLS = type(GUI)


class _Var:
    """替身 Tk 变量 —— 只实现 `.get()`，避免探针依赖 Tk 窗口。

    ★踩过的坑★ 第一版直接写 `inst.round_wind_var = None`，于是
    `_evaluate_riichi_core` 里 `self.round_wind_var.get()` 抛
    AttributeError，`verdict_of` 把它吞成 state='EXC'，
    而 C4/C5 的断言是「state != 'big_hand'」⇒ **异常也算通过 = 假绿**。
    现在 `verdict_of` 把 'EXC' 直接判失败（见下）。
    """

    def __init__(self, v):
        self._v = v

    def get(self):
        return self._v


def build_inst(tiles_left):
    inst = GUI_CLS.__new__(GUI_CLS)

    class MockTM:
        def get_my_position(self):
            return 'east'

        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    inst.turn_manager = MockTM()
    inst.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.public_discards = {'east': [], 'south': [], 'west': [],
                            'north': []}
    inst.riichi_players = set()
    inst.is_sanma = False
    inst._my_zhenting = False
    inst._server_tingpais = []
    inst.current_dora_indicators = []
    inst._last_drawn_tile = ''
    inst.round_wind_var = _Var('东')
    inst.player_wind_var = _Var('东')
    inst.is_dealer_var = _Var(False)
    inst._craft_target = None
    inst._get_field_status = lambda: {'tiles_left': tiles_left,
                                      'points': 25000}
    # 待牌：给 6 枚，绕开 ⑨ 愚形档
    inst._find_winning_tiles = lambda hand, locked_groups=None: [
        T('man', 3), T('man', 3), T('man', 3),
        T('pin', 2), T('pin', 2), T('pin', 2)]
    inst._count_winning_tiles = lambda h13, known_used=None: 6
    inst._get_known_used_counter = lambda pos: None
    inst._get_my_abs_seat_num = lambda: 'east'
    inst._riichi_perm_ok = lambda: True
    inst._my_riichi_flag = lambda: False
    inst._yakuhai_vals_safe = lambda: {1}
    # 有役（走 ⑥ 之后的正常路径）
    inst._eval_yaku_for_hand = lambda *a, **k: ['立直']
    inst._riichi_yaku_text = lambda: ''
    return inst


# ── C 段用的三手**真听牌形** ────────────────────────────────────
# ★踩过的坑★ 第一版直接拿用户那手（向听 2）去调 `_evaluate_riichi_core`，
# 全部返回 `not_tenpai` —— 因为 ③ 的候选筛选走的是**真**
# `_calculate_shanten_exact(h13) <= 0`，mock 待牌绕不过去。
# 必须给真正打一张就能听牌的手。
#
# HAND_NEAR：用户那手的听牌版（1 暗刻 + 2 对子 + 一气两段）
#   打 9筒 ⇒ 456m 789m 666m 77s 88s ⇒ 双碰听 7条/8条
#   pot ≈ 5.75（一气两段 3.0 + 三暗刻雏形 1.0 + 其余）
HAND_NEAR = mk([('man', 4), ('man', 5), ('man', 6),
                ('man', 7), ('man', 8), ('man', 9),
                ('man', 6), ('man', 6), ('man', 6),
                ('sou', 7), ('sou', 7), ('sou', 8), ('sou', 8),
                ('pin', 9)])
# HAND_HONITSU：混一色（7.0）⇒ pot 远超 6.5，任何时段都该拦
#   打 9筒 ⇒ 123m 456m 789m 东东 23m ⇒ 听 1万/4万
HAND_HONITSU = mk([('man', 1), ('man', 2), ('man', 3),
                   ('man', 4), ('man', 5), ('man', 6),
                   ('man', 7), ('man', 8), ('man', 9),
                   ('man', 2), ('man', 3),
                   ('honor', 1), ('honor', 1), ('pin', 9)])
# HAND_TRIPLE_DONE：三暗刻**已成立** + 两面听（wc 大，绕开 ⑨）
#   打 9条 ⇒ 666m 777s 888p 45m 44p ⇒ 听 3万/6万
HAND_TRIPLE_DONE = mk([('man', 6), ('man', 6), ('man', 6),
                       ('sou', 7), ('sou', 7), ('sou', 7),
                       ('pin', 8), ('pin', 8), ('pin', 8),
                       ('man', 4), ('man', 5),
                       ('pin', 4), ('pin', 4),
                       ('sou', 9)])

for _nm, _h in (('HAND_NEAR', HAND_NEAR),
                ('HAND_HONITSU', HAND_HONITSU),
                ('HAND_TRIPLE_DONE', HAND_TRIPLE_DONE)):
    _p, _r = BIG(_h, False)
    print('  [夹具] %-18s pot=%.2f routes=%r' % (_nm, _p, _r))


def verdict_of(inst, hand):
    try:
        out = inst._evaluate_riichi_core(hand, [], False, 0, None)
        return out
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {'state': 'EXC', 'verdict': 'EXC:%r' % (e,), 'reasons': []}


o_early = verdict_of(build_inst(60), HAND_HONITSU)
o_mid = verdict_of(build_inst(30), HAND_HONITSU)
o_early_user = verdict_of(build_inst(60), HAND_NEAR)
o_mid_user = verdict_of(build_inst(30), HAND_NEAR)
o_early_done = verdict_of(build_inst(60), HAND_TRIPLE_DONE)

print('  差一 + 早巡(60)  ⇒ state=%s verdict=%s'
      % (o_early.get('state'), o_early.get('verdict')))
print('  差一 + 中盘(30)  ⇒ state=%s verdict=%s'
      % (o_mid.get('state'), o_mid.get('verdict')))
print('  现场手 + 早巡(60)⇒ state=%s verdict=%s'
      % (o_early_user.get('state'), o_early_user.get('verdict')))
print('  现场手 + 中盘(30)⇒ state=%s verdict=%s'
      % (o_mid_user.get('state'), o_mid_user.get('verdict')))
print('  已成立 + 早巡(60)⇒ state=%s verdict=%s'
      % (o_early_done.get('state'), o_early_done.get('verdict')))

ck('C0 ★五档都不许抛异常（EXC 会让「!= big_hand」的断言假绿）★',
   all(x.get('state') != 'EXC' for x in
       (o_early, o_mid, o_early_user, o_mid_user, o_early_done)),
   'states=%r' % ([x.get('state') for x in
                   (o_early, o_mid, o_early_user, o_mid_user,
                    o_early_done)],))
ck('C1 混一色(pot 8.5) + 早巡 ⇒ big_hand ⚠️（⑩ 接线正常）',
   o_early.get('state') == 'big_hand',
   'state=%r reasons=%r' % (o_early.get('state'),
                            o_early.get('reasons')[:1]))
ck('C2 混一色 + 中盘 ⇒ 也拦（8.5 >= 6.5）',
   o_mid.get('state') == 'big_hand',
   'state=%r' % (o_mid.get('state'),))
# ★C3 是「早巡放宽不许盖过无役」的护栏★
# 用户那手（HAND_NEAR）听牌后**无役** ⇒ ⑥ noyaku 分支先返回
# 「立直是唯一活路」。这是正确的：无役不立直就荣和不了，
# 早巡再宽也不该让它在无役状态下"等一手"。
ck('C3 ★无役听牌 + 早巡 ⇒ noyaku（⑥ 优先，无役必须立直，早巡也不例外）★',
   o_early_user.get('state') == 'noyaku',
   'state=%r' % (o_early_user.get('state'),))
ck('C4 无役听牌 + 中盘 ⇒ 同样 noyaku（早晚一致）',
   o_mid_user.get('state') == 'noyaku',
   'state=%r' % (o_mid_user.get('state'),))
ck('C5 ★三暗刻已成立(pot 4.5) + 早巡 ⇒ ok ✅（4.5 < 5.0，不误伤）★',
   o_early_done.get('state') == 'ok',
   'state=%r' % (o_early_done.get('state'),))

# ── C6/C7 防死代码：早巡分支必须真的被读到 ──────────────────────
# 把 RELIEF 临时调大（门槛 6.5−4.0=2.5），同一个「三暗刻已成立」手
# 必须从 ok 变成 big_hand；调回 0 又变回 ok。
# ★为什么必须做这一步★ 记忆里的纪律 #13：开关写成恒 False 的表达式，
# 日志里却照样有输出 ⇒「看起来生效」不等于「源码里活着」。
# 光测 C5（不拦）无法区分「早巡门槛算对了」和「早巡分支压根没跑」。
_old_relief = mod.RIICHI_EARLY_POT_RELIEF
try:
    mod.RIICHI_EARLY_POT_RELIEF = 4.0
    o_relief_big = verdict_of(build_inst(60), HAND_TRIPLE_DONE)
    o_relief_off = verdict_of(build_inst(39), HAND_TRIPLE_DONE)
    mod.RIICHI_EARLY_POT_RELIEF = 0.0
    o_relief_zero = verdict_of(build_inst(60), HAND_TRIPLE_DONE)
finally:
    mod.RIICHI_EARLY_POT_RELIEF = _old_relief
print('  RELIEF=4.0 早巡(60) ⇒ %s / RELIEF=4.0 中盘(39) ⇒ %s'
      ' / RELIEF=0 早巡(60) ⇒ %s'
      % (o_relief_big.get('state'), o_relief_off.get('state'),
         o_relief_zero.get('state')))
ck('C6 ★RELIEF=4.0 时早巡被拦（证明早巡分支真的在跑，不是死代码）★',
   o_relief_big.get('state') == 'big_hand',
   'state=%r' % (o_relief_big.get('state'),))
ck('C7 ★同一 RELIEF 下中盘(39) 不拦（分档边界真实生效）★',
   o_relief_off.get('state') == 'ok',
   'state=%r' % (o_relief_off.get('state'),))
ck('C8 RELIEF=0 时早巡也不拦（回旧口径 = 不分早晚）',
   o_relief_zero.get('state') == 'ok',
   'state=%r' % (o_relief_zero.get('state'),))

# ══════════════════════════════════════════════════════════════════
# D 门槛分档纯逻辑
# ══════════════════════════════════════════════════════════════════
print('\n[D] 门槛分档')


def eff_pot(tl):
    p = float(GUI.RIICHI_BIG_HAND_POT)
    if mod.RIICHI_EARLY_POT_RELIEF > 0 and tl >= mod.RIICHI_EARLY_WALL_MIN:
        p = max(0.0, p - mod.RIICHI_EARLY_POT_RELIEF)
    return p


ck('D1 牌山 60（早巡）⇒ 门槛 5.0', abs(eff_pot(60) - 5.0) < 1e-6,
   'got %.2f' % eff_pot(60))
ck('D2 牌山 40（临界）⇒ 门槛 5.0', abs(eff_pot(40) - 5.0) < 1e-6,
   'got %.2f' % eff_pot(40))
ck('D3 牌山 39（中盘）⇒ 门槛 6.5', abs(eff_pot(39) - 6.5) < 1e-6,
   'got %.2f' % eff_pot(39))
ck('D4 牌山 0（未知）⇒ 门槛 6.5（不误判成早巡）',
   abs(eff_pot(0) - 6.5) < 1e-6, 'got %.2f' % eff_pot(0))
ck('D5 早巡门槛 = 守门线 8 - 3 = 5.0，仍高于「差一」2.0 一倍以上',
   eff_pot(60) >= 2.0 * mod.DARK_TRIPLE_NEAR,
   'eff=%.2f near=%.2f' % (eff_pot(60), mod.DARK_TRIPLE_NEAR))

# ══════════════════════════════════════════════════════════════════
# E 默认值与开关
# ══════════════════════════════════════════════════════════════════
print('\n[E] 默认值与开关')
ck('E1 DARK_TRIPLE_GUARD 默认开', mod.DARK_TRIPLE_GUARD is True)
ck('E2 DARK_TRIPLE_DONE = 3.0（同三色同顺量纲）',
   abs(mod.DARK_TRIPLE_DONE - 3.0) < 1e-6, 'got %r' % mod.DARK_TRIPLE_DONE)
ck('E3 DARK_TRIPLE_NEAR = 2.0（标定：让差一手越过 6.5）',
   abs(mod.DARK_TRIPLE_NEAR - 2.0) < 1e-6,
   'got %r' % mod.DARK_TRIPLE_NEAR)
ck('E4 RIICHI_EARLY_WALL_MIN = 40', mod.RIICHI_EARLY_WALL_MIN == 40,
   'got %r' % mod.RIICHI_EARLY_WALL_MIN)
ck('E5 RIICHI_EARLY_POT_RELIEF = 1.5', abs(
    mod.RIICHI_EARLY_POT_RELIEF - 1.5) < 1e-6,
   'got %r' % mod.RIICHI_EARLY_POT_RELIEF)

print('\n' + '=' * 74)
if FAILS:
    print('FAIL %d 项：' % len(FAILS))
    for f in FAILS:
        print('  -', f)
    sys.exit(1)
print('全部 PASS')
