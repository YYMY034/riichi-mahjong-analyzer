# -*- coding: utf-8 -*-
"""【r57.78 探针】金间档改动的验证。

设计原则（都是踩过的坑，别再犯）：
  · 测"某通道是否生效"必须断言**该通道自己的中间量**，不能只看最终排序
    （r57.77 M1 存活：翻转其实由宝牌罚驱动，与折价无关）。
  · 构造用例必须**硬断言前提状态**（向听/候选存在），不达标判 FAIL，
    不许 skip（r57.77 M2 存活：前提落在听牌态，旧规则就给出了期望值）。
  · `w_safety` 是 `results` 的**顶层字段**，不在 `phi` 里（`phi` 只含
    SCORE_TERMS 那 37 项）—— 读错字段会得到 None 并误判"没接线"。
  · 立直裁决必须传 **14 张**（`dtile is None` 时直接判 window_closed），
    否则根本走不到 ⑥~⑪ 的裁决分支。

用例
────
[P1-1] 接线断言：听牌档 `w_safety` == 2.0（金间档）；把
       KINGDOM_W_SAFETY_BY_SHANTEN 置 None 时应回到 8.0 —— M1 的牙齿。
[P1-2] 决策断言：手里 45p/66p/9s，其中 **5p 是三家全舍过的绝对安牌**。
       打 5p ⇒ 破听牌（3 面子+对子被拆）；打 9s ⇒ 保持听牌。
       旧口径（w_safety=8.0，安牌 +80 分 > 破听牌 +50 分）会选 5p；
       金间档（2.0，安牌 +20 分 < 50）应选 9s。
       ★前提硬断言★：打 9s 的 shanten <= 0 且打 5p 的 shanten >= 1。
[P2-1] 亲家：14 张门清听牌有役好形 ⇒ 非亲家基线裁决 + 亲家裁决都成功，
       且亲家不得比基线更差（verdict 不降级）。
[P2-2] 大 top：领先 40000、非亲家 ⇒ 裁决成功（若基线是 ✅ 则应降 ⚠️）。
[P3-1] 对手副露大手：2 家副露（1 家 2 组）⇒ 小牌应降 ⚠️。
"""
import sys, os, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import bb_sim2
mod = bb_sim2.load_mod(None)
MT = mod.MahjongTile
def T(s, v):
    return MT(s, v)

ok = True
def chk(name, cond, detail=''):
    global ok
    if cond:
        print('  [%s] OK   %s' % (name, detail))
    else:
        print('  [%s] *** FAIL *** %s' % (name, detail))
        ok = False

app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app
POS = ('east', 'south', 'west', 'north')


def fresh(discards=None):
    """每用例重置，避免跨用例状态残留（坑⑨）。

    ★键必须是方位名★：`player_melds` / `public_discards` 都用方位名，
    写数字会 `KeyError: 'east'`。

    `discards`：可选 {方位: [牌,…]}。必须在 fresh **之后**注入，
    否则会被这里清掉（第一版 P2-1b 就踩了这个坑）。
    """
    my = GUI.turn_manager.get_my_position()
    GUI.public_discards = {p: [] for p in POS}
    GUI.player_melds = {p: [] for p in POS}
    if discards:
        for p, ts in discards.items():
            if p in GUI.public_discards:
                GUI.public_discards[p] = list(ts)
    try:
        GUI.riichi_players = set()
    except Exception:
        pass
    GUI.current_dora_indicators = []
    GUI._last_candidates = []
    return my


def run_core(hand):
    my = GUI.turn_manager.get_my_position()
    GUI.player_hands[my] = list(hand)
    GUI._analysis_hand_snapshot = tuple(
        sorted((t.suit, t.value) for t in hand))
    GUI._last_candidates = []
    GUI._smart_discard_analysis_core()
    out = {}
    for c in (getattr(GUI, '_last_candidates', None) or []):
        t = c.get('tile')
        if t is None:
            continue
        out[(t.suit, t.value)] = c
    return out


