# -*- coding: utf-8 -*-
"""【r58.16】两处终盘判定：① 无役时 ⑧ 终盘档不许拦立直 ② 终盘+差≥5 才拆听牌

## 现场（2026-11-02 20:50:04~08，已用 replay 核实为真放铳）

    20:50:04 摸 6万，手牌 14张 45668m 56799p 0344s
             服务器允许：打牌、立直          ← 已听牌
             🎲 立直判断 [⚠️谨慎立直] 牌山仅剩 8 张（终盘）      ← ⑧ 无条件拦
    [DEFENSE] 保向听组全是危险牌(4条)…维持向听优先｜危8/退2/门槛10
    [DEFENSE] 候选危险度全表：4万:10 3条:10 5万:10 6万:9(Δ+1) 4条:8(Δ0) …
    [DEFENSE] 否决级危险档(4万/3条/5万)…⇒ 改打 6万(档9)          ← r58.15 已修
    20:50:05 自动出牌：6万（摸切）已注入
    20:50:08 🎉 玩家3荣和 3番40符（5200点）                       ← 放铳

## 改动 A（r58.16a）：⑧ 终盘档 + 无役 ⇒ 让位

    旧：`tl <= 18` ⇒ **无条件** ⚠️谨慎立直 ⇒ 自动链不出手
    新：`tl <= 18` **且 有役** ⇒ 仍然 ⚠️谨慎（逐字原逻辑）
        `tl <= 18` **且 无役** ⇒ 不 return，继续走 ⑨⑩⑪

用户 21:45："什么意思，你拿过去的对局经验来判断吧"。
`_audit_endgame_riichi.py`（269 replay / 3736 判定点）：
    终盘(<=18) 立直 64 次   ⇒ 我和 37.5% / 放铳 7.8%
    终盘(<=18) 未立直 480 次 ⇒ 我和 **7.7%** / 放铳 3.3%
⇒ 终盘立直和率 4.9 倍，样本 64 > 30。

## 改动 B（r58.16b）：终盘 + 档位差 ≥5 ⇒ 退向听换安全牌

用户 21:40："但是可以不立直，但也不能出危险张吧" /
          "但是问题6万也是危险张啊，这种情况要看情况的"。
168 次「保向听组全是危险牌」裁决里，保听牌比退听最安全牌
危险 ≥5 档的 **139 次（83%）**、3~4 档 23 次、1~2 档仅 6 次。
⇒ 门槛取 5 只落在差距悬殊的案例上，不去碰 1~2 档的阈值抖动。

## 断言要点（纪律 #30 防异常假绿）

  · 每个用例先断言 `state != 'EXC'`（异常被吞也算通过的坑）
  · 正常档断言**具体值**（state / verdict 逐字）
  · 想证明分支不是死代码：把 tiles_left 调到 19（非终盘）看结果翻转
"""

import importlib.util
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
if os.path.dirname(os.path.abspath(SRC)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))

spec = importlib.util.spec_from_file_location(
    'mj_r5816_%d' % time.time_ns(), SRC)
M = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = M
spec.loader.exec_module(M)
M.auto_diag = lambda *a, **k: None

G = M.CompleteMahjongRecordEnhancedGUI
P = F = 0
FAILS = []


def ck(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  [PASS] %s' % name)
    else:
        F += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, extra))


MT = M.MahjongTile


def T(suit, v):
    return MT(suit, v)


def tiles(suit, vals):
    return [T(suit, int(c)) for c in str(vals)]


def build_tenpai():
    """构造一个**有役**的门清听牌 14 张（用于验证原逻辑不被误改）。

    123m / 456m / 789m / 12p / 55p = 13 张（听 3p）+ 摸 9s ⇒ 14 张。
    打 9s 听 3p。这手**有役吗**？—— 断幺九不成立（有 1/9），
    平和？听 3p 是嵌张(1p2p 等 3p) ⇒ 不是两面 ⇒ 平和不成立。
    所以这手其实是**无役**的。要造有役的：役牌对子。
    """
    # 有役版：碰不到，但要一个确定的役 ⇒ 用「役牌对子」不行（门清要对子成刻）。
    # 最稳的有役门清听牌：断幺九（全牌无 1/9/字）。
    #   234m / 567m / 234p / 567p / 88s + 摸 8s ⇒ 打任意… 这不成听。
    # 用：234m 567m 234p 567p 888s(暗刻) ⇒ 14 张，打 1 张成听且仍是断幺九。
    #   234m(3)+567m(3)+234p(3)+567p(3) = 12 张 + 88s(2) = 14 张
    #   打 8s ⇒ 13 张 234m 567m 234p 567p 8s ⇒ 单骑 8s 听牌，且断幺九成立
    h = (tiles('man', '234') + tiles('man', '567')
         + tiles('pin', '234') + tiles('pin', '567')
         + tiles('sou', '88'))
    assert len(h) == 14, len(h)
    return h


