# -*- coding: utf-8 -*-
"""r58.36 探针：局内进度 Δ 弃和判据

## 用户口径（2026-11-04）
> 「起手3向听的就设为一定要胡的模式，起手56向听的就直接可以准备弃胡」
> 「以开局拿到的手牌和这局摸到的牌对向听的改变为判断标准」

## 落地
  Δ = 起手向听 − 当前向听            （这局推进了几档）
  lag = 我方出牌数 / Δ               （推一档要几巡）
  lag > FOLD_LAG_RATIO（默认 5.0）且 巡目 >= FOLD_LAG_MIN_TURN（默认 8）
  且（有人立直 或 对手听牌率 >= FOLD_WARN_TP）⇒ 进弃和

## 验什么
  A 记账：起手钉住 / 打过后不覆盖 / 无快照时 progress=None
  B 判据数学：Δ、lag 计算正确；Δ<=0 ⇒ lag=999
  C 威胁条件：无威胁不弃（NEEDS_THREAT=1）
  D 大番豁免优先：_def_big_han ⇒ 不弃
  E 未达巡目门槛 ⇒ 不弃
  F 开关 `ZSMJ_FOLD_LAG=0` ⇒ 完全无行为
  G 既有判据不被打乱（重合时不重复日志、folding 仍为 True）
  H 源码纪律：lag 块在 `_tac_tp` 之后引用（防 NameError）

用法：python -X utf8 .workbuddy/tools/probe_r5836_fold_lag.py
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    'gui_mod', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile

print('=' * 72)
print('r58.36 局内进度 Δ 弃和判据')
print('=' * 72)


sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))
import bb_sim2                                      # noqa: E402
_bb = bb_sim2.BlackBox(mod, GUI)
_G = _bb.app
_G.root.withdraw()


def mk(start=None, turns=0):
    # ★必须用**真实例**★：`_assess_defense_state` 读 turn_manager /
    # round_wind_var 等一大票 UI 状态。第一版用 `GUI.__new__` 造空壳
    # ⇒ 6 条用例全 AttributeError（假红）。
    g = _G
    g.is_sanma = False
    g.riichi_players = set()
    g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g.player_hands = {'east': []}
    # 【r58.56】默认设为**残局**（<= FOLD_LAG_ENDGAME_WALL=18）：
    # lag 整手交枪现在只在残局成立（中盘只做部分防守）。
    # 需要验中盘行为的用例自己显式覆写 tiles_left。
    g.tiles_left = 6
    g.player_count = 4
    # ★立直标记存的是**绝对座位号**，`_riichi_pos_set()` 要过座位映射★
    # 只写 `g.riichi_players = {'south'}` 会映射成空集（E2 假红）。
    # 这里按"我在 0 号位"设定：绝对座位 1 = 下家 = 'south'。
    g._get_my_abs_seat_num = lambda: 0
    g._round_start_shanten = start
    g._round_my_discards = turns
    g._round_lag_logged = 0
    g._round_progress = None
    return g


# ── A. 常数自洽 ──
chk('A1 FOLD_LAG_ON 默认开', mod.FOLD_LAG_ON is True, mod.FOLD_LAG_ON)
chk('A2 RATIO 在 (1,12]', 1 < mod.FOLD_LAG_RATIO <= 12,
    mod.FOLD_LAG_RATIO)
chk('A3 MIN_TURN >= 5', mod.FOLD_LAG_MIN_TURN >= 5, mod.FOLD_LAG_MIN_TURN)
chk('A4 默认需要威胁条件', mod.FOLD_LAG_NEEDS_THREAT is True,
    mod.FOLD_LAG_NEEDS_THREAT)

# ── B. 判据数学（纯函数式复算，与源码同式） ──
def lag_of(start, now, turns):
    d = start - now
    return (float(turns) / d) if d > 0 else 999.0


chk('B1 起手4→现在2，10巡 ⇒ lag=5.0',
    abs(lag_of(4, 2, 10) - 5.0) < 1e-9, lag_of(4, 2, 10))
chk('B2 起手5→现在4，10巡 ⇒ lag=10（超过 5）',
    lag_of(5, 4, 10) > mod.FOLD_LAG_RATIO, lag_of(5, 4, 10))
chk('B3 起手5→现在1，8巡 ⇒ lag=2（不算追不上）',
    lag_of(5, 1, 8) < mod.FOLD_LAG_RATIO, lag_of(5, 1, 8))
# 手牌（普通散牌，无大番路线 —— 否则 `_def_big_han` 会正确豁免弃和）
hand = [MT('man', 1), MT('man', 4), MT('man', 6), MT('man', 9),
        MT('pin', 2), MT('pin', 5), MT('pin', 8),
        MT('sou', 3), MT('sou', 5), MT('sou', 8),
        MT('honor', 1), MT('honor', 5), MT('honor', 7)]

# ★B4/B5 必须是"实跑产品"而不是复算★ 第一版只写了 `lag_of()` 复算式，
# 而 M6 把产品改成 `else 0.0` 时复算式不变 ⇒ SURVIVED（假绿）。
# 这里直接跑 `_assess_defense_state`，Δ=0 与 Δ<0 都必须**触发**弃和
# （lag=999 远超阈值）。写死 0.0 会让它不触发 ⇒ 必红。
def fold_with(start, now, turns, riichi=True, tl=6):
    g = mk(start, turns)
    g._round_progress = {'start': start, 'now': now,
                        'delta': start - now, 'turns': turns,
                        'lag': 999.0}
    g.riichi_players = {1} if riichi else set()
    # 【r58.56】`tiles_left` 必须落在残局（<= FOLD_LAG_ENDGAME_WALL）才允许
    # lag 整手交枪 —— 中盘只做部分防守（r57.83 用户口径）。
    # 旧版这里写死 30（中盘）⇒ 新口径下不交枪，B4/B5 必须改成残局才成立。
    g.tiles_left = tl
    try:
        _t, _f, _w = g._assess_defense_state(hand, max(0, now))
        return _f
    except Exception as e:
        return 'ERR:%r' % (e,)


chk('B4 Δ=0（一档没推进）⇒ 残局触发弃和',
    fold_with(3, 3, 12) is True, fold_with(3, 3, 12))
chk('B5 Δ<0（越打越远）⇒ 残局触发弃和',
    fold_with(2, 3, 12) is True, fold_with(2, 3, 12))

# 【r58.56 新增】中盘同一手牌**不许**整手交枪（残局门槛）
chk('B6 Δ=0 但牌山剩 30 张（中盘）⇒ 不交枪',
    fold_with(3, 3, 12, tl=30) is False, fold_with(3, 3, 12, tl=30))
chk('B7 lag 超阈值但牌山剩 44 张 ⇒ 不交枪',
    fold_with(2, 3, 12, tl=44) is False, fold_with(2, 3, 12, tl=44))

# 【r58.56 新增】威胁必须是真实立直，听牌率估计不算
def fold_no_riichi(start, now, turns, tl=6):
    g = mk(start, turns)
    g._round_progress = {'start': start, 'now': now,
                        'delta': start - now, 'turns': turns,
                        'lag': 999.0}
    g.riichi_players = set()
    g.tiles_left = tl
    try:
        _t, _f, _w = g._assess_defense_state(hand, max(0, now))
        return _f
    except Exception as e:
        return 'ERR:%r' % (e,)


chk('B8 无人立直 + lag 超阈值（残局）⇒ 不交枪',
    fold_no_riichi(3, 3, 12) is False, fold_no_riichi(3, 3, 12))

# ── C. 源码结构：lag 块必须在 _tac_tp 之后 ──
src = io.open(os.path.join(ROOT, '日麻记牌器增强版.py'),
              encoding='utf-8').read()

# ── C0g/C0h. 把 M4/M4b 类变异变成"可杀" ──
# M4（MIN_TURN=999）：用 turns 略小于/恰等于门槛的两点做行为对照，
# 若门槛被改成 999，第二点会从"触发"变"不触发" ⇒ 必红。
# 前提是**别让 r57.83 的有立直残局分支抢先**，所以这里用向听 1
# （r57.83 只在 shanten>=2 时整手交枪）。
def _mk2(turns, sh=1):
    gg = mk(start=sh, turns=turns)
    gg._round_progress = {'start': sh, 'now': sh, 'delta': 0,
                          'turns': turns, 'lag': 999.0}
    gg.riichi_players = {1}
    gg.tiles_left = 6
    return gg


def _fold2(turns, sh=1):
    gg = _mk2(turns, sh)
    try:
        _a, _b, _c = gg._assess_defense_state(hand, sh)
        return _b
    except Exception as e:
        return 'ERR:%r' % (e,)


# ★用**写死的 8/10**，不用 `mod.FOLD_LAG_MIN_TURN`★
# 旧版取 `mod.FOLD_LAG_MIN_TURN ± k` ⇒ 变异器把常量改成 999 后，
# 探针跟着改成 998/1001，两点仍然成立 ⇒ M4 SURVIVED（假绿）。
chk('C0g turns=7 < MIN_TURN(8) ⇒ 不因 lag 弃和',
    _fold2(7) is False, 'turns=7')
chk('C0h turns=10 >= MIN_TURN(8) ⇒ 残局仍因 lag 弃和',
    _fold2(10) is True, 'turns=10')
chk('C0i MIN_TURN 仍为 8（防常量漂移）',
    int(mod.FOLD_LAG_MIN_TURN) == 8, int(mod.FOLD_LAG_MIN_TURN))
chk('C0j MIN_TURN 不至于 >12（否则该判据在中盘永不生效）',
    int(mod.FOLD_LAG_MIN_TURN) <= 12, int(mod.FOLD_LAG_MIN_TURN))

# ★M4b 的区分点：中盘（tiles_left=25）必须**不**交枪★
# 若 `_endgame` 被改成恒真，中盘也会交枪 ⇒ 必红。
def _fold_mid(tl):
    gg = mk(start=1, turns=10)
    gg._round_progress = {'start': 1, 'now': 1, 'delta': 0,
                          'turns': 10, 'lag': 999.0}
    gg.riichi_players = {1}
    gg.tiles_left = tl
    try:
        _a, _b, _c = gg._assess_defense_state(hand, 1)
        return _b
    except Exception as e:
        return 'ERR:%r' % (e,)


# ★M4b（`_endgame = True`）在行为层是**等价变异**★：中盘那手会被
# r57.83 的"有立直 + 向听>=2"分支先行捕获，改 `_endgame` 不改变结果。
# 只能用源码级断言守"残局门槛确实在算"。
_lb_src = src[src.index('_lag_fold = False'):src.index('        folding = False')]
chk('C0k2 _endgame 不是恒真（残局门槛真的在比较牌山）',
    '_endgame = True' not in _lb_src and '_tl_lag' in _lb_src, 'ok')
chk('C0k 牌山剩 25 张（中盘）⇒ lag 不交枪（残局门槛生效）',
    _fold_mid(25) is False, 'tl=25')
chk('C0l 牌山剩 6 张（残局）⇒ lag 交枪（对照）',
    _fold_mid(6) is True, 'tl=6')


# ── C0. lag 分支的**独立可测性**（r58.56） ──
# 事实：`fold=True` 在"有立直 + 残局 + 向听>=2"下会被 r57.83 那条独立分支
# 捕获，lag 分支根本轮不到 ⇒ 行为级探针测不到它，只能再加源码级结构断言，
# 否则 M1/M4/M6 类变异全部 SURVIVED（假绿）。
_lagblk = src[src.index('_lag_fold = False'):src.index('        folding = False')]
chk('C0a lag 分支用 `and _endgame` 收口（残局才交枪）',
    'and _endgame:' in _lagblk, 'ok')
chk('C0b _endgame 由 FOLD_LAG_ENDGAME_WALL 计算',
    'FOLD_LAG_ENDGAME_WALL' in _lagblk, 'ok')
chk('C0c 中盘明确走"暂缓"留痕分支',
    '进度弃和暂缓' in _lagblk, 'ok')
chk('C0d MIN_TURN 门仍由 FOLD_LAG_MIN_TURN 控制',
    'FOLD_LAG_MIN_TURN' in _lagblk, 'ok')
chk('C0e Δ<=0 时 lag 取 999（视为无穷，不是 0）',
    'else 999.0' in _lagblk, 'ok')
chk('C0f 威胁只取 riichi_pos（不含 _tac_tp）',
    '_tac_tp' not in _lagblk.split('_threat = ')[-1][:120], 'ok')

_i_tac = src.index('        _tac_tp = None')
_i_lag = src.index('_lag_fold = False')
chk('C1 lag 块在 _tac_tp 定义之后（防 NameError）', _i_lag > _i_tac,
    (_i_tac, _i_lag))
chk('C2 lag 块在 _assess_defense_state 内',
    src.index('def _assess_defense_state') < _i_lag
    < src.index('def _evaluate_safety'), 'ok')
chk('C3 有 NEEDS_THREAT 分支',
    'if (not FOLD_LAG_NEEDS_THREAT) or _threat:' in src, 'ok')
chk('C4 大番豁免优先（_def_big_han 挡住 lag）',
    'if FOLD_LAG_ON and not _def_big_han:' in src, 'ok')
chk('C5 差距日志有 lag 数值', 'lag=%.1f > %.1f' in src, 'ok')
# ★C6 这条是本次踩到的真坑★ 我把 lag 块插到了 `_def_big_han = False`
# **之前** ⇒ 块内 `if FOLD_LAG_ON and not _def_big_han:` 抛 NameError ⇒
# 被外层 `except Exception` 吞掉 ⇒ **判据静默失效，探针 E2 才发现**。
# 结构断言：lag 块必须在 `_def_big_han = False` 之后。
_i_big = src.index('_def_big_han = False')
chk('C6 lag 块在 _def_big_han 赋值之后（防 NameError 被吞）',
    src.index('_lag_fold = False') > _i_big, (src.index('_lag_fold = False'),
                                               _i_big))
# ★C7 更硬的一条★ lag 块里引用的每个局部名，都必须在它**之前**出现过。
_lag_blk = src[src.index('_lag_fold = False'):src.index('        folding = False')]
for _need in ('_tac_tp', '_def_big_han', 'riichi_pos'):
    chk('C7 lag 块引用的 %s 已在其前定义' % _need,
        src.index(_need + ' = ') < src.index('_lag_fold = False')
        if (_need + ' = ') in src else _need in _lag_blk,
        _need)

# ── D. 起手钉住逻辑（源码级） ──
chk('D1 起手只钉一次（is None 且 未出过牌 且 13 张）',
    "getattr(self, '_round_start_shanten', None) is None" in src
    and "int(getattr(self, '_round_my_discards', 0) or 0) == 0" in src
    and "== 13:" in src, 'ok')
chk('D2 巡目以舍牌区为准（取大）',
    'if _riv_n > _turns:' in src, 'ok')
chk('D3 新局重置三个字段',
    'self._round_start_shanten = None' in src
    and 'self._round_lag_logged = 0' in src, 'ok')
# ★D4 新局重置必须落在"新局开始"那段里★ 第一版只查字符串存在，
# 而 `__init__` 里也有同名字符串 ⇒ M10 删掉新局重置仍然 PASS（假绿）。
# `__init__` 里也有同名字符串 ⇒ 必须取**新局分支附近**那一次
_i_newround = src.index('🧹 [雀魂] 新局开始，已清空舍牌记录')
_near = min((i for i in range(len(src))
             if src.startswith('self._round_start_shanten = None', i)),
            key=lambda i: abs(i - _i_newround))
chk('D4 新局重置在"新局开始"分支内（前后 3000 字内）',
    abs(_near - _i_newround) < 3000, abs(_near - _i_newround))

# ── E. 实际调用 _assess_defense_state，确认不抛 + folding 类型正确 ──
g = mk(start=5, turns=10)
g._round_progress = {'start': 5, 'now': 4, 'delta': 1, 'turns': 10,
                     'lag': 10.0}

try:
    _th, _fold, _wp = g._assess_defense_state(hand, 4)
    chk('E1 无威胁时 lag 不触发弃和（NEEDS_THREAT=1）', _fold is False,
        'fold=%s threats=%d' % (_fold, len(_th)))
except Exception as e:
    chk('E1 无威胁时 lag 不触发弃和（NEEDS_THREAT=1）', False, repr(e))

# 有立直 + lag 超阈值 ⇒ 应弃
g2 = mk(start=5, turns=10)
g2._round_progress = {'start': 5, 'now': 4, 'delta': 1, 'turns': 10,
                      'lag': 10.0}
g2.riichi_players = {1}
try:
    _th2, _fold2, _wp2 = g2._assess_defense_state(hand, 4)
    chk('E2 有人立直 + lag 超阈值 + 残局 ⇒ 弃和', _fold2 is True, _fold2)
except Exception as e:
    chk('E2 有人立直 + lag 超阈值 ⇒ 弃和', False, repr(e))

# 有人立直但 lag 未超 ⇒ 由既有判据决定（向听 4 + 残局才弃）
g3 = mk(start=5, turns=8)
g3._round_progress = {'start': 5, 'now': 1, 'delta': 4, 'turns': 8,
                      'lag': 2.0}
g3.riichi_players = {1}
g3.tiles_left = 60
try:
    _th3, _fold3, _wp3 = g3._assess_defense_state(hand, 1)
    chk('E3 中盘 lag 正常 ⇒ 不因 lag 弃和', _fold3 is False, _fold3)
except Exception as e:
    chk('E3 中盘 lag 正常 ⇒ 不因 lag 弃和', False, repr(e))

# ── F. 未达巡目门槛 ⇒ 不触发 ──
g4 = mk(start=5, turns=3)
g4._round_progress = {'start': 5, 'now': 4, 'delta': 1, 'turns': 3,
                      'lag': 3.0}
g4.riichi_players = {1}
g4.tiles_left = 60
try:
    _th4, _fold4, _wp4 = g4._assess_defense_state(hand, 4)
    chk('F1 巡目 < MIN_TURN ⇒ lag 不触发', _fold4 is False, _fold4)
except Exception as e:
    chk('F1 巡目 < MIN_TURN ⇒ lag 不触发', False, repr(e))

# ── G. 开关关闭 ⇒ 不触发 ──
_old = mod.FOLD_LAG_ON
try:
    mod.FOLD_LAG_ON = False
    g5 = mk(start=5, turns=12)
    g5._round_progress = {'start': 5, 'now': 4, 'delta': 1, 'turns': 12,
                          'lag': 12.0}
    g5.riichi_players = {1}
    g5.tiles_left = 60
    try:
        _th5, _fold5, _wp5 = g5._assess_defense_state(hand, 4)
        chk('G1 开关关闭 ⇒ 不因 lag 弃和', _fold5 is False, _fold5)
    except Exception as e:
        chk('G1 开关关闭 ⇒ 不因 lag 弃和', False, repr(e))
finally:
    mod.FOLD_LAG_ON = _old

# ── H. progress 为空 ⇒ 零行为 ──
g6 = mk(start=None, turns=0)
g6._round_progress = None
g6.riichi_players = {1}
g6.tiles_left = 60
try:
    _th6, _fold6, _wp6 = g6._assess_defense_state(hand, 4)
    chk('H1 无 progress ⇒ lag 不参与', _fold6 is False, _fold6)
except Exception as e:
    chk('H1 无 progress ⇒ lag 不参与', False, repr(e))

print('-' * 72)
print('失败项：%s' % (' / '.join(FAILS) if FAILS else '无'))
sys.exit(1 if FAILS else 0)