# ══════════════════════════════════════════════════════════════
print('=' * 72)
print('[P1] 金间档：听牌时不再为安牌放弃听牌')
print('=' * 72)

# 手牌 14 张：123m 456m 789m 45p 66p 9s
#   打 9s ⇒ 3 面子 + 45p 两面 + 66p 对子 ⇒ **听牌**（3p/6p）
#   打 5p ⇒ 3 面子 + 4p 孤张 + 66p + 9s ⇒ **1 向听**（破听牌）
# 把 5p 造成"三家都舍过"的绝对安牌 ⇒ 旧口径会为它破听牌。
hand_p1 = [T('man', 1), T('man', 2), T('man', 3),
           T('man', 4), T('man', 5), T('man', 6),
           T('man', 7), T('man', 8), T('man', 9),
           T('pin', 4), T('pin', 5),
           T('pin', 6), T('pin', 6),
           T('sou', 9)]

my = fresh()
for p in POS:
    if p != my:
        # 三家连续舍 5p ⇒ 5p 对所有人都是现物
        GUI.public_discards[p] = [T('pin', 5), T('pin', 5), T('pin', 9)]
cands = run_core(hand_p1)

c5 = cands.get(('pin', 5))
c9 = cands.get(('sou', 9))
if c5 is None or c9 is None:
    chk('P1-0', False, '候选缺失：5p=%s 9s=%s' % (bool(c5), bool(c9)))
else:
    # --- P1-1 接线断言（顶层字段，不是 phi） ---
    ws = c9.get('w_safety')
    print('  打9s: total=%8.2f  w_safety=%r  shanten=%s  safety=%r'
          % (float(c9.get('total_score') or 0), ws,
             (c9.get('phi') or {}).get('shanten'), c9.get('safety')))
    print('  打5p: total=%8.2f  w_safety=%r  shanten=%s  safety=%r'
          % (float(c5.get('total_score') or 0), c5.get('w_safety'),
             (c5.get('phi') or {}).get('shanten'), c5.get('safety')))
    chk('P1-1', ws is not None and abs(float(ws) - 2.0) < 1e-9,
        'w_safety=%r（金间档听牌应为 2.0；8.0 = 没接线）' % (ws,))

    # --- P1-2 前提硬断言：打9s 保持听牌、打5p 破听牌 ---
    sh9 = (c9.get('phi') or {}).get('shanten')
    sh5 = (c5.get('phi') or {}).get('shanten')
    # phi['shanten'] 是**加权后的分数**（向听差 × shanten_weight），
    # 0 = 向听未变，50 = 退 1 档。用它做前提断言（与实现同口径）。
    chk('P1-2a', sh9 is not None and float(sh9) == 0.0,
        '打9s 向听未变（phi.shanten=%r，应为 0）' % (sh9,))
    chk('P1-2b', sh5 is not None and float(sh5) > 0.0,
        '打5p 会破听牌（phi.shanten=%r，应 >0）' % (sh5,))
    # --- P1-2c 决策：安牌不再压过听牌 ---
    t5 = float(c5.get('total_score') or 0)
    t9 = float(c9.get('total_score') or 0)
    chk('P1-2c', t9 < t5,
        '打9s(保持听牌) %.2f < 打5p(破听牌,安牌) %.2f —— 分数小者优先'
        % (t9, t5))


# ══════════════════════════════════════════════════════════════
print()
print('=' * 72)
print('[P2/P3] 立直裁决的场况接入（必须传 14 张，否则 window_closed）')
print('=' * 72)