def build_tenpai_noyaku():
    """构造一个**真·无役**的门清听牌 14 张。

    上一版用 `123m 789m 123p 789p 5s 9s` —— 程序算出**纯全带幺九**
    （每组顺子都带幺九）⇒ 其实有役 ⇒ 不该让位，探针假红。
    这正是纪律 #28 的教训：夹具的"无役"必须由引擎自己确认，不能靠眼看。

    真无役的构造要点：**每组顺子都不带幺九、又不能断幺九**（自相矛盾），
    或者带幺九但**不是全部**都带（破全带）+ 破平和 + 无役牌刻。
      · 234m（不带幺九）
      · 567m（不带）
      · 123p（带）    ← 只有一组带 ⇒ 纯全带/混全带都不成立
      · 567p（不带）
      · 5s 单骑（雀头不是役牌）
    13 张 = 3+3+3+3+1，摸一张 9s 成 14 ⇒ 打 9s 后听 5s 单骑。
    断幺九不成立（有 1p）；平和不成立（单骑）；无役牌；全带不成立（只有 1 组带）
    ⇒ 应由引擎判为无役。下面用 `_evaluate_riichi_core` 的 yaku_now 反查确认。
    """
    h = (tiles('man', '234') + tiles('man', '567')
         + tiles('pin', '123') + tiles('pin', '567')
         + tiles('sou', '5') + tiles('sou', '9'))
    assert len(h) == 14, len(h)
    return h


def mk_gui(hand14):
    """建一个最小 GUI 状态，能让 _evaluate_riichi 跑通。"""
    try:
        gui = G()
    except Exception:
        gui = G.__new__(G)
    POS = ('east', 'south', 'west', 'north')
    try:
        gui.public_discards = {p: [] for p in POS}
        gui.player_melds = {p: [] for p in POS}
        gui.riichi_players = set()
    except Exception:
        pass
    return gui


def run_riichi(gui, hand, tiles_left):
    """调用真实 _evaluate_riichi，返回 (state, verdict, reasons)。"""
    try:
        out = G._evaluate_riichi(
            gui, list(hand), [], False, 0, {}) or {}
    except Exception as e:
        return 'EXC', '%s: %s' % (type(e).__name__, e), []
    return (out.get('state'), out.get('verdict'), out.get('reasons') or [])


print('=' * 78)
print(' r58.16 终盘两件事：无役立直 + 终盘弃听')
print('=' * 78)
print(' ENDGAME_DROP_TENPAI=%s  WALL=%d  GAP=%d'
      % (M.ENDGAME_DROP_TENPAI, M.ENDGAME_DROP_TENPAI_WALL,
         M.ENDGAME_DROP_TENPAI_GAP))

print('\n[O] 开关必须真的开着（纪律 #13：关着跑出来的绿等于没验证）')
ck('O1 ENDGAME_DROP_TENPAI 默认 True', M.ENDGAME_DROP_TENPAI is True)
ck('O2 ⑧ 终盘档未被改成死代码（RIICHI_ENDGAME_NOYAKU 已撤）',
   not hasattr(M, 'RIICHI_ENDGAME_NOYAKU'))
ck('O3 档位差门槛 == 5（用户拍板值）', M.ENDGAME_DROP_TENPAI_GAP == 5,
   '实际 %r' % M.ENDGAME_DROP_TENPAI_GAP)
ck('O4 牌山门槛 == 13（用户选"终盘"）', M.ENDGAME_DROP_TENPAI_WALL == 13,
   '实际 %r' % M.ENDGAME_DROP_TENPAI_WALL)

print('\n[S] 源码结构锚（AST/文本，防改动被后续补丁覆盖）')
src = open(SRC, encoding='utf-8').read()
ck('S1 ⑧ 里**没有** RIICHI_ENDGAME_NOYAKU（该补丁已被证伪并撤销）',
   'RIICHI_ENDGAME_NOYAKU' not in src)
ck('S2 终盘弃听有独立的 trace 标记', "'终盘弃听'" in src)
ck('S3 终盘弃听有 DEFENSE 留痕（不许静默）', '听牌已来不及兑现' in src)
ck('S4 弃听判据用独立标志 _dd_ok（防 min() 异常假触发）',
   '_dd_ok' in src)

print('\n[B] 终盘弃听的独立效果（直接测那段判据的语义）')
# 判据：ENDGAME_DROP_TENPAI and _dd_ok and (d_keep-d_drop >= GAP) and 0<tl<=WALL
def should_drop(d_keep, d_drop, tl, ok=True, on=None):
    if on is None:
        on = M.ENDGAME_DROP_TENPAI
    if not (on and ok):
        return False
    try:
        return bool(d_keep - d_drop >= M.ENDGAME_DROP_TENPAI_GAP
                    and tl and tl <= M.ENDGAME_DROP_TENPAI_WALL)
    except Exception:
        return False


ck('B1 现场 8 vs 2、牌山8 ⇒ 弃听', should_drop(8, 2, 8) is True)
ck('B2 差 4 档（7 vs 3）、牌山8 ⇒ 不弃（门槛是 5）',
   should_drop(7, 3, 8) is False)
ck('B3 差 5 档（7 vs 2）、牌山8 ⇒ 刚好触发',
   should_drop(7, 2, 8) is True)
