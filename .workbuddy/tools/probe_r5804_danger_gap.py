# -*- coding: utf-8 -*-
"""r58.4 探针：危险度只差 1~2 档，不许换掉听牌 / 活待

用户原话（2026-11-02 13:25）：
    "那个听三万根本不该打出去的，5条就剩一张还是振听的，应该听3万不改的"

实锤（logs/auto_debug_20261102.log，同一局连续两手）：

  ① 13:24:02  七对子 6 对 + 单张 {5条, 3万}，两种切法都保听牌
     [DEFENSE] 候选危险度全表(阈值8, 共8张)：北:9 5筒:9 **5条:8** 7条:8
               **3万:7** 8万:2 2条:2 1条:0
     [UKEIRE]  拦下跨守门线候选 5条（危险度 8 已超阈值 8，而 Top1 3万
               危险 7 在安全区）⇒ 守门优先，不换
     [AUTO]    🎧 听牌 5条(振听)(活张1)   ← 用活待换了振听死待
     ⇒ 病根在 `_apply_wait_quality_rerank` 的分档 key
       `1 if danger >= 阈值 else 0`：8 vs 7 被判成"危险 vs 安全"

  ② 13:24:33  终盘牌山剩 7 张 ⇒ 守门阈值降到 **6**
     [DEFENSE] 保向听组全是危险牌(9条/7万)且**全候选都危险**
               ⇒ 保持危险度升序（最不危险打头）
     [TRACE]   排序 9条 → 危险守门 **2条**
     [GUARD]   守门漏：阈值6 但 Top1 危险 6（最安全候选 6）
     ⇒ 为 1 档危险（7 vs 6）把听牌拆成 1 向听。
       r57.87 后置闸门本该拦，但 r57.87b 用
       `danger >= 阈值 and danger > Top1` ⇒ `7>=6 and 7>6` 成立 ⇒ 跳过

改法：新增纯函数 `_danger_gap_veto(d_cand, d_best, thr)`
     = 候选越过守门线 且 (d_cand - d_best) >= DANGER_GAP_MIN(默认 4)
  ① `_apply_wait_quality_rerank` 分档 → `_danger_gap_veto(dv, 组内最安全, thr)`
  ② r57.87b 判据 → `_danger_gap_veto(d_r, Top1危险, _apply)`

★为什么 ② 不能直接用既有的 `_danger_lift_veto`★：
  它的 thr 就是 `_apply`，而已听牌时 `_apply = max(_t+1, _EXTREME_VETO=10)`，
  判据变成 `danger >= 11` **恒不成立** ⇒ r57.87b 的原始保护被静默关死
  （纪律 #13 同型陷阱：判据被算术写死成恒 False）。

断言：
  A `_danger_gap_veto` 纯函数（含 thr=10 的边界，这是本次最大的坑）
  B r57.87b 原始保护仍在（危险 10 vs 0 ⇒ 守门说了算，闸门不许顶回）
  C 差 1 档 ⇒ 闸门放行（同一手牌，只把危险度改成 7 vs 6 ⇒ 行为翻转）
  D `ZSMJ_DANGER_GAP_GUARD=0` 回旧口径（差 1 档也拦）
  E 默认值：DANGER_GAP_GUARD=True / DANGER_GAP_MIN=4

用法: python probe_r5804_danger_gap.py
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

spec = importlib.util.spec_from_file_location('zsmj_r584', GUI_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

import bb_sim2  # noqa: E402

app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app
MT = mod.MahjongTile

FAILS = []


def T(s, v):
    return MT(s, v)


def ck(name, cond, detail=''):
    if cond:
        print('  ✅ %s' % name)
    else:
        print('  ❌ %s  %s' % (name, detail))
        FAILS.append(name)


POS = ('east', 'south', 'west', 'north')
_SEAT_IDX = {p: i for i, p in enumerate(POS)}


def fresh():
    my = GUI.turn_manager.get_my_position()
    GUI.public_discards = {p: [] for p in POS}
    GUI.player_melds = {p: [] for p in POS}
    try:
        GUI.riichi_players = set()
    except Exception:
        pass
    GUI.current_dora_indicators = []
    GUI._last_candidates = []
    return my


def run_core(hand, discards=None, riichi=None, tiles_left=45):
    my = fresh()
    if discards:
        for p, ts in discards.items():
            GUI.public_discards[p] = list(ts)
    if riichi:
        GUI.riichi_players = set(_SEAT_IDX[p] for p in riichi if p in _SEAT_IDX)
    try:
        GUI.tiles_left = tiles_left
    except Exception:
        pass
    GUI.player_hands[my] = list(hand)
    GUI._analysis_hand_snapshot = tuple(
        sorted((t.suit, t.value) for t in hand))
    GUI._last_candidates = []
    GUI._smart_discard_analysis_core()
    return list(getattr(GUI, '_last_candidates', None) or [])


def sh_of(c):
    v = c.get('exact_shanten_after')
    if v is None:
        v = c.get('shanten_after')
    return v


def find(cands, suit, val):
    for c in cands:
        t = c.get('tile')
        if t is not None and t.suit == suit and t.value == val:
            return c
    return None


print('=' * 74)
print('r58.4 探针：危险度只差 1~2 档，不许换掉听牌 / 活待')
print('=' * 74)
print('DANGER_GAP_GUARD =', mod.DANGER_GAP_GUARD,
      '/ DANGER_GAP_MIN =', mod.DANGER_GAP_MIN)

# ══════════════════════════════════════════════════════════════════
# A 纯函数
# ══════════════════════════════════════════════════════════════════
print('\n[A] `_danger_gap_veto(d_cand, d_best, thr)` 纯函数')
v = GUI._danger_gap_veto

ck('A1 危险 8 vs 7，阈值 8 ⇒ 不拦（13:24:02 那手）',
   v(8, 7, 8) is False, 'got %r' % (v(8, 7, 8),))
ck('A2 危险 7 vs 6，阈值 6 ⇒ 不拦（13:24:33 那手）',
   v(7, 6, 6) is False, 'got %r' % (v(7, 6, 6),))
ck('A3 ★危险 10 vs 0，阈值 10 ⇒ 仍然拦★（r57.87b 原始保护）',
   v(10, 0, 10) is True, 'got %r' % (v(10, 0, 10),))
ck('A4 危险 10 vs 0，阈值 8 ⇒ 拦',
   v(10, 0, 8) is True, 'got %r' % (v(10, 0, 8),))
ck('A5 危险 7 vs 0，阈值 8 ⇒ 不拦（未越过守门线，守门没参与）',
   v(7, 0, 8) is False, 'got %r' % (v(7, 0, 8),))
ck('A6 危险 9 vs 5，阈值 8 ⇒ 拦（差 4 档 = 门槛）',
   v(9, 5, 8) is True, 'got %r' % (v(9, 5, 8),))
ck('A7 危险 9 vs 6，阈值 8 ⇒ 不拦（差 3 档 < 门槛）',
   v(9, 6, 8) is False, 'got %r' % (v(9, 6, 8),))
ck('A8 阈值 0（守门没启用）⇒ 不拦',
   v(10, 0, 0) is False, 'got %r' % (v(10, 0, 0),))
ck('A9 参照比候选还危险（差为负）⇒ 不拦',
   v(6, 9, 6) is False, 'got %r' % (v(6, 9, 6),))

# 【r65.00】有人立直 + Top1 已是真安全牌（危<=2）⇒ 用差距判据，不再要求越线
ck('A10 r65 安全牌(危1) vs 危6、阈9 ⇒ 拦（12-06 11:36 实锤）',
   v(6, 1, 9, safe_top=True) is True, 'got %r' % (v(6, 1, 9, safe_top=True),))
ck('A11 r65 未传 safe_top ⇒ 旧行为不拦（层间兼容）',
   v(6, 1, 9) is False, 'got %r' % (v(6, 1, 9),))
ck('A12 r65 差距不足（危4 vs 危1、差3）⇒ 不拦',
   v(4, 1, 9, safe_top=True) is False, 'got %r' % (v(4, 1, 9, safe_top=True),))
ck('A13 r65 差1档（危7 vs 危6）⇒ 不拦',
   v(7, 6, 9, safe_top=True) is False, 'got %r' % (v(7, 6, 9, safe_top=True),))
ck('A14 r65 守门未启用（thr=0）⇒ 不拦',
   v(10, 0, 0, safe_top=True) is False, 'got %r' % (v(10, 0, 0, safe_top=True),))
ck('A15 r65 向听1 用门槛2：危3 vs 危1 ⇒ 拦',
   v(3, 1, 9, base_shanten=1, safe_top=True) is True,
   'got %r' % (v(3, 1, 9, base_shanten=1, safe_top=True),))
ck('A16 r65 听牌用门槛4：危3 vs 危1 ⇒ 不拦',
   v(3, 1, 9, base_shanten=0, safe_top=True) is False,
   'got %r' % (v(3, 1, 9, base_shanten=0, safe_top=True),))
_src_txt = open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read()
ck('A17 r65 常量默认 2、回滚名', mod.DANGER_SAFE_TOP_MAX == 2
   and "ZSMJ_DANGER_SAFE_TOP_MAX', '2'" in _src_txt)

# ══════════════════════════════════════════════════════════════════
# B / C / D 端到端：同一手牌，只改危险度 ⇒ 行为必须翻转
# ══════════════════════════════════════════════════════════════════
# 11:42:34 那手（probe_r5787_conflict C1 的原型）：
#   45m 234p 123s 6s 白白白 发发 = 14 张
#   打 6s ⇒ 听牌（3m/6m）；打 1s ⇒ 1 向听
HAND = [T('man', 4), T('man', 5),
        T('pin', 2), T('pin', 3), T('pin', 4),
        T('sou', 1), T('sou', 2), T('sou', 3), T('sou', 6),
        T('honor', 5), T('honor', 5), T('honor', 5),
        T('honor', 6), T('honor', 6)]

_CLS = type(GUI)
_ORIG_DANGER = _CLS.__dict__.get('_danger_of_result')
_ORIG_GUARD = _CLS.__dict__.get('_apply_danger_guard')


def _restore():
    if _ORIG_DANGER is not None:
        setattr(_CLS, '_danger_of_result', _ORIG_DANGER)
    else:
        try:
            delattr(_CLS, '_danger_of_result')
        except Exception:
            pass
    if _ORIG_GUARD is not None:
        setattr(_CLS, '_apply_danger_guard', _ORIG_GUARD)
    else:
        try:
            delattr(_CLS, '_apply_danger_guard')
        except Exception:
            pass


# ── B 真危险度（6s 危险 10 / 1s 危险 0，已听牌 ⇒ _apply=10）──
print('\n[B] r57.87b 原始保护：危险 10 vs 0 ⇒ 守门说了算')
_restore()
my = fresh()
discards = {}
riichi = []
for p in POS:
    if p == my:
        continue
    discards[p] = [T('sou', 1), T('sou', 9), T('pin', 1),
                   T('pin', 9), T('man', 1), T('man', 9)]
    riichi.append(p)
cands = run_core(HAND, discards=discards, riichi=riichi, tiles_left=45)
top1 = cands[0] if cands else None
c6s = find(cands, 'sou', 6)
c1s = find(cands, 'sou', 1)
if top1 is None or c6s is None or c1s is None:
    ck('B0 候选齐全', False, 'top1=%s 6s=%s 1s=%s'
       % (bool(top1), bool(c6s), bool(c1s)))
else:
    d6 = int(GUI._danger_of_result(c6s, set()) or 0)
    d1 = int(GUI._danger_of_result(c1s, set()) or 0)
    sh6 = sh_of(c6s)
    sh1 = sh_of(c1s)
    print('    打6s: danger=%-3s shanten=%-3s' % (d6, sh6))
    print('    打1s: danger=%-3s shanten=%-3s' % (d1, sh1))
    print('    Top1 = %s' % (str(top1.get('tile')),))
    ck('B1 前提：6s 危险度 > 1s', d6 > d1, '6s=%s 1s=%s' % (d6, d1))
    ck('B2 前提：打6s 向听优于打1s',
       sh6 is not None and sh1 is not None and int(sh6) < int(sh1),
       '6s=%s 1s=%s' % (sh6, sh1))
    ck('B3 前提：差值 >= DANGER_GAP_MIN（否则本用例测不到"拦"）',
       (d6 - d1) >= mod.DANGER_GAP_MIN, '差 %s' % (d6 - d1))
    t1 = top1.get('tile')
    ck('B4 ★Top1 必须是安全牌 1s（闸门不许顶回 6s）★',
       t1.suit == 'sou' and t1.value == 1, 'Top1=%s' % (str(t1),))


# ── C / D 直接打 `_apply_wait_quality_rerank` ──────────────────────
# 13:24:02 那手（七对子 6 对 + 单张 {5条, 3万}，两种切法都保听牌）：
#   打 5条 ⇒ 听 3万（活待，和率高）      危险度 8
#   打 3万 ⇒ 听 5条（自家河里 ⇒ 振听）   危险度 7
# 自家河里放 5条 ⇒ 打 3万 之后整手振听（r58.1 口径）。
# 直接调用重排函数（绕开守门/护栏），只验证"分档"这一层。
print('\n[C] 13:24:02 那手：活待(危险8) vs 振听(危险7) ⇒ 差 1 档不许换')
_restore()

PAIR_HAND = [T('pin', 1), T('pin', 1), T('pin', 2), T('pin', 2),
             T('pin', 3), T('pin', 3), T('pin', 4), T('pin', 4),
             T('pin', 6), T('pin', 6), T('pin', 7), T('pin', 7),
             T('sou', 5), T('man', 3)]


def _table_danger(r, riichi_now=None):
    t = r.get('tile')
    if t is None:
        return 0
    if (t.suit, t.value) == ('sou', 5):
        return 8
    if (t.suit, t.value) == ('man', 3):
        return 7
    return 0


my = fresh()
# 自家河里放 5条 ⇒ 打 3万 之后听 5条 = 振听
GUI.public_discards[my] = [T('sou', 5), T('man', 9), T('pin', 9)]
GUI.player_hands[my] = list(PAIR_HAND)
GUI._analysis_hand_snapshot = tuple(
    sorted((t.suit, t.value) for t in PAIR_HAND))
GUI._last_candidates = []
GUI._smart_discard_analysis_core()
base_c = list(getattr(GUI, '_last_candidates', None) or [])
print('    候选数 = %d' % len(base_c))
c5s = find(base_c, 'sou', 5)
c3m = find(base_c, 'man', 3)
if c5s is None or c3m is None:
    ck('C0 候选齐全（5条 / 3万）', False,
       '5s=%s 3m=%s' % (bool(c5s), bool(c3m)))
else:
    print('    打5条: shanten=%s ｜ 打3万: shanten=%s'
          % (sh_of(c5s), sh_of(c3m)))
    ck('C1 前提：两种切法都保听牌',
       sh_of(c5s) == 0 and sh_of(c3m) == 0,
       '5s=%s 3m=%s' % (sh_of(c5s), sh_of(c3m)))
    setattr(_CLS, '_danger_of_result', staticmethod(_table_danger))

    def _order(tag):
        rows = [dict(r) for r in base_c]
        # 清掉可能残留的 _wait_danger，保证两次跑同一起点
        for r in rows:
            r.pop('_wait_danger', None)
        # ★把起点摆成"病根现场"★：3万 在前、5条 在后（旧口径重排后就是这样）
        # 否则从"已经正确"的序出发，测不出重排到底有没有动手。
        def _prio(r):
            t = r.get('tile')
            if t is None:
                return 3
            if (t.suit, t.value) == ('man', 3):
                return 0
            if (t.suit, t.value) == ('sou', 5):
                return 1
            return 2
        rows.sort(key=_prio)
        moved = GUI._apply_wait_quality_rerank(
            rows, list(PAIR_HAND), my, [], known_ct=None,
            danger_thr=8, riichi_now=False)
        names = [str(r.get('tile')) for r in rows]
        i5 = names.index('5条') if '5条' in names else -1
        i3 = names.index('3万') if '3万' in names else -1
        print('    [%s] moved=%s  5条@#%d 3万@#%d' % (tag, moved, i5, i3))
        return moved, i5, i3

    mod.DANGER_GAP_GUARD = True
    mv1, i5_1, i3_1 = _order('r58.4 开')
    ck('C2 ★差 1 档不许一票否决 ⇒ 活待(5条) 排在振听(3万) 之前★',
       i5_1 >= 0 and i3_1 >= 0 and i5_1 < i3_1,
       '5条@%d 3万@%d' % (i5_1, i3_1))

    # ── D 关掉开关 ⇒ 回旧口径（8 vs 7 判成"危险 vs 安全" ⇒ 3万 打头）──
    print('\n[D] ZSMJ_DANGER_GAP_GUARD=0 ⇒ 回旧口径（8 vs 7 仍一票否决）')
    mod.DANGER_GAP_GUARD = False
    mv2, i5_2, i3_2 = _order('旧口径')
    ck('D1 旧口径下 3万 排在 5条 之前（病根复现）',
       i5_2 >= 0 and i3_2 >= 0 and i3_2 < i5_2,
       '5条@%d 3万@%d' % (i5_2, i3_2))
    mod.DANGER_GAP_GUARD = True
    _restore()

# ══════════════════════════════════════════════════════════════════
# E 默认值
# ══════════════════════════════════════════════════════════════════
print('\n[E] 默认值')
ck('E1 DANGER_GAP_GUARD 默认开', mod.DANGER_GAP_GUARD is True)
ck('E2 DANGER_GAP_MIN 默认 4', int(mod.DANGER_GAP_MIN) == 4,
   'got %r' % (mod.DANGER_GAP_MIN,))

print()
print('=' * 74)
if FAILS:
    print('结果: %d 项 FAIL —— %s' % (len(FAILS), ', '.join(FAILS)))
else:
    print('结果: 全部 PASS')
print('=' * 74)
sys.exit(1 if FAILS else 0)