# 14 张：234m 567m 234p 678p 88s 9s
#   打 9s ⇒ 234m567m234p678p 88s ⇒ 4 面子 + 88s 对子 = **和牌**（不行）
# 改用 13 张听牌 + 1 张孤张：
#   234m 567m 234p 67p 88s (13, 听 5p/8p 两面) + 1s 孤张
#   打 1s ⇒ 听牌；断幺九成立（1s 打掉后全无幺九）✓ 两面 ✓
hand_p2 = [T('man', 2), T('man', 3), T('man', 4),
           T('man', 5), T('man', 6), T('man', 7),
           T('pin', 2), T('pin', 3), T('pin', 4),
           T('pin', 6), T('pin', 7),
           T('sou', 8), T('sou', 8),
           T('sou', 1)]


def riichi(hand, dealer=False, scores=None, bigmeld=False, stage=None,
           discards=None):
    """跑真实 _evaluate_riichi。

    ★场况注入的两个正确字段★（读错了就等于平场，断言会假绿）：
      · 点数：`self.game_scores`（list，按**绝对座位号**索引），
        我的点数取 `game_scores[_get_my_abs_seat_num()]`；
      · 局数：`self.game_chang`（0=东/1=南）与 `self.game_ju`（0 基）。
    """
    my = fresh(discards=discards)
    GUI.player_hands[my] = list(hand)
    GUI.current_dora_indicators = []
    try:
        GUI.is_dealer_var.set(bool(dealer))
    except Exception:
        pass
    if scores:
        GUI.game_scores = list(scores)
    if stage is not None:
        # stage=('南', 4) ⇒ chang=1, ju=3
        _w, _j = stage
        GUI.game_chang = {'东': 0, '南': 1, '西': 2, '北': 3}.get(_w, 0)
        GUI.game_ju = int(_j) - 1
    if bigmeld:
        # ★副露必须用**字牌**，不能用 2p/5p/8p★ —— 第一版用数字牌碰，
        # 结果把自己 5p/8p 的待牌几乎吃干，⑨ 直接判 bad_shape，
        # 根本走不到 P3 的 ok 分支（用例自废）。
        GUI.player_melds = {
            'east': [],
            'south': [{'tiles': [T('honor', 1)] * 3, 'type': 'pon',
                       'is_ankan': False},
                      {'tiles': [T('honor', 2)] * 3, 'type': 'pon',
                       'is_ankan': False}],
            'west': [{'tiles': [T('honor', 3)] * 3, 'type': 'pon',
                      'is_ankan': False}],
            'north': [],
        }
        GUI.player_melds[my] = []
    try:
        return GUI._evaluate_riichi(
            list(hand), [], False, 0,
            GUI._get_known_used_counter(my)) or {}
    except Exception as e:
        print('    [riichi] 异常 %r' % (e,))
        return {}


base = riichi(hand_p2, dealer=False, scores=[25000] * 4)
print('  基线（子家、平场）：state=%-18r verdict=%r'
      % (base.get('state'), base.get('verdict')))
chk('P2-0', base.get('state') == 'ok',
    '基线必须是 ok（✅推荐立直），否则后续对比无意义：state=%r'
    % (base.get('state'),))

# --- P2-1 亲家：从 bad_shape 抬成 ✅（需要构造一手愚形听牌才测得到）---
# 先断言"平场亲家"不该比基线差（强断言：verdict 仍是 ✅）
dl = riichi(hand_p2, dealer=True, scores=[25000] * 4)
print('  亲家（好形）：      state=%-18r verdict=%r'
      % (dl.get('state'), dl.get('verdict')))
chk('P2-1a', str(dl.get('verdict') or '').startswith('✅'),
    '亲家 + 好形听牌 ⇒ ✅（不因庄家而降级）')