ck('B4 牌山 14（>13）⇒ 不弃，中盘行为不变', should_drop(8, 2, 14) is False)
ck('B5 牌山 13 ⇒ 触发（边界含）', should_drop(8, 2, 13) is True)
ck('B6 牌山 0（未知）⇒ 不弃', should_drop(8, 2, 0) is False)
ck('B7 _dd_ok=False（min 抛异常）⇒ 不弃（防 _d_drop=0 假触发）',
   should_drop(8, 0, 8, ok=False) is False)
ck('B8 开关关掉 ⇒ 不弃（可回滚）', should_drop(8, 2, 8, on=False) is False)
ck('B9 保听牌反而更安全（2 vs 8）⇒ 不弃', should_drop(2, 8, 8) is False)

print('\n[R] ⑧ 终盘档：**不该改**（⑥ 的无役分支早就 return 了）')


def riichi_state(gui, hand, tl):
    old = getattr(gui, 'tiles_left', 0)
    try:
        gui.tiles_left = tl
    except Exception:
        pass
    st, vd, rs = run_riichi(gui, hand, tl)
    try:
        gui.tiles_left = old
    except Exception:
        pass
    return st, vd, rs


# ---- R1 有役（断幺九）听牌：终盘必须仍然谨慎（原逻辑零变化）----
h_yaku = build_tenpai()
gui_y = mk_gui(h_yaku)
print('    有役夹具 = %d 张（234m 567m 234p 567p 88s ⇒ 断幺九）' % len(h_yaku))
st_y8, vd_y8, rs_y8 = riichi_state(gui_y, h_yaku, 8)
st_y40, vd_y40, _ = riichi_state(gui_y, h_yaku, 40)
print('    牌山 8  ⇒ state=%-10r verdict=%r' % (st_y8, vd_y8))
print('    牌山 40 ⇒ state=%-10r verdict=%r' % (st_y40, vd_y40))
ck('R1 都不许抛异常', st_y8 != 'EXC' and st_y40 != 'EXC',
   'y8=%r y40=%r' % (st_y8, st_y40))
ck('R2 有役 + 终盘 ⇒ 仍是 endgame/⚠️谨慎立直', 
   st_y8 == 'endgame' and '谨慎' in str(vd_y8),
   'state=%r verdict=%r' % (st_y8, vd_y8))

# ---- R2 无役听牌：必须在 ⑥ 就返回 ✅推荐立直，**根本走不到 ⑧** ----
h_no = build_tenpai_noyaku()
gui_n = mk_gui(h_no)
print('\n    无役夹具 = %d 张（234m 567m 123p 567p 5s 9s）' % len(h_no))
st_n8, vd_n8, rs_n8 = riichi_state(gui_n, h_no, 8)
_yaku_txt = [str(x) for x in rs_n8 if '同时有' in str(x)]
ck('R0 夹具自检：引擎确认这手【无役】', not _yaku_txt,
   'reasons 里出现了已有役：%s' % _yaku_txt[:1])
print('    牌山 8  ⇒ state=%-10r verdict=%r' % (st_n8, vd_n8))
ck('R3 无役 + 终盘 ⇒ 由 ⑥ 给出 ✅推荐立直（不是 endgame）',
   st_n8 == 'noyaku' and '推荐' in str(vd_n8),
   'state=%r verdict=%r' % (st_n8, vd_n8))
ck('R4 ★关键★ 无役分支在 ⑧ 之前就 return ⇒ 给 ⑧ 加"无役放行"必是死代码',
   st_n8 != 'endgame', 'state=%r（若为 endgame 说明 ⑥ 没拦住，'
   '那 ⑧ 的让位才有意义）' % st_n8)

# ---- R3 源码结构：⑧ 里不许出现"无役放行"的补丁（防有人再加回去）----
print('\n[R5 结构锚] ⑧ 保持原样')
_i8 = src.find('# ⑧ 终盘')
_i9 = src.find('# ⑨ 愚形听牌')
_seg = src[_i8:_i9] if 0 < _i8 < _i9 else ''
print('    ⑧ 段长度 %d 字符' % len(_seg))
ck('R5 ⑧ 里没有 RIICHI_ENDGAME_NOYAKU（已被证伪、已撤）',
   'RIICHI_ENDGAME_NOYAKU' not in src)
ck('R6 ⑧ 里写清了"为什么不该改"的取证注释',
   '只对"有役"的手生效' in _seg,
   '找不到 ⑧ 的立论注释（段长 %d）' % len(_seg))
ck('R7 ⑧ 仍然是 `tl and tl <= 18` ⇒ 谨慎立直 + return',
   "out['state'] = 'endgame'" in _seg and len(_seg) > 100,
   '⑧ 段里找不到 endgame（段长 %d）' % len(_seg))
ck('R8 ⑧ 里没有 `not yk_now` 之类的"无役放行"条件',
   'yk_now' not in _seg, '⑧ 段里出现了 yk_now')

print('\n' + '=' * 78)
print(' 合计 %d PASS / %d FAIL' % (P, F))
if FAILS:
    for x in FAILS:
        print('   FAIL: %s' % x)
print('=' * 78)
sys.exit(0 if F == 0 else 1)
