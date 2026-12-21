# -*- coding: utf-8 -*-
"""把真实牌谱重放成 (φ 候选集, Mortal Q 值) 训练样本。

★★ 为什么这个文件比自博弈重要得多 ★★

自博弈那 899 局的根本问题是**没有外部判据**：
  · REINFORCE 用"本局点数增减"，std 4293、单局 60 个决策共享一个信号；
  · 换成模仿自身算法后，严格按 seed 分组 CV 只有 60.0%，与手写 Σφ 的
    60.1% 持平 —— 复刻自身既学不动，学会了也没有价值（上限就是自己）。

而 logs/engine_review_best.json 里有 **Mortal 对每张候选牌的 Q 值**：

  实测（440 局真实牌谱，4375 个可评估决策）：
    真实玩家实际出牌 == Mortal 最优      30.7%
    Q 损失（最优 − 实际）中位            0.493
    Q 损失 > 0.5 的决策占比              49.9%
    Q 损失 > 1.0 的决策占比              41.2%

  也就是说：**有一半的决策，Mortal 认为明显有更好的选择。**
  这才是真正值得学的信号 —— 它有外部标准，不是自己跟自己比。

产物 npz：
  feats (M,37)  φ（SCORE_TERMS 全序）
  aux   (M,6)   第 2 层排序键
  q     (M,)    Mortal Q 值（越大越好）
  ptr   (N+1,)  每决策的候选边界
  best  (N,)    该决策里 Q 最大的候选下标（块内）
  actual(N,)    真实玩家打出的候选下标（块内，-1=不在候选里）
  seed  (N,)    局号（用于分组 CV）
  turn  (N,)    局内决策序号

用法：
  python replay_export.py                      # 默认导出全部
  python replay_export.py --limit 40           # 只导 40 局（快速验证）
  python replay_export.py --out buffer/real_v1.npz
"""
import argparse
import glob
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(TOOLS))
MJAI_DIR = os.path.join(ROOT, 'logs', 'mjai')
REVIEW = os.path.join(ROOT, 'logs', 'engine_review_best.json')

AUX_KEYS = ('gs_good', 'good_shape_rate', 'advance_count',
            'shanten_change', 'danger_score', 'meld_read')

# 【2026-10-28】场况（终盘局况）——**独立数组**，不并进 AUX_KEYS。
#
# ★为什么不并进 aux★
# aux 是 86 维布局的一部分（`N_AUX = 6`），改它会让所有现存 ckpt 的
# 维度对不上、全部报废。而且这 6 个 aux 是**候选级**的（每张牌不同），
# 场况是**决策级**的（同一次决策里所有候选相同）—— 混在一起会掩盖这个区别。
#
# ★为什么必须单独收★
# 实测：巡目≥12 的 1663 个决策占 68%，本轮模型改进的 ΔQ 只有 −0.006。
# 模型在晚盘学不到东西，最可能的原因是**它根本不知道局况**：
# aux 里一个终盘字段都没有，于是「南4局落后 12000 点该搏」和
# 「东1局平场该稳」在模型眼里是同一个局面。
#
# 场况一律从 mjai 事件取，不从引擎取：
#   scores / kyotaku / honba  ← start_kyoku
#   tiles_left                ← 70 − tsumo 计数（四人麻将活牌山 70 张）
# ★运行时口径★ 引擎侧对应 `game_scores` / `tiles_left` / `game_chang` /
# `game_ju` / `is_dealer_var`，这些在真实对局里都由协议消息填充。
# kyotaku / honba 运行时依赖 mini_overlay 缓存，可靠性不足 ⇒ 不纳入特征。
CTX_KEYS = ('score_gap', 'rank', 'tiles_left', 'is_dealer', 'round_prog',
            'score_spread')
LIVE_WALL_4P = 70          # 136 − 13×4 − 14(王牌)

# mjai 牌码 → (suit, value)；主程序 MahjongTile 用 suit in ('man','pin','sou','honor')
_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou'}
_HONOR = {'E': 1, 'S': 2, 'W': 3, 'N': 4, 'P': 5, 'F': 6, 'C': 7}
HONOR_CODE = {'E': '东', 'S': '南', 'W': '西', 'N': '北',
              'P': '白', 'F': '发', 'C': '中'}


def parse_pai(code):
    """'5m' → ('man',5) ; 'E' → ('honor',1) ; '5mr' → ('man',5) 红宝当 5。"""
    if not code or code == '?':
        return None
    c = str(code).replace('r', '')
    if c in _HONOR:                      # 字牌是单字符，必须先判
        return ('honor', _HONOR[c])
    if len(c) >= 2 and c[-1] in _SUIT and c[:-1].isdigit():
        return (_SUIT[c[-1]], int(c[:-1]))
    return None


def load_review():
    with open(REVIEW, encoding='utf-8') as f:
        return json.load(f)


def iter_game_events(path):
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue


_SUIT_REV = {'man': 'm', 'pin': 'p', 'sou': 's', 'honor': None}
_HONOR_REV = {1: 'E', 2: 'S', 3: 'W', 4: 'N', 5: 'P', 6: 'F', 7: 'C'}