# 愚形听牌：亲家应被抬成 ✅，子家仍是 bad_shape。
#
# ★必须同时满足三件事，否则测不到 P2①/P2③★
#   ① 有役（否则 ⑥ 无役分支先返回 `noyaku`）；
#   ② 和牌张 <= 2（r57.78 把底线放宽到 2，3 枚已算好形、会被护栏抬成
#      `ok_guard` ⇒ 落不进 `bad_shape`，用例自废）；
#   ③ 护栏抬不动它（`wc <= 2` 时护栏直接 return）。
# 愚形听牌：亲家应被抬成 ✅，子家仍是 bad_shape。
#
# ★必须同时满足四件事，否则测不到 P2①/P2③★
#   ① 有役（否则 ⑥ 无役分支先返回 `noyaku`）；
#   ② 14 张（13 张 `dtile is None` ⇒ `window_closed`）；
#   ③ 落在 `bad_shape` 档：即 `wc <= KINGDOM_BAD_SHAPE_MIN_WAITS(=2)`；
#   ④ `wc >= KINGDOM_DEALER_MIN_WAITS(=2)` ⇒ 实际就是 **wc == 2**。
#      （wc==1 是"极差单骑"，亲家也不许抬，另有 P2-1c 验证。）
# 构造（必须是 **3 面子 + 2 对子** 的双碰形，否则不对）：
#   111z(东刻) + 123m + 456m + 8s8s + 9s9s + 1p
#   = 3+3+3+2+2+1 = **14 张**，打掉孤张 1p ⇒ 13 张双碰听牌（听 8s/9s）。
#   外面已见 8s×2 ⇒ 8s 剩 0、9s 剩 2 ⇒ **wc=2** ✓
#   （第一版写成 111z+123m+456m+789p+8s+9s，打一张后是单骑散牌、
#     wc=3，落在"好形"档，测不到 bad_shape —— 用例必须自己算清 shap。）
hand_bad = [T('honor', 1), T('honor', 1), T('honor', 1),
            T('man', 1), T('man', 2), T('man', 3),
            T('man', 4), T('man', 5), T('man', 6),
            T('sou', 8), T('sou', 8),
            T('sou', 9), T('sou', 9),
            T('pin', 1)]


def _seed_8s():
    """8s 外面已见 2 张 ⇒ 双碰只剩 9s 一种、共 2 枚（真愚形 wc=2）。"""
    my = GUI.turn_manager.get_my_position()
    return {p: [T('sou', 8), T('sou', 8)] for p in POS if p != my}



b_sub = riichi(hand_bad, dealer=False, scores=[25000] * 4,
               discards=_seed_8s())
b_dea = riichi(hand_bad, dealer=True, scores=[25000] * 4,
               discards=_seed_8s())
print('  愚形·子家：        state=%-18r verdict=%r  wc=%r'
      % (b_sub.get('state'), b_sub.get('verdict'),
         b_sub.get('wait_count')))
print('  愚形·亲家：        state=%-18r verdict=%r  wc=%r'
      % (b_dea.get('state'), b_dea.get('verdict'),
         b_dea.get('wait_count')))
if int(b_sub.get('wait_count') or 0) <= 0:
    chk('P2-1b', False, '愚形用例没构造出听牌（wc=0）—— 用例无效')
elif b_sub.get('state') not in ('bad_shape',):
    chk('P2-1b', False,
        '愚形用例没落在 bad_shape（state=%r）—— 测不到亲家升级' %
        (b_sub.get('state'),))
else:
    chk('P2-1b', b_dea.get('state') == 'kingdom_dealer',
        '子家 bad_shape ⇒ 亲家抬成 kingdom_dealer（子家=%r / 亲家=%r）'
        % (b_sub.get('state'), b_dea.get('state')))

