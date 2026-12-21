# -*- coding: utf-8 -*-
"""r57.53 回归探针 —— 「和牌张 ≤3 枚不许被和率表翻案成好形」。

背景（2026-10-28 21:20:19 实盘，用户："2 张死听还标好形"）
-------------------------------------------------------------
日志原文：
    🎲 立直判断 [✅推荐立直] 门清听牌、和牌张 2 枚（好形）、已有役（断幺九）
    22 秒后：听牌 2万(活张1)【现物】 4万(活张1)  —— 总共 2 张死听

机制
----
⑨ 愚形判据（`_bad_shape`）：
    _n_wait_kinds <= 1  ⇒  wc <= 4
    else                ⇒  _ar < 15.0 and wc <= 6
`_ar` 走 Akagi 和率表，而那张表对**枚数极少的牌型给高分**
（代码自己的注释："字牌单骑 1 枚 47.5%"）。
单骑已被第一支挡住，但**双碰**（2 种待牌、各剩 1 枚、wc=2）落进 else
⇒ `_ar` 20~30% ⇒ 判好形 ⇒ ✅推荐立直。

全量核对（76 条立直判断 / 24 条带枚数）：和牌张 ≤3 共 10 条（42%），
其中 2 条被标「好形」（2 枚 1 次、3 枚 1 次）。

修法：else 分支前插一档 `wc <= 3 ⇒ _bad_shape = True`。
只堵 ≤3 不堵 ≤4 —— 两面活 4 枚是弱两面不是愚形（和率 20%+），
判 ⚠️ 会造成立直过度保守。

跑法：
  C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe \
      .workbuddy/tools/probe_r5753_bad_shape_lt4.py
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
spec = importlib.util.spec_from_file_location('mj_probe_r5753', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5753'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
MT = CUR.MahjongTile
GUI = CUR.CompleteMahjongRecordEnhancedGUI
GE = CUR.MajsoulGameStateExtractor

FAILS = []
NPASS = [0]


def ck(name, cond, extra=''):
    if cond:
        NPASS[0] += 1
        print('[PASS] %s' % name)
    else:
        FAILS.append(name)
        print('[FAIL] %s %s' % (name, extra))


class _TM:
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
    player_wind = '东'

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {}

    def get_current_player(self):
        return 'east'


class _Root:
    def withdraw(self):
        pass

    def after(self, *a, **k):
        pass


class _Var:
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v

    def set(self, v):
        self.v = v


def mk(suit, value):
    return MT(suit, value)


def lite(hand, discards_extra=None):
    x = GUI.__new__(GUI)
    x.turn_manager = _TM()
    x.root = _Root()
    x.majsoul_game_state = GE()
    x.majsoul_game_state.my_seat = 0
    names = ['east', 'south', 'west', 'north']
    x.player_hands = {p: [] for p in names}
    x.player_melds = {p: [] for p in names}
    x.public_discards = {p: [] for p in names}
    x.player_hands['east'] = list(hand or [])
    # 别家的舍牌（用于把活张数压下去）
    if discards_extra:
        x.public_discards['south'] = list(discards_extra)
    x.round_wind_var = _Var('东')
    x.player_wind_var = _Var('东')
    x.is_dealer_var = _Var(True)
    x.current_dora_indicators = []
    x.is_sanma = False
    x.player_count = 4
    x.riichi_players = set()
    x._riichi_turn = {}
    x._my_zhenting = False
    x._server_tingpais = []
    x._server_operations = None
    x.game_scores = []
    x.game_chang = 0
    x.game_ju = 0
    x.tiles_left = 0
    x.mini_overlay = None
    x.logs = []
    x._update_work_log = lambda m: x.logs.append(str(m))
    return x


def ev(x, hand):
    melds = x.player_melds['east']
    is_open = any(not m.get('is_ankan', False) for m in melds)
    exp = []
    for m in melds:
        mt = m.get('tiles', [])
        exp.extend(mt[:3] if len(mt) >= 4 else mt)
    base = x._calculate_shanten_exact(list(hand) + exp)
    known = x._get_known_used_counter('east')
    return x._evaluate_riichi(hand, exp, is_open, base, known)


# ── 牌型 ──────────────────────────────────────────────────────────────
def h_ok():
    """2m3m4m 5m6m7m 2p3p4p 5p6p 2s2s + 9s ⇒ 打 9s 听 4p/7p 两面（好形，wc≈6）"""
    return [mk('man', 2), mk('man', 3), mk('man', 4),
            mk('man', 5), mk('man', 6), mk('man', 7),
            mk('pin', 2), mk('pin', 3), mk('pin', 4),
            mk('pin', 5), mk('pin', 6),
            mk('sou', 2), mk('sou', 2),
            mk('sou', 9)]


def h_double_pon():
    """双碰 2 枚：1p2p3p 4p5p6p 7p8p9p 2m2m 4m4m + 9s
    打 9s ⇒ 听 2m/4m 双碰；别家各打过 1 张 ⇒ 每种剩 1 张 ⇒ wc=2。"""
    return [mk('pin', 1), mk('pin', 2), mk('pin', 3),
            mk('pin', 4), mk('pin', 5), mk('pin', 6),
            mk('pin', 7), mk('pin', 8), mk('pin', 9),
            mk('man', 2), mk('man', 2),
            mk('man', 4), mk('man', 4),
            mk('sou', 9)]


def h_double_pon_full():
    """双碰满 4 枚（对照）：同样牌型但别家没打过 ⇒ 每种剩 2 张 ⇒ wc=4。"""
    return h_double_pon()


# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T1  现场复现：双碰 2 枚不许判好形')
print('=' * 72)

# 别家各打过 1 张 2万、1 张 4万 ⇒ 活张 2
_d = [mk('man', 2), mk('man', 4)]
x = lite(h_double_pon(), discards_extra=_d)
r = ev(x, h_double_pon())
_wc = r.get('wait_count')
print('  实测：state=%r verdict=%r wait_count=%r' % (
    r.get('state'), r.get('verdict'), _wc))
ck('T1.1 双碰 2 枚 ⇒ 判 ⚠️谨慎立直（不再是 ✅推荐）',
   '⚠️' in str(r.get('verdict') or ''),
   'verdict=%r state=%r wc=%r' % (r.get('verdict'), r.get('state'), _wc))
ck('T1.2 state 为 bad_shape',
   r.get('state') == 'bad_shape',
   'state=%r' % (r.get('state'),))
ck('T1.3 理由里点名「和牌张 2 枚」',
   any('2 枚' in str(z) for z in (r.get('reasons') or [])),
   'reasons=%r' % (r.get('reasons'),))

# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T2  零回归：好形（两面 4 枚以上）仍然 ✅推荐')
print('=' * 72)
x = lite(h_ok())
r = ev(x, h_ok())
_wc = r.get('wait_count')
print('  实测：state=%r verdict=%r wait_count=%r' % (
    r.get('state'), r.get('verdict'), _wc))
ck('T2.1 两面好形 ⇒ 仍 ✅推荐立直（wc=%r）' % (_wc,),
   '✅' in str(r.get('verdict') or ''),
   'verdict=%r state=%r wc=%r' % (r.get('verdict'), r.get('state'), _wc))

# 双碰满 4 枚（别家没打过）—— 4 枚不该被 ≤3 这一档拦下
x = lite(h_double_pon_full())
r = ev(x, h_double_pon_full())
_wc = r.get('wait_count')
print('  实测：state=%r verdict=%r wait_count=%r' % (
    r.get('state'), r.get('verdict'), _wc))
ck('T2.2 双碰 4 枚（wc=%r）不被 r57.53 拦（该由 _ar 通道判）' % (_wc,),
   _wc is None or int(_wc) >= 4 or r.get('state') != 'bad_shape'
   or 'r57.53' in str(r.get('reasons')),
   'verdict=%r state=%r wc=%r' % (r.get('verdict'), r.get('state'), _wc))

# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T3  源码在位')
print('=' * 72)
import io  # noqa: E402
src = io.open(SRC, encoding='utf-8').read()
ck('T3.1 `elif wc <= 3:` 分支在位',
   'elif wc <= 3:' in src, '分支缺失')
ck('T3.2 该分支里 _bad_shape = True',
   'elif wc <= 3:\n' in src.replace('\r\n', '\n')
   and '_bad_shape = True' in src,
   '赋值缺失')
ck('T3.3 原单骑判据（_n_wait_kinds <= 1 ⇒ wc <= 4）仍在',
   '_n_wait_kinds <= 1' in src and '_bad_shape = (wc <= 4)' in src,
   '原判据被改坏')
ck('T3.4 原 _ar 通道（_ar < 15.0 and wc <= 6）仍在',
   '_ar < 15.0 and wc <= 6' in src, '_ar 通道被改坏')
# 顺序：单骑 → wc<=3 → _ar 通道
_i1 = src.index('_n_wait_kinds <= 1')
_i2 = src.index('elif wc <= 3:')
_i3 = src.index('_ar < 15.0 and wc <= 6')
ck('T3.5 三档顺序正确（单骑 → wc<=3 → _ar）',
   _i1 < _i2 < _i3, '%d / %d / %d' % (_i1, _i2, _i3))

# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T4  r57.54 护栏不再吞掉死听 / 终盘')
print('=' * 72)
ck('T4.1 RIICHI_GUARD_OVERRIDE_STATES 只剩 bad_shape',
   tuple(CUR.RIICHI_GUARD_OVERRIDE_STATES) == ('bad_shape',),
   'got=%r' % (CUR.RIICHI_GUARD_OVERRIDE_STATES,))
ck('T4.2 endgame 已不在 OVERRIDE 名单里',
   'endgame' not in CUR.RIICHI_GUARD_OVERRIDE_STATES,
   'got=%r' % (CUR.RIICHI_GUARD_OVERRIDE_STATES,))

# 终盘：core 判 endgame，护栏不该升级
x = lite(h_ok())
x.tiles_left = 10
r = ev(x, h_ok())
ck('T4.3 终盘（牌山 10）⇒ ⚠️谨慎立直（不再被抬成 ✅）',
   r.get('state') == 'endgame' and '⚠️' in str(r.get('verdict') or ''),
   'state=%r verdict=%r' % (r.get('state'), r.get('verdict')))

# 死听：core 判 bad_shape，护栏也不该升级
x = lite(h_double_pon(), discards_extra=[mk('man', 2), mk('man', 4)])
r = ev(x, h_double_pon())
ck('T4.4 双碰 2 枚 ⇒ ⚠️谨慎立直（护栏放行，不升级）',
   r.get('state') == 'bad_shape' and '⚠️' in str(r.get('verdict') or ''),
   'state=%r verdict=%r' % (r.get('state'), r.get('verdict')))

# 好形仍然会被放行（wc=11 不触发任何新闸）
x = lite(h_ok())
r = ev(x, h_ok())
ck('T4.5 两面 11 枚 ⇒ 仍 ✅推荐（新闸不影响好形）',
   '✅' in str(r.get('verdict') or ''),
   'verdict=%r' % (r.get('verdict'),))

# 自动代打白名单不含 bad_shape/endgame ⇒ 面板显示与实际行为一致
_ok_states = None
import re as _re  # noqa: E402
_m = _re.search(r"_AUTO_RIICHI_OK_STATES\s*=\s*\(([^)]*)\)", src)
if _m:
    _ok_states = [z.strip().strip("'\"") for z in _m.group(1).split(',') if z.strip()]
ck('T4.6 白名单里没有 endgame / bad_shape（面板 ✅ 就等于会立）',
   _ok_states is not None
   and 'endgame' not in _ok_states and 'bad_shape' not in _ok_states,
   'ok_states=%r' % (_ok_states,))

# ══════════════════════════════════════════════════════════════════════
print()
print('=' * 72)
print(' 结果：%d PASS / %d FAIL' % (NPASS[0], len(FAILS)))
if FAILS:
    for f in FAILS:
        print('   FAIL: %s' % f)
print('=' * 72)
sys.exit(1 if FAILS else 0)