def tile_to_code(t):
    """主程序牌对象 → mjai 码。'5万'→'5m'，'东'→'E'。

    ★必须做这个转换★：候选 dict 里 `str(c['tile'])` 是中文（'5万'/'东'），
    而 Mortal 的 Q map 键是 mjai 码（'5m'/'E'）。不做转换则 skip_q 全满。
    """
    try:
        s, v = t.suit, int(t.value)
    except Exception:
        return None
    if s == 'honor':
        return _HONOR_REV.get(v)
    suf = _SUIT_REV.get(s)
    if suf is None:
        return None
    return '%d%s' % (v, suf)


def seat_from_tehais(path):
    """从 `start_kyoku.tehais` 直接读出我方座位号 —— **最硬的信号**。

    ★2026-10-28 新增，修的是一个静默丢数据的 bug★
    `detect_layout()` 原来只靠"review 里 trigger_actor==seat 的那些 dahai
    对应到 mjai 的哪个 actor"来投票。这套投票在 `pos_map` 的 ±6 窗口匹配
    漂移时会整体投错 —— 全量 440 局里实测 **78 局（17.7%）认错座位**。

    后果不是"结论偏一点"，而是**整局静默消失**：座位错了 ⇒
    `tehais[my_seat]` 全是不存在的位置 ⇒ 手牌为空 ⇒ `replay_game()`
    返回 0 个决策点 ⇒ 该局被跳过。所以 `real_v5.npz` 只有 **355 局**，
    而牌谱有 **440 局** —— 少掉的 85 局（其中 78 局是座位错）一直被
    当成"没数据"，其实数据在，只是没认出来。

    牌谱里**只有我自己的手牌是明牌**（其余三家全是 '?'），所以
    "可见张数 ≥13 的那一家"就是我不可能认错。实测 440 局里
    出现多家的次数为 0，唯一候选时直接返回；有歧义时返回 None，
    由调用方退回投票口径。
    """
    try:
        for ev in iter_game_events(path):
            if ev.get('type') != 'start_kyoku':
                continue
            th = ev.get('tehais') or []
            cand = [i for i, h in enumerate(th)
                    if len([x for x in (h or []) if x != '?']) >= 13]
            return cand[0] if len(cand) == 1 else None
    except Exception:
        return None
    return None


def align_review_to_dahai(review_rec, evs, my_mjai):
    """把 review 的每条记录单调对齐到 mjai 的 dahai 事件，返回 {review_idx: ev_i}。

    ★★ 为什么必须重写 ★★
    旧实现是"从当前位置往后 6 张里找 pai 相同的，找不到就硬对齐到当前位置"。
    实测全量 440 局，它给出的映射和"纯按下标对齐"只有 **53.8%** 一致，
    而且 `pos_map` 会缺项（某局 39 条 review 只映出 29 条）。

    根因是一条**语义差异**，不是精度问题：
      · 别家出牌：review 的 `trigger_pai` = 打出的那张牌（与 mjai 的 `pai` 相同）
      · **我方出牌：review 的 `trigger_pai` = 我摸到的那张牌（tsumohai），
        不是我打出去的那张**
    实测 `mjai_20261021_09213_g02`：mjai 是 `tsumo(actor=3, 6m)` →
    `dahai(actor=3, 1s)`，而 review 那一条写的是 `trigger_pai='6m'`。
    于是"按 pai 找"在我方每一步都找不到 ⇒ 往前跳 3~6 张去撞一个偶然
    相同的牌 ⇒ 整条链顺移。后果不是报错，而是**在错误的那一手问引擎**，
    于是引擎"说没得鸣/没听牌"，看起来像引擎判断差。

    现在改成 Needleman-Wunsch 单调对齐：
      · 我方记录当**通配符**（只约束 actor，不约束 pai）
      · 别家记录按 (actor, pai) 打分
      · 允许两侧都有空位（mjai 多一条 / review 少一条）
    计数相等的 273 局上，旧实现是"位置对齐 97.5% 就对"，新实现天然收敛到
    位置对齐；计数不等的 167 局（差 ±1/±2/+3）才真正需要空位。
    """
    n, m = len(review_rec), len(evs)
    if n == 0 or m == 0:
        return {}
    # review 的 actor 编号空间与 mjai 差一个旋转量，用"我方"那批推出来
    rev_my = [int(r.get('seat', -1)) for r in review_rec
              if r.get('seat') is not None]
    rev_my = rev_my[0] if rev_my else -1
    off = 0 if (my_mjai is None or rev_my < 0) else (my_mjai - rev_my) % 4

    R = []
    for r in review_rec:
        a = int(r.get('trigger_actor', -1))
        mine = (a == int(r.get('seat', -2)))
        R.append((mine, str(r.get('trigger_pai') or ''), (a + off) % 4))
    E = [(str(e.get('pai') or ''), int(e.get('actor', -1))) for e in evs]

    def sc(i, j):
        mine, pai, act = R[i]
        epai, eact = E[j]
        same_actor = (eact == act)
        if mine:
            # 我方：pai 是摸牌不是打牌 ⇒ 只认 actor
            return 3 if same_actor else 0
        if pai == epai or pai.replace('r', '') == epai.replace('r', ''):
            return 3 if same_actor else 2
        return -2 if same_actor else -3

    GAP = -1
    # dp[i][j] = 前 i 条 review / 前 j 个 dahai 的最优分
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    bt = [[0] * (m + 1) for _ in range(n + 1)]     # 0=配对 1=review空 2=dahai空
    for i in range(1, n + 1):
        dp[i][0] = dp[i - 1][0] + GAP
        bt[i][0] = 1
    for j in range(1, m + 1):
        dp[0][j] = dp[0][j - 1] + GAP
        bt[0][j] = 2
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            best = dp[i - 1][j - 1] + sc(i - 1, j - 1)
            b = 0
            v = dp[i - 1][j] + GAP
            if v > best:
                best, b = v, 1
            v = dp[i][j - 1] + GAP
            if v > best:
                best, b = v, 2
            dp[i][j] = best
            bt[i][j] = b

    pos_map = {}
    i, j = n, m
    while i > 0 and j > 0:
        b = bt[i][j]
        if b == 0:
            idx = int(review_rec[i - 1]['idx'])
            pos_map[idx] = j - 1
            i, j = i - 1, j - 1
        elif b == 1:
            i -= 1
        else:
            j -= 1
    return pos_map