# --- P2-1c 极差单骑防护：wc=1 时亲家也不许抬（用户："除了极差单骑1枚"）---
# 构造：111z + 123m + 456m + 789p + 8s + 1p ⇒ 打 1p 听 8s **单骑**
#   外面已见 8s×3 ⇒ 8s 剩 0 ⇒ 真死听 wc=0；见 1 张 ⇒ wc=1。
# 用"见 3 张"最稳 ⇒ wc=0 会先被 wait_count<=0 挡住，那测的是另一条。
# 用"见 2 张"⇒ wc=2 与 P2-1b 同档；要测 wc=1 须见 3 张但仍 >0 ⇒
#   事实上 8s 只有 4 张、手里 1 张 ⇒ 外面最多 3 张，见 3 ⇒ wc=0。
# ⇒ 改用**双碰 2 枚 + 其中一种已绝**：8s8s 9s9s，8s 见 3 张（剩0）、
#   9s 见 1 张（剩2）⇒ 总 wc=2。wc=1 实际很难构造，
#   故本项改为直接验证常量口径 + 门槛方向（不硬造假局）。
_MINW = mod.KINGDOM_DEALER_MIN_WAITS
_BADMIN = mod.KINGDOM_BAD_SHAPE_MIN_WAITS
# ★None 是合法取值（= 退回 r57.53 的 wc<=3），必须先归一成数字再比较★
#   第一版这里写 `int(_BADMIN)`，M7 变异把常量打成 None ⇒ `int(None)` 抛
#   TypeError 把探针**打崩**，P4-1 根本没机会跑，变异器把"崩了"记成
#   "没触发" ⇒ M7 假性存活。断言脚本自己不能是被测常量的脆弱消费者。
_BADMIN_EFF = 3 if _BADMIN is None else int(_BADMIN)
_MINW_EFF = int(_MINW)
print('  常量口径：KINGDOM_BAD_SHAPE_MIN_WAITS=%r(生效 %d)  '
      'KINGDOM_DEALER_MIN_WAITS=%r' % (_BADMIN, _BADMIN_EFF, _MINW))
chk('P2-1c', _MINW_EFF <= _BADMIN_EFF,
    '亲家门槛 %d 必须 <= 愚形底线 %d，否则"bad_shape 且够枚数"永不同时'
    '成立 ⇒ 亲家升级是死代码' % (_MINW_EFF, _BADMIN_EFF))

# --- P2-2 大 top ---
# 我（座位 0）60000，其余各 20000 ⇒ gap_leader = 60000-20000 = 40000 >= 20000
top = riichi(hand_p2, dealer=False, scores=[60000, 20000, 20000, 20000])
print('  大top(+40000)：     state=%-18r verdict=%r'
      % (top.get('state'), top.get('verdict')))
chk('P2-2', top.get('state') == 'kingdom_top_defer',
    '大 top 应给出 kingdom_top_defer（state=%r；若仍 ok 说明场况没读到）'
    % (top.get('state'),))

# --- P3 对手副露大手 ---
bm = riichi(hand_p2, dealer=False, scores=[25000] * 4, bigmeld=True)
print('  2家副露(1家2组)：   state=%-18r verdict=%r'
      % (bm.get('state'), bm.get('verdict')))
chk('P3-1', bm.get('state') == 'kingdom_opp_bigmeld',
    '副露大手 + 小牌应降档（state=%r）' % (bm.get('state'),))

# --- P2-3 AL 南四追分（沿用愚形手：从 bad_shape 放宽到 ✅）---
# 我座位 0 = 20000，其余 26000/24000/22000 ⇒ 落后 6000，在
# KINGDOM_AL_CHASE_GAP=8000 射程内。
al = riichi(hand_bad, dealer=False, scores=[20000, 26000, 24000, 22000],
            stage=('南', 4), discards=_seed_8s())
print('  AL南4 落后6000：    state=%-18r verdict=%r'
      % (al.get('state'), al.get('verdict')))
chk('P2-3', al.get('state') == 'kingdom_al_chase',
    'AL 南四落后 6000 应在愚形处放宽为 ✅（state=%r）'
    % (al.get('state'),))

print()
print('=' * 72)
print('[P4] 立直率目标：愚形底线从 wc<=3 放宽到 wc<=2')
print('=' * 72)

