# -*- coding: utf-8 -*-
"""r58.7 探针：3 张东 + 别人打第 4 张，碰 vs 大明杠的裁决

用户原话（15:23 那局）："为什么有三个东不杠呢"

现场（`logs/auto_debug_20261102.log`）：
```
[15:22:57] 🎧 听牌  5条(剩0张)(别家出过) 南          ← 已听牌（双碰）
[15:23:28] 落地确认：4筒 已生效
[15:23:40] 副露窗口自动跳过（裁决非 ✅推荐）:
           🔔 ⚠️谨慎 可碰: 东（手中3张，东家刚出）→
             📌 碰不改变向听（0），速度上不吃亏 ‖
             ⚠️ 不碰可立直/好型听（向听0）—— 本次碰提速 0，
               只为 1 番役把牌打小，不值得 ‖
             ⚠️ 副露后只剩【役牌】一条役路,别无退路
[15:23:46] 吃/碰权限快照归属戳='1z' ≠ 本张牌 '2s'
           ← 1z = 东 ⇒ 服务器权限快照确实属于这张东
```
手牌反推（与 15:23:47「候选危险度全表 共10张」的 10 种完全吻合）：
    东东东 南南 4筒5筒6筒 7筒8筒9筒 2条 5条5条   = 14 张
    打 2条 ⇒ 东东东 + 南南 + 456筒 + 789筒 + 55条 ⇒ 双碰听 5条/南

要回答的三件事：
  Q1 `_analyze_meld_opportunities` 到底生成了几条主行？明杠那条在不在？
  Q2 碰的裁决 / 明杠的裁决 分别是什么？
  Q3 如果明杠裁决是 ✅，为什么没自动杠（是否被服务器权限剔除）？

用法: python probe_r5807_kan_vs_pon.py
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

spec = importlib.util.spec_from_file_location('zsmj_r587', GUI_FILE)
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


class _Var:
    def __init__(self, v):
        self._v = v

    def get(self):
        return self._v


def build_inst():
    cls = type(GUI)
    inst = cls.__new__(cls)

    class MockTM:
        wind_names = {'east': '东', 'south': '南', 'west': '西',
                      'north': '北'}

        def get_my_position(self):
            return 'west'          # 现场：上家 south / 对家 east / 下家 north

        def get_relative_positions(self):
            return {'self': 'west', 'next': 'north',
                    'opposite': 'east', 'prev': 'south'}

    inst.turn_manager = MockTM()
    inst.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.public_discards = {'east': [], 'south': [], 'west': [],
                            'north': []}
    inst.riichi_players = set()
    inst.is_sanma = False
    inst.player_count = 4
    inst._my_zhenting = False
    inst._server_tingpais = []
    inst.current_dora_indicators = []
    inst._last_drawn_tile = ''
    inst.round_wind_var = _Var('东')      # 东风局 ⇒ 东 = 场风
    inst.player_wind_var = _Var('西')     # 我 = 西家 ⇒ 东是客风，但场风仍是东
    inst.is_dealer_var = _Var(False)
    inst._auto_chi_preferred = None
    inst._get_known_used_counter = lambda pos: None
    inst._get_my_abs_seat_num = lambda: 2      # 0=east 1=south 2=west 3=north
    return inst


# 现场手牌（14 张）
HAND = [T('honor', 1), T('honor', 1), T('honor', 1),      # 东东东
        T('honor', 2), T('honor', 2),                      # 南南
        T('pin', 4), T('pin', 5), T('pin', 6),             # 456筒
        T('pin', 7), T('pin', 8), T('pin', 9),             # 789筒
        T('sou', 2), T('sou', 5), T('sou', 5)]             # 2条 55条

print('=' * 74)
print('r58.7 探针：3 张东 + 别家打第 4 张 —— 碰 vs 大明杠')
print('=' * 74)

inst = build_inst()
inst.player_hands['west'] = list(HAND)

print('\n手牌：' + ' '.join(str(t) for t in HAND))
print('向听 = %s' % inst._calculate_shanten_exact(HAND))

# ══════════════════════════════════════════════════════════════════
# A 副露机会分析：到底生成了几条主行
# ══════════════════════════════════════════════════════════════════
print('\n[A] `_analyze_meld_opportunities(东, east)` 的返回')
advice = inst._analyze_meld_opportunities(T('honor', 1), 0)   # 0 = east（对家）
for i, a in enumerate(advice):
    print('  [%d] %s' % (i, a))

main = [a for a in advice if a.startswith('🔔')]
ck('A1 生成了「可碰: 东」',
   any('可碰' in a and '东' in a for a in main),
   'main=%r' % (main,))
ck('A2 ★生成了「可明杠: 东」（用户问的那条）★',
   any('可明杠' in a for a in main),
   'main=%r' % (main,))
ck('A3 主行至少 2 条（碰 + 明杠）', len(main) >= 2, 'len=%d' % len(main))

print('\n[A2 明细] 每条主行的裁决前缀：')
for a in main:
    _head = a.split(' → ')[0]
    _verdict = ('✅推荐' if '✅' in _head
                else '⚠️谨慎' if '⚠️' in _head
                else '❌不推荐' if '❌' in _head
                else '（无前缀）')
    print('    %-14s %s' % (_verdict, _head))

# ══════════════════════════════════════════════════════════════════
# B 裁决选择的实际路径
# ══════════════════════════════════════════════════════════════════
print('\n[B] `best_advice` 选择路径复现（不打桩服务器权限）')


def _line_op(a):
    if '可碰' in a:
        return 3
    if '可明杠' in a:
        return 5
    if '可加杠' in a:
        return 6
    if '可暗杠' in a:
        return 4
    if '可吃' in a:
        return 2
    return None


def _line_pri(a):
    op = _line_op(a)
    if op in (4, 5, 6):
        return 2
    if op == 3:
        return 1
    return 0


viable = [a for a in main if not a.startswith('🔔 ❌')]
pool = viable if viable else main
_rec_pool = [a for a in pool if a.startswith('🔔 ✅')]
if _rec_pool:
    best = max(_rec_pool, key=_line_pri)
else:
    best = pool[0]
print('  pool = %r' % (pool,))
print('  _rec_pool（✅ 行）= %r' % (_rec_pool,))
print('  best_advice = %s' % best.split(' → ')[0])
print('  best_priority = %d' % _line_pri(best))
print('  recommended = %s' % best.startswith('🔔 ✅'))

ck('B1 ★明杠裁决不是 ✅ ⇒ 落回 pool[0]（碰）★',
   not any(a.startswith('🔔 ✅') and '可明杠' in a for a in main),
   '✅明杠行=%r' % ([a for a in main
                     if a.startswith('🔔 ✅') and '可明杠' in a],))
ck('B2 因为碰在明杠前面 ⇒ 选中碰（日志只留碰的原因）',
   '可碰' in best,
   'best=%r' % (best.split(' → ')[0],))

# ══════════════════════════════════════════════════════════════════
# C 杠的实质代价：杠完还剩什么
# ══════════════════════════════════════════════════════════════════
print('\n[C] 杠东的实质代价')
BIG = GUI._evaluate_big_yaku_strength
_p_before, _r_before = BIG(HAND, False)
# 杠东：东东东 移出暗手 → 1 组杠；暗手剩 10 张
HAND_AFTER_KAN = [t for t in HAND if not (t.suit == 'honor' and t.value == 1)]
_p_after, _r_after = BIG(HAND_AFTER_KAN, True)   # 杠算副露
print('  杠前 pot = %.2f  routes=%r' % (_p_before, _r_before))
print('  杠后 pot = %.2f  routes=%r（暗手 %d 张 + 1 组杠）'
      % (_p_after, _r_after, len(HAND_AFTER_KAN)))
ck('C1 杠前能看见「三暗刻(雏形)」（r58.6 的通道）',
   any('三暗刻' in x for x in _r_before), 'routes=%r' % (_r_before,))
ck('C2 ★杠后三暗刻路线消失（暗刻被杠掉）★',
   not any('三暗刻' in x for x in _r_after), 'routes=%r' % (_r_after,))
ck('C3 杠后 pot 下降', _p_after < _p_before,
   '%.2f → %.2f' % (_p_before, _p_after))

# ══════════════════════════════════════════════════════════════════
# D 对照：没听牌时同一张东，杠的裁决会不会变 ✅
# ══════════════════════════════════════════════════════════════════
print('\n[D] 对照：把 55条 换成 3条4条（拆掉双碰，向听变差）')
HAND2 = [T('honor', 1), T('honor', 1), T('honor', 1),
         T('honor', 2), T('honor', 2),
         T('pin', 4), T('pin', 5), T('pin', 6),
         T('pin', 7), T('pin', 8), T('pin', 9),
         T('sou', 2), T('sou', 3), T('sou', 4)]
inst2 = build_inst()
inst2.player_hands['west'] = list(HAND2)
print('  向听 = %s' % inst2._calculate_shanten_exact(HAND2))
adv2 = inst2._analyze_meld_opportunities(T('honor', 1), 0)
for a in adv2:
    if a.startswith('🔔'):
        print('  %s' % a.split(' → ')[0])

print('\n' + '=' * 74)
if FAILS:
    print('FAIL %d 项：' % len(FAILS))
    for f in FAILS:
        print('  -', f)
    sys.exit(1)
print('全部 PASS')