def detect_layout(path, review_rec):
    """算出 review 每条记录对应 mjai 的哪个 dahai 事件下标，以及我方在文件内的 actor 编号。

    ★这是本项目最容易错的一处对齐，实测数据摆在这里★

    mjai 文件里的 `actor` 是**文件内编号**；review 的 `seat` 是**绝对座位号**，
    `trigger_actor` 又是另一套编号。三者关系靠猜必错。实测 g03：

        review  (idx, trigger_actor, seat, pai)
                 (0, 0, 2, '1s') (1, 1, 2, 'N') (2, 2, 2, '4m') (3, 3, 2, '9m')
        mjai    dahai#0 actor1 '1s'   #1 actor2 'N'   #2 actor3 'C'   #3 actor0 '9m'

    ⇒ review 的第 i 条 ↔ mjai 的 dahai#i（按**顺序**一一对应，序列几乎一致，
      个别 pai 不同是因为摸切/手切的记录口径差异）。
    ⇒ 我方（review 里 trigger_actor == seat 的那些）在 mjai 里的 actor 编号
      = 对应的 dahai 事件的 actor，直接读出来即可，不需要猜偏移。

    返回 (pos_map, my_mjai)：
      pos_map  {review_idx: dahai_event_index}  —— 按 pai 顺序匹配得到
      my_mjai  我方在 mjai 文件内的 actor 编号
    """
    evs = [e for e in iter_game_events(path) if e.get('type') == 'dahai']
    # 我方 actor：**优先用 tehais 的明牌座位**（最硬），投票只作兜底。
    my_mjai = seat_from_tehais(path)
    pos_map = align_review_to_dahai(review_rec, evs, my_mjai)
    if my_mjai is not None:
        return pos_map, my_mjai
    my_mjai = None
    votes = {}
    for r in review_rec:
        if r.get('seat') is None:
            continue
        if int(r['trigger_actor']) != int(r['seat']):
            continue
        p = pos_map.get(int(r['idx']))
        if p is None or p >= len(evs):
            continue
        a = evs[p].get('actor')
        if a is not None:
            votes[int(a)] = votes.get(int(a), 0) + 1
    if votes:
        my_mjai = max(votes, key=votes.get)
    else:
        seats = sorted(set(int(r['seat']) for r in review_rec
                           if r.get('seat') is not None))
        my_mjai = seats[0] if seats else 3
    return pos_map, my_mjai


def ctx_of(scores, my_seat, dealer, tiles_left, bakaze_i, ju_i, n_players=4):
    """把原始场况折成 6 个特征（见 CTX_KEYS）。

    ★为什么这么折★
    · `score_gap`：我和「最强对手」的差 / 10000。正值 = 我领先。
      用「最强对手」而不是「平均」，因为顺位由最近的那个人决定。
    · `rank`：当前顺位 0~1（0 = 一位）。归一化到 [0,1] 才能和别的特征同尺度。
    · `tiles_left`：活牌山剩余 / 70。终盘 → 接近 0。
    · `is_dealer`：庄家连庄收益不同，同一手牌的激进程度不同。
    · `round_prog`：场风×4 + 局数，除以 16（东风1 到 北风4）。终盘局。
    · `score_spread`：四家分差的标准差 / 10000。大 = 局面已定，
      小 = 焦灼，两者对风险的态度不同。

    全部除以固定常数（不按批归一化）⇒ 离线/运行时天然同口径。
    """
    sc = [float(x) for x in scores[:n_players]] or [25000.0] * n_players
    me = sc[my_seat] if 0 <= my_seat < len(sc) else 25000.0
    others = [v for k, v in enumerate(sc) if k != my_seat]
    best_other = max(others) if others else me
    rank = sum(1 for v in sc if v > me) / max(n_players - 1, 1)
    mean = sum(sc) / len(sc)
    spread = (sum((v - mean) ** 2 for v in sc) / len(sc)) ** 0.5
    return [float((me - best_other) / 10000.0),
            float(rank),
            float(max(tiles_left, 0) / float(LIVE_WALL_4P)),
            1.0 if int(my_seat) == int(dealer) else 0.0,
            float(min(bakaze_i * 4 + ju_i, 15) / 15.0),
            float(spread / 10000.0)]