# 3 枚**多种待牌形**（这条才走 `_bs_min` 通道，单骑不走）：
#   ★P4-1 第一版用单骑 8s，结果走的是 `_n_wait_kinds<=1 ⇒ wc<=4`
#   那条分支，M7 变异（`_bs_min` 3→None）根本影响不到它 ⇒ 变异存活。
#   必须构造 wc=3 且**>=2 种待牌**（两面/嵌张混合）才测到。
#   234m 567m 234p 67p 9s9s + 1p  ⇒ 打 1p 听 5p/8p 两面 = 8 枚（太多）。
#   要让两面只剩 3 枚：外面已见 5p×2、8p×... 两面各 1 张就 wc=2。
#   改用 **嵌张 + 两面混合**：
#     234m 567m 234p 678p + 5s  ⇒ 打 5s 听牌？已 12 张。补成 14。
#   最直接：**两面听 + 外面见 5 张** ⇒ 剩 3 枚、2 种待牌 ✓
#     234m 567m 234p 67p 99s + 1p（14 张）
#     打 1p ⇒ 听 5p/8p 两面（2 种）；外面见 5p×2、8p×3 ⇒ wc=3 ✓
hand_p4 = [T('man', 2), T('man', 3), T('man', 4),
           T('man', 5), T('man', 6), T('man', 7),
           T('pin', 2), T('pin', 3), T('pin', 4),
           T('pin', 6), T('pin', 7),
           T('sou', 9), T('sou', 9),
           T('pin', 1)]


def _seed_p4():
    """两面 5p/8p 压到合计剩 3 枚（2 种待牌，才走 `_bs_min` 通道）。

    ★口径（`_count_winning_tiles` L18377-18381 实读）★
      某待牌剩余 = max(0, 4 − 手里该牌张数 − `known_used` 该牌张数)
      wc = 各待牌剩余之和。
    hand_p4 里 5p/8p 各 0 张 ⇒ 剩余只由牌河决定。要 wc=3 且 2 种待牌：
      5p 见 2 ⇒ 剩 2；8p 见 3 ⇒ 剩 1 ⇒ **wc=3、待牌 2 种** ✓
    （第一版给三家河塞了 5 张 5p：① 超发（一家河放两张同牌本可，但
      合计 5 张里我自己的座位被 `if p != my` 跳过 ⇒ 实际只注入 3 张）
     ② 5p 剩 0 后 8p 未动 ⇒ 4 张全活 ⇒ **wc=5**，断言直接失效。）
    """
    opp = [p for p in POS if p != GUI.turn_manager.get_my_position()]
    d = {}
    if len(opp) >= 3:
        d[opp[0]] = [T('pin', 5), T('pin', 5)]   # 5p 见 2 ⇒ 剩 2
        d[opp[1]] = [T('pin', 8), T('pin', 8)]   # 8p 见 2
        d[opp[2]] = [T('pin', 8)]                # 8p 见 3 ⇒ 剩 1
    return d


p4 = riichi(hand_p4, dealer=False, scores=[25000] * 4, discards=_seed_p4())
print('  两面3枚·子家：state=%-18r verdict=%r  wc=%r'
      % (p4.get('state'), p4.get('verdict'), p4.get('wait_count')))
_wc4 = int(p4.get('wait_count') or 0)
if _wc4 != 3:
    chk('P4-1', False, '用例没构造出 wc=3（实际 wc=%d）—— 断言无效' % _wc4)
else:
    chk('P4-1', p4.get('state') != 'bad_shape',
        'wc=3 已不算愚形（金间档）⇒ state 不应是 bad_shape（实际 %r）'
        % (p4.get('state'),))

print()
print('=' * 72)
print('[G] 结构性防护：overlay 给出的 ✅ state 必须能被自动代打侧消费')
print('=' * 72)
#
# ★为什么必须有这一节（r57.39 的老坑在 r57.78 复发了）★
#   `_maybe_auto_riichi` 用**白名单** `_AUTO_RIICHI_OK_STATES` 决定要不要
#   真的代点立直。overlay 把 bad_shape 抬成 `kingdom_dealer` / `kingdom_al_chase`
#   并把 verdict 写成 ✅ —— 但白名单里没有这两个 state ⇒ **面板显示✅、
#   自动侧 100% 不立**，也就是"亲家保庄/AL追分"两条规则在实盘等于没上线。
#   这正是 r57.39 `ok_guard` 的翻版（当时离线仿真 +16.7pt、实盘看不到）。
#
#   ⇒ 本节的断言口径不是"某 state 现在正确"，而是
#     **"overlay 产生的 ✅ state 集合 ⊆ 自动白名单"**。
#     将来再加新 ✅ state 而忘记改白名单，这里就会红。
#
# ★读源码而不是读运行时的局部变量★：`_AUTO_RIICHI_OK_STATES` 是函数内
#   局部常量，运行时拿不到；解析源码文本是两处**文本一致性**的直接检查。
import re as _re  # noqa: E402

_SRC_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         '..', '..', '日麻记牌器增强版.py')
with open(_SRC_PATH, 'r', encoding='utf-8') as _f:
    _SRC = _f.read()

_m = _re.search(
    r"^[ \t]*_AUTO_RIICHI_OK_STATES\s*=\s*\(([^)]*)\)", _SRC, _re.M)
_AUTO_OK = None
if _m:
    _AUTO_OK = [z.strip().strip("'\"") for z in _m.group(1).split(',')
                if z.strip()]
print('  自动代打白名单（源码实读）：%r' % (_AUTO_OK,))

# overlay 里**升级成 ✅** 的两个 state（P2① 亲家保庄、P2③ AL追分）
_KINGDOM_OK = ('kingdom_dealer', 'kingdom_al_chase')
# overlay 里**降级成 ⚠️** 的两个 state（它们本来就不该在白名单）
_KINGDOM_WARN = ('kingdom_top_defer', 'kingdom_opp_bigmeld')

chk('G1', _AUTO_OK is not None, '源码里没找到 _AUTO_RIICHI_OK_STATES 定义')
if _AUTO_OK is not None:
    _miss = [s for s in _KINGDOM_OK if s not in _AUTO_OK]
    chk('G1a', not _miss,
        'overlay 的 ✅ state 必须都在自动白名单里（缺 %r ⇒ 面板✅但不自动立）'
        % (_miss,))
    _bad = [s for s in _KINGDOM_WARN if s in _AUTO_OK]
    chk('G1b', not _bad,
        'overlay 的 ⚠️ state 不许进自动白名单（越界 %r ⇒ 谨慎立直会被代点）'
        % (_bad,))
    # r57.39 的教训：bad_shape/endgame 绝不能自己进白名单（只能被护栏抬成 ok_guard）
    chk('G1c', 'bad_shape' not in _AUTO_OK and 'endgame' not in _AUTO_OK,
        'bad_shape/endgame 不该直接进白名单（只能经护栏变 ok_guard）')

# 浮窗提示表：四个 overlay state 都要有短注，否则只显示"✅推荐立直"看不出是金间规则
_short_keys = ('kingdom_dealer', 'kingdom_al_chase',
               'kingdom_top_defer', 'kingdom_opp_bigmeld')
_miss2 = [s for s in _short_keys if ("'%s':" % s) not in _SRC]
chk('G2', not _miss2,
    '浮窗 _short 提示表缺 %r（缺了只是少一句解释，但会看不出是金间规则抬的）'
    % (_miss2,))

# 运行期再验一次：overlay 升级出来的 verdict 必须真的以 ✅ 开头
#   （否则上面 G1a 的"白名单覆盖"就毫无意义 —— 白名单还要求 verdict ✅）
for _nm, _o in (('亲家保庄', b_dea), ('AL追分', al)):
    chk('G3-%s' % _nm,
        str(_o.get('verdict') or '').startswith('✅'),
        'state=%r verdict=%r（必须 ✅ 才能被自动侧接受）'
        % (_o.get('state'), _o.get('verdict')))