def replay_game(path, my_seat, review_rec, pos_map=None):
    """重放一局，产出每个「我方该出牌」的 (手牌, 场面, 实际打出, Q map)。
    ★idx 对齐规则（实测确认）★
    review 的 idx = **dahai 事件的序号**，不是 mjai 事件序号、也不是
    "我方决策点数"。实测 g01：

        review:  idx0 actor0 dahai N | idx1 actor1 dahai 9s | idx2 actor2 dahai N
                 idx3 actor3 tsumo 5s | idx4 actor0 dahai 9s | ...
        mjai:    tsumo0/dahai0 N, tsumo1/dahai1 9s, tsumo2/dahai2 N,
                 tsumo3 5s/dahai3 S, tsumo0/dahai0 9s ...

    ★idx 对齐规则（实测确认）★
    review 的 idx 只对 dahai 递增，但**不能假设 idx == dahai 事件下标**：
    不同牌谱的编号方式不同（有的从 0 起、有的错位）。所以用
    `detect_layout()` 先用 pai 序列把 review 的 idx 映射到具体的
    dahai 事件下标（pos_map），这里直接按 pos_map 反查。
    """
    # pos_map: {review_idx: dahai_event_index}
    if pos_map is None:
        pos_map, _my = detect_layout(path, review_rec)
    inv = {v: k for k, v in pos_map.items()}     # dahai_event_index → review_idx

    qmap = {}
    for r in (review_rec or []):
        if r.get('trigger_actor') != r.get('seat'):
            continue
        cs = [c for c in (r.get('candidates') or [])
              if c.get('type') == 'dahai' and c.get('pai')]
        if len(cs) < 2:
            continue
        ev_i = pos_map.get(int(r['idx']))
        if ev_i is None:
            continue
        # ★同时取 Mortal 的放铳概率/期望损失★
        # review 块里 99.3% 的 dahai 候选都有这两个字段，实测是真信号：
        # 真放铳那张牌的估概率是同局其他步的 7.8 倍（t=+4.14, p=3.5e-5）。
        qmap[ev_i] = {'pai': {c['pai']: float(c.get('q') or 0.0)
                              for c in cs},
                      'hz': {c['pai']: float((c.get('review') or {}).get(
                          'total_houjuu_hai_prob_now', float('nan')))
                          for c in cs},
                      'hv': {c['pai']: float((c.get('review') or {}).get(
                          'total_houjuu_hai_value_now', float('nan')))
                          for c in cs},
                      'actual': r.get('trigger_pai'),
                      'type': r.get('trigger_type')}

    hand = []
    discards = {0: [], 1: [], 2: [], 3: []}
    melds = {0: [], 1: [], 2: [], 3: []}
    riichi = set()
    dora = []
    dealer = 0
    drawn = None                      # 本巡摸到的牌（我方）
    dahai_idx = -1                    # dahai 事件下标（qmap 的键）
    out = []
    # 场况跟踪（见 CTX_KEYS 的注释）
    ky_scores = [25000] * 4
    ky_honba = 0
    ky_kyotaku = 0
    ky_tsumo = 0
    ky_bakaze = 0
    ky_ju = 0

    for ev in iter_game_events(path):
        t = ev.get('type')
        if t == 'start_kyoku':
            hand = []
            discards = {0: [], 1: [], 2: [], 3: []}
            melds = {0: [], 1: [], 2: [], 3: []}
            riichi = set()
            drawn = None
            dealer = int(ev.get('oya') or 0)
            bakaze = ev.get('bakaze') or 'E'
            dm = ev.get('dora_marker')
            if dm:
                dora = [dm]
            # ---- 场况重置 ----
            _sc = ev.get('scores')
            if isinstance(_sc, list) and len(_sc) >= 3:
                ky_scores = [int(x or 0) for x in _sc]
            ky_honba = int(ev.get('honba') or 0)
            ky_kyotaku = int(ev.get('kyotaku') or 0)
            ky_tsumo = 0
            ky_bakaze = {'E': 0, 'S': 1, 'W': 2, 'N': 3}.get(bakaze, 0)
            ky_ju = int(ev.get('kyoku') or 1) - 1
            th = ev.get('tehais') or []
            if my_seat < len(th):
                hand = [x for x in th[my_seat] if x != '?']
            continue
        if t == 'end_kyoku':
            hand = []
            drawn = None
            continue

        if t == 'tsumo':
            act = int(ev.get('actor', -1))
            pai = ev.get('pai')
            ky_tsumo += 1                    # 每摸一张，活牌山少一张
            if act == my_seat:
                drawn = pai if (pai and pai != '?') else None
                if drawn:
                    hand.append(drawn)
            continue

        if t == 'dahai':
            dahai_idx += 1
            act = int(ev.get('actor', -1))
            pai = ev.get('pai')
            is_me = (act == my_seat)

            # 先抓快照（此时 hand 还是打之前的样子）
            snap = None
            if is_me and dahai_idx in qmap and pai:
                h_pre = list(hand)
                if pai not in h_pre:
                    # 红宝兼容：'5m' vs '5mr'
                    for k, x in enumerate(h_pre):
                        if x.replace('r', '') == pai.replace('r', ''):
                            pai_m = x
                            break
                    else:
                        pai_m = pai
                else:
                    pai_m = pai
                snap = {'hand': h_pre,
                        'discards': {k: list(v) for k, v in discards.items()},
                        'melds': {k: list(v) for k, v in melds.items()},
                        'riichi': sorted(riichi),
                        'dora': list(dora), 'dealer': dealer,
                        'bakaze': bakaze,
                        'seat': my_seat,
                        # ---- 场况（决策级，所有候选共享）----
                        'ctx': ctx_of(ky_scores, my_seat, dealer,
                                      LIVE_WALL_4P - ky_tsumo,
                                      ky_bakaze, ky_ju, len(ky_scores)),
                        'q': qmap[dahai_idx]['pai'],
                        'hz': qmap[dahai_idx].get('hz', {}),
                        'hv': qmap[dahai_idx].get('hv', {}),
                        # ★actual 必须取 mjai 的 dahai 事件★
                        # review.trigger_pai 在 trigger_type=tsumo 时是**摸到的
                        # 那张**（实测 idx3: trigger_pai=5s，但实际打的是 S），
                        # 只有 dahai 事件的 pai 才是真正打出的牌。
                        'actual': pai,
                        'actual_pre': pai_m,
                        'idx': inv.get(dahai_idx, dahai_idx),
                        'ev': dahai_idx}

            if is_me and pai:
                for k, x in enumerate(hand):
                    if x == pai or x.replace('r', '') == pai.replace('r', ''):
                        hand.pop(k)
                        break
                discards[act].append(pai)
            elif pai:
                discards[act].append(pai)
            if snap:
                out.append(snap)
            continue

        if t == 'reach_accepted':
            riichi.add(int(ev.get('actor', -1)))
            continue
        if t == 'pon':
            a = int(ev.get('actor', -1))
            melds[a].append({'type': 'pon', 'pai': ev.get('pai'),
                             'consumed': list(ev.get('consumed') or [])})
            continue
        if t == 'chi':
            a = int(ev.get('actor', -1))
            melds[a].append({'type': 'chi', 'pai': ev.get('pai'),
                             'consumed': list(ev.get('consumed') or [])})
            continue
        if t == 'daiminkan':
            a = int(ev.get('actor', -1))
            melds[a].append({'type': 'kan', 'pai': ev.get('pai'),
                             'consumed': list(ev.get('consumed') or [])})
            continue
        if t == 'ankan':
            a = int(ev.get('actor', -1))
            melds[a].append({'type': 'ankan', 'pai': ev.get('pai'),
                             'consumed': list(ev.get('consumed') or [])})
            continue
        if t == 'dora':
            dm = ev.get('dora_marker')
            if dm:
                dora.append(dm)
            continue
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0, help='0=全部')
    ap.add_argument('--out', default=os.path.join(HERE, 'buffer', 'real_v1.npz'))
    ap.add_argument('--topk', type=int, default=14)
    ap.add_argument('--keys', choices=['name', 'int'], default='name',
                    help="'int' 复现旧的盲视导出（A/B 对照用）；默认 'name' 正确")
    ap.add_argument('--skip', type=int, default=0, help='跳过前 N 个牌谱（分段跑用）')
    ap.add_argument('--idle', type=float, default=120.0,
                    help='看门狗：多少秒没有新局就落盘退出')
    args = ap.parse_args()

    os.environ['ZSMJ_NO_LOCK'] = '1'
    sys.path.insert(0, TOOLS)
    sys.path.insert(0, HERE)

    rev = load_review()
    files = sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson')))
    if args.skip:
        files = files[args.skip:]
    if args.limit:
        files = files[:args.limit]
    print('牌谱 %d 个（skip=%d），review 局数 %d'
          % (len(files), args.skip, len(rev)))

    import numpy as np
    import bb_sim2 as S

    mod = S.load_mod()
    T = mod.MahjongTile
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    terms = list(mod.SCORE_TERMS)

    def to_tile(code):
        p = parse_pai(code)
        if p is None:
            return None
        try:
            return T(p[0], p[1])
        except Exception:
            try:
                return T(suit=p[0], value=p[1])
            except Exception:
                return None

    bb = S.BlackBox(mod, GUI)
    feat_rows, aux_rows = [], []
    q_rows = []
    hz_rows = []          # Mortal 估的「这张牌现在打出去的点炮概率」
    hv_rows = []          # 对应的期望损失（点数）
    pai_rows = []         # 候选牌 mjai 码（用于把 npz 与 review 对上、排查）
    ptr = [0]
    best_l, act_l, eng_l, seed_l, turn_l = [], [], [], [], []
    # ★局名与事件下标必须落盘★
    # `seed` 是「成功局计数器」，某局失败就不递增 ⇒ 后面的 seed 整体前移。
    # 实测 v5(355 局) 与 v6(436 局) 有 275/355 个 seed 错位，任何按 seed
    # 分组的跨版本对比都会把 A 局的预测和 B 局的标签比在一起。
    # 跨版本/按局复核一律用 (name, turn)，不要用 seed。
    name_l, ev_l = [], []
    ctx_l = []            # 每个决策一行的场况（见 CTX_KEYS）
    stat = {'games': 0, 'dec': 0, 'cand': 0, 'skip_q': 0, 'skip_bb': 0,
            'skip_pts': 0, 'seats': {}}
    t0 = time.time()
    beat = {'t': time.time(), 'game': ''}

    def run():
        gi = 0
        for path in files:
            name = os.path.splitext(os.path.basename(path))[0]
            rec = rev.get(name)
            if not rec:
                continue
            # ★座位与 idx 都必须由 detect_layout 从数据里读，不能写死★
            # 实测 440 局的绝对座位分布：0=120局、1=103、2=105、3=112。
            # 早先写死 my_seat=3，导致 328 局返回 0 个决策点、被静默跳过。
            pos_map, my_mjai = detect_layout(path, rec)
            pts = replay_game(path, my_mjai, rec, pos_map)
            if not pts:
                stat['skip_pts'] = stat.get('skip_pts', 0) + 1
                continue
            stat['games'] += 1
            stat['seats'][my_mjai] = stat['seats'].get(my_mjai, 0) + 1
            for d in pts:
                q = d['q']
                hd = [to_tile(x) for x in d['hand']]
                hd = [x for x in hd if x is not None]
                if len(hd) < 2:
                    continue
                # ★★ 2026-10-28 修：键类型 + 座位口径全错 ★★
                # _setup_seat 里是 `for pos in SEATS: public_discards.get(pos)`
                # 而 SEATS = ['east','south','west','north'] —— 按**方位名**取。
                # 旧代码传 {0:..,1:..} 整数键 ⇒ get('east') 恒 None ⇒ 全部 []
                # ⇒ 引擎在「看不见任何牌河、看不见任何副露」的盲视状态下打分。
                # 这一条同时解释了：R² 只有 0.43、危险头 ρ 只有 0.33、
                # 6 个对手特征全为 0。
                #
                # 座位口径：mjai 的 actor 是文件内编号，引擎要的是方位名，
                # 且必须按 (actor - dealer) % 4 折算 —— 因为 _setup_seat 把
                # a._get_my_abs_seat_num 覆盖成 _SEAT_IDX[seat]（0=东），
                # 引擎内部所有"绝对座位号"都是**风位序**，不是 actor 序号。
                _SEATNAME = ('east', 'south', 'west', 'north')
                _dl = int(d.get('dealer') or 0)

                def wind_of(actor, _dl=_dl):
                    return _SEATNAME[(int(actor) - _dl) % 4]

                if args.keys == 'int':
                    # 复现旧行为（盲视 + 座位写死），只用于 A/B 对照
                    def _key(s):
                        return s
                    _seat_name = 'south'
                    _riichi_names = [_SEATNAME[s] for s in d['riichi']
                                     if 0 <= s < 4]
                else:
                    def _key(s):
                        return wind_of(s)
                    _seat_name = wind_of(d['seat'])
                    _riichi_names = [wind_of(s) for s in d['riichi']
                                     if 0 <= s < 4]

                pub = {}
                for s in range(4):
                    lst = []
                    for c in d['discards'].get(s, []):
                        t = to_tile(c)
                        if t is not None:
                            lst.append(t)
                    pub[_key(s)] = lst
                dor = [to_tile(x) for x in d['dora']]
                dor = [x for x in dor if x is not None]
                # melds 转主程序格式：{'type','tiles':[牌对象,...]}
                # ★主程序 L2589 用的是 meld['tiles']（牌对象 list），
                #   不是 mjai 的 pai/consumed ★
                #
                # ★★ 2026-10-28 修：副露张数一直算错 ★★
                # 旧代码 `tys = [base]*n; tys += consumed` 会多算：
                #     碰 3+2=5 张、吃 3+2=5 张、杠 4+3=7 张
                # 而 bb_selfplay.py 的参照实现是：
                #     碰   [discarded]*3          （L469，3 张同牌）
                #     杠   [discarded]*4          （L480，4 张同牌）
                #     吃   used + [discarded]     （L498，2 张手牌 + 被打的那张）
                # 张数错了 ⇒ is_open_hand / _open_hand_yaku_routes 判不出来
                # ⇒ route_kill / yaku_reach / call_keep / meld_read 集体归零。
                # 这是「6 个死特征」里 5 个的直接原因。
                ml = {}
                for s in range(4):
                    arr = []
                    for m in d['melds'].get(s, []):
                        tys = []
                        base = to_tile(m.get('pai'))
                        consumed = [tc for tc in (to_tile(c)
                                                  for c in (m.get('consumed') or []))
                                    if tc is not None]
                        if m['type'] == 'chi':
                            # 吃：2 张手牌 + 被打出的那张
                            if base is not None:
                                tys = consumed + [base]
                            else:
                                tys = consumed
                        elif m['type'] in ('kan', 'ankan'):
                            # 杠：4 张同牌（暗杠 consumed 就是 4 张，用 consumed 更准）
                            tys = consumed if len(consumed) == 4 else (
                                [base] * 4 if base is not None else consumed)
                        else:
                            # 碰：3 张同牌
                            tys = [base] * 3 if base is not None else consumed
                        if tys:
                            arr.append({'type': m['type'], 'tiles': tys})
                    ml[_key(s)] = arr
                # ★接口口径（照抄 bb_selfplay.py L99~105）★
                #   dora_ind       = 单张牌（不是 list）
                #   riichi_players = 方位名集合，且已折成风位序
                _BAKAZE = {'E': '东', 'S': '南', 'W': '西', 'N': '北'}
                try:
                    best, verdict, diag = bb.decide(
                        hd, pub, ml,
                        dor[0] if dor else None,
                        _riichi_names,
                        is_dealer=(d['dealer'] == d['seat']),
                        round_wind=_BAKAZE.get(d.get('bakaze'), '东'),
                        seat=_seat_name)
                except Exception:
                    stat['skip_bb'] += 1
                    continue
                cands = getattr(bb.app, '_last_candidates', None) or []
                if not cands:
                    stat['skip_bb'] += 1
                    continue
                # 只保留在 Mortal 候选里的牌（要有 Q 才能监督）
                rows, qs = [], []
                for c in cands[:args.topk]:
                    code = tile_to_code(c['tile'])
                    if code is None or code not in q:
                        continue
                    rows.append((c, code))
                    qs.append(q[code])
                if len(rows) < 2:
                    stat['skip_q'] += 1
                    continue
                base = len(feat_rows)
                hzmap = d.get('hz') or {}
                hvmap = d.get('hv') or {}
                for c, _code in rows:
                    phi = c.get('phi') or {}
                    feat_rows.append([float(phi.get(t, 0.0)) for t in terms])
                    aux_rows.append([float(c.get(k) or 0.0) for k in AUX_KEYS])
                    # 缺字段填 NaN 而不是 0 —— 0 会被误当成「绝对安全」
                    hz_rows.append(float(hzmap.get(_code, float('nan'))))
                    hv_rows.append(float(hvmap.get(_code, float('nan'))))
                    pai_rows.append(_code)
                qs_arr = np.asarray(qs, dtype=np.float32)
                q_rows.extend(qs_arr.tolist())
                b_i = int(np.argmax(qs_arr))
                a_code = d['actual']
                a_i = -1
                for k, (_c, code) in enumerate(rows):
                    if code == a_code:
                        a_i = k
                        break
                if a_i < 0:
                    stat['skip_actual'] = stat.get('skip_actual', 0) + 1
                    continue
                # ★记录「引擎自己推荐的那张牌」在块内的下标★
                # 动机：npz 里的 `actual` 是**真实玩家**打出的牌，不是引擎的选择。
                # 以前把 actual 当成"引擎实际选择"来算 Q 损失，口径是错的。
                # 候选块的行序看起来是「第0行=引擎推荐，其余按 total_score 递增」，
                # 但没有字段能证实。这里显式存下来，才能做「模型 vs 引擎」的对照。
                ep_i = -1
                for k, (c, _code) in enumerate(rows):
                    try:
                        if str(c['tile']) == str(best):
                            ep_i = k
                            break
                    except Exception:
                        pass
                ptr.append(len(feat_rows))
                best_l.append(base + b_i)
                act_l.append(base + a_i if a_i >= 0 else -1)
                eng_l.append(base + ep_i if ep_i >= 0 else -1)
                seed_l.append(gi)
                turn_l.append(d['idx'])
                name_l.append(name)
                ev_l.append(int(d.get('ev', -1)))
                # ★场况按「决策」记一行，不是按候选★
                # 同一次决策里所有候选共享同一个场况 —— 如果按候选重复存，
                # 会让 npz 大一倍，还会诱使下游把它当候选级特征用。
                ctx_l.append(d.get('ctx') or [0.0] * len(CTX_KEYS))
                stat['dec'] += 1
                stat['cand'] += len(rows)
                if ep_i == 0:
                    stat['ep_row0'] = stat.get('ep_row0', 0) + 1
            gi += 1
            beat['t'] = time.time()
            beat['game'] = name
            if gi % 10 == 0:
                print('  %d 局 / %d 决策 / %d 候选  (%.0fs)'
                      % (stat['games'], stat['dec'], stat['cand'],
                         time.time() - t0), flush=True)

    def save(reason):
        """落盘（正常结束 / 看门狗共用）。原子替换，避免半截 npz。"""
        out = (args.out if os.path.isabs(args.out)
               else os.path.join(HERE, args.out))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        tmp = out + '.tmp.npz'
        np.savez_compressed(
            tmp,
            feats=np.asarray(feat_rows, dtype=np.float32),
            aux=np.asarray(aux_rows, dtype=np.float32),
            q=np.asarray(q_rows, dtype=np.float32),
            hz=np.asarray(hz_rows, dtype=np.float32),
            hv=np.asarray(hv_rows, dtype=np.float32),
            pai=np.asarray(pai_rows),
            ptr=np.asarray(ptr, dtype=np.int64),
            best=np.asarray(best_l, dtype=np.int64),
            actual=np.asarray(act_l, dtype=np.int64),
            engine=np.asarray(eng_l, dtype=np.int64),
            ctx=np.asarray(ctx_l, dtype=np.float32).reshape(-1, len(CTX_KEYS)),
            ctx_keys=np.asarray(CTX_KEYS),
            name=np.asarray(name_l),
            ev=np.asarray(ev_l, dtype=np.int32),
            seed=np.asarray(seed_l, dtype=np.int32),
            turn=np.asarray(turn_l, dtype=np.int32),
            terms=np.asarray(terms),
            aux_keys=np.asarray(AUX_KEYS),
        )
        os.replace(tmp, out)
        print('[%s] 落盘 %d 局 / %d 决策 → %s'
              % (reason, stat['games'], stat['dec'], out), flush=True)
        return out

    def watchdog():
        """worker 卡死时兜底落盘退出。

        ★为什么需要★ 2026-10-28 审计脚本在第 380 局之后静默挂死过一次
        （CPU 停在 82s、日志不再前进、进程不退）：worker 是 daemon 线程，
        主线程停在 `mainloop()` 等它结束，一旦 worker 卡在引擎内部的
        `Event.wait` / 模态框上，两边互等就再也退不出来。
        导出要跑 4000+ 次引擎，比审计更容易撞上。
        """
        while True:
            time.sleep(2.0)
            if not th.is_alive():
                return
            idle = time.time() - beat['t']
            if idle > args.idle:
                print('\n!! 看门狗：%s 已卡 %.0fs，落盘退出'
                      % (beat['game'], idle), flush=True)
                try:
                    save('watchdog')
                finally:
                    os._exit(0)

    th = threading.Thread(target=run, daemon=True)
    threading.Thread(target=watchdog, daemon=True).start()
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()
    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    try:
        th.join(timeout=60)
        bb.close()
    except Exception:
        pass

    if not feat_rows:
        print('!! 没导出任何样本')
        print('   统计：%s' % stat)
        return 1

    _out = save('done')
    print('\n导出完成：%d 局 / %d 决策 / %d 候选 / %.0fs'
          % (stat['games'], stat['dec'], stat['cand'], time.time() - t0))
    print('  跳过：无Q候选 %d / 黑盒失败 %d / 零决策点 %d'
          % (stat['skip_q'], stat['skip_bb'], stat.get('skip_pts', 0)))
    print('  座位分布：%s（座位从 review 自动读取，不写死）'
          % dict(sorted(stat.get('seats', {}).items())))
    print('  引擎推荐落在候选块第0行：%d/%d = %.1f%%'
          % (stat.get('ep_row0', 0), stat['dec'],
             100.0 * stat.get('ep_row0', 0) / max(1, stat['dec'])))
    _hz = np.asarray(hz_rows, dtype=np.float64)
    _ok = int(np.isfinite(_hz).sum())
    print('  放铳概率标签：%d/%d = %.1f%% 覆盖（中位 %.4f）'
          % (_ok, len(_hz), 100.0 * _ok / max(1, len(_hz)),
             float(np.nanmedian(_hz)) if _ok else -1))
    # ---------- NN 层到底有没有生效 ----------
    # 只看「改判次数」就够了：0 次说明 hook 没挂上或没触发，
    # 导出的 npz 与 NN 关完全一样，后面的对照会得到一堆 0.0000。
    try:
        import neural_brain as _nb
        _st = _nb.stats()
        print('  NN：policy=%d  候选打分调用 %d 次  最终改判 %d 次  (ckpt=%s)'
              % (_st['policy_id'], _st['n_call'], _st['n_flip'],
                 _st.get('ckpt_value', '?')))
    except Exception as _e:
        print('  NN：未加载（%r）' % (_e,))
    print('→ %s (%.1f MB)' % (_out, os.path.getsize(_out) / 1e6))

    # ---------- 特征活性体检 ----------
    # 「6 个死特征」是靠这一步发现的，导出后必须看一眼再拿去训练。
    _F = np.asarray(feat_rows, dtype=np.float64)
    _A = np.asarray(aux_rows, dtype=np.float64)
    print('\n特征活性（std=0 的就是空壳，喂给模型只会白占维度）：')
    for j, nm in enumerate(terms):
        sd = float(_F[:, j].std())
        mark = '  ← 空壳' if sd < 1e-9 else ''
        print('  %-14s std=%8.3f%s' % (nm, sd, mark))
    for j, nm in enumerate(AUX_KEYS):
        sd = float(_A[:, j].std())
        mark = '  ← 空壳' if sd < 1e-9 else ''
        print('  aux.%-10s std=%8.3f%s' % (nm, sd, mark))
    return 0


if __name__ == '__main__':
    sys.exit(main())