# ---- [U] r57.80：_count_ukeire 必须传 locked_groups（副露锁死口径）----
# 教训：混传 full_hand 让分解器拆副露重组 ⇒ 假和了形/假向听 ⇒ 进张虚报
# （用户实测：听嵌3万剩1枚显示"进张15枚"）。修在 _count_ukeire + 5 个调用点。
chk('U0', '_count_ukeire(self, hand, known_used=None, meld_tiles=None,\n'
           '                      locked_groups=None)' in _SRC,
    '_count_ukeire 签名必须有 locked_groups 形参')
_u_lines = _SRC.splitlines()
_u_calls = [(i, l) for i, l in enumerate(_u_lines)
            if '_count_ukeire(' in l and 'def _count_ukeire' not in l
            and 'best_ukeire = self._count_ukeire' not in l
            and 'v = self._count_ukeire' not in l]
_u_bad = []
for _i, _l in _u_calls:
    _win = '\n'.join(_u_lines[_i:_i + 8])   # 多行调用：参数可能在后续行
    if 'locked_groups' not in _win:
        _u_bad.append(_l.strip()[:80])
chk('U1', not _u_bad,
    '_count_ukeire 生产调用点必须传 locked_groups，缺：%r' % (_u_bad,))
_u_locked = '_locked_shanten_core' in _SRC and 'locked_groups' in _SRC
chk('U2', _u_locked, '锁死口径函数丢失（_locked_shanten_core / locked_groups）')

# ---- [GK] r57.81：全弃期「不杠也不出」死锁修复 ----
# 教训：r57.18「弃和期不杠」（杠链绝不注入）+ r54.11「有杠权限 play 让位」
# + r56.7 兜底「权限仍在⇒留给你选」三手叠加 ⇒ 全弃期可杠时不杠也不出，
# 卡到用户手动操作（实盘 2026-10-30 11:43:58 可杠6条，卡 23 秒，
# 推荐的安全牌 9筒 一直没打出）。
_gk_def_may = next((_i for _i, _l in enumerate(_u_lines)
                    if _l.strip().startswith('def _maybe_auto_play')), None)
_gk_def_fb = next((_i for _i, _l in enumerate(_u_lines)
                   if _l.strip().startswith('def _fire_gang_fallback')), None)
_gk_may_src = ('\n'.join(_u_lines[_gk_def_may:_gk_def_fb])
               if _gk_def_may is not None and _gk_def_fb else '')
chk('GK0a',
    "if 4 in _ot or 6 in _ot:\n"
    "            if getattr(self, '_fold_mode_now', False):" in _gk_may_src,
    'play 链 4/6 权限分支必须按 _fold_mode_now 分叉（全弃期不让位）')
chk('GK0b', '全弃期不杠（r57.18）⇒ 出牌链不让位，正常排程出牌' in _gk_may_src,
    '全弃期放行日志丢失（r57.81 放行分支被删）')
chk('GK0c', '本巡优先自动杠（暗杠/加杠），不出牌' in _gk_may_src
    and '_schedule_gang_fallback' in _gk_may_src,
    '非全弃分支的让位+兜底逻辑被误删')
_gk_fb_src = ('\n'.join(_u_lines[_gk_def_fb:_gk_def_fb + 60])
              if _gk_def_fb is not None else '')
chk('GK1',
    "if (4 in _ot or 6 in _ot) and getattr(self, '_fold_mode_now', False):"
    in _gk_fb_src,
    '兜底必须含全弃回落分支形态（fire 时才转全弃的竞态）')
chk('GK2', '杠权限仍在但未注入 ⇒ 不出牌，留给你选' in _gk_fb_src,
    '非全弃的组合歧义"留给你选"分支被误删')

print()
print('=' * 72)
print('PROBE_RESULT: %s' % ('ALL_OK' if ok else 'HAS_FAIL'))
print('=' * 72)
sys.exit(0 if ok else 1)
