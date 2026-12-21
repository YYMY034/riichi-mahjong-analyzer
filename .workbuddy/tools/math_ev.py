# -*- coding: utf-8 -*-
"""麻將数学核 —— 把"数学邪修"框架落成可计算实现。

公式编号对应用户提供的 25 条（能用于出牌决策的部分）：
  #1 向听数             —— S.shanten（精确 DFS，已有）
  #2 和牌概率累积         —— win_prob：P(N)=1-(1-u/U)^N 的逐巡 DP 版
  #3 牌效率             —— accept_map 活进张 / 牌山剩
  #4 进张期望           —— accept_map 的活张加权和
  #5 巡目和牌率          —— win_prob 的逐巡边缘化
  #6 期望摸到有效牌巡目   —— expected_advance_turn（内部）
  #7 最优策略           —— MathBrain 对全部候选 argmax EV
  #8 攻守判断           —— EV_push vs EV_fold 统一进 argmax（不设独立阈值）
  #9 立直期望           —— riichi_ev
  #10 打点期望          —— E_WIN 常量（后续可从牌谱标定）
  #11/#24 振听判据      —— is_furiten（听牌 ∩ 自己河）
  #12 守备效率          —— defense_efficiency（安全牌占比）
  #13 巡目价值衰减      —— turn_value（当前未用于主决策，留接口）
  #15/#16 符数/满贯      —— score_of（标准点数表 + 满贯阈值）
  #25 综合和了期待      —— ev_discard = P_win*E_win − P_deal*E_loss

设计纪律（见 preflight-gate 记忆）：
  · 本模块**独立于主程序**，只 import bb_sim2 的基础原语（shanten/ukeire/牌张表）；
  · 所有概率模型显式参数化（P_DEAL_* / E_WIN / E_LOSS / RIICHI_*），可标定；
  · 不做"看起来很数学"但无数据支撑的公式（#17-23 的役种概率对出牌
    决策无增量，跳过并注明）。
"""
import bb_sim2 as S

# ── 参数（v1 用经验常量，后续用牌谱标定） ──────────────────────
E_WIN = 3800          # 一次和牌的期望点数（联盟均值附近）
E_WIN_RIICHI = 5200   # 立直和牌（+1番 + 里宝机会）
E_LOSS = 6000         # 一次放铳的期望损失（含大炮尾部）
STICK = 1000          # 立直棒
RIICHI_MIN_P = 0.35   # 立直最低胜率门槛（v2：首轮实测 31 立直仅 12 和，
                      # 18% 太松——P_win 模型对窄听高估，门槛上抬补偿）
# 对"立直家"的单张放铳概率模型
P_DEAL_GENBUTSU = 0.0     # 现物（其河里有）绝对安全
P_DEAL_SUJI = 0.03        # 筋牌（±3 在河里）
P_DEAL_HONOR2 = 0.02      # 字牌见 2 张
P_DEAL_HONOR3 = 0.005     # 字牌见 3 张
P_DEAL_BASE = 0.085       # 无信息中张
P_DEAL_DORA = 0.11        # 宝牌/宝牌筋附近的额外风险（v1 简化：宝牌本身）


def counts(hand):
    return S.counts_of(hand)


def shanten(c, nm):
    """#1 向听数（14 张 -1=和牌，13 张 0=听牌）。"""
    return S.shanten(c, nm)


def accept_map(c13, nm, seen):
    """#3/#4 进张：返回 {tile: 活张}，加一张后向听下降的牌。"""
    base = S.shanten(c13, nm)
    out = {}
    for i in range(34):
        if c13[i] >= 4:
            continue
        c13[i] += 1
        s = S.shanten(c13, nm)
        c13[i] -= 1
        if s < base:
            out[i] = max(0, 4 - seen[i])
    return out


def wait_map(c13, nm, seen):
    """听牌的和牌张：{tile: 活张}。"""
    out = {}
    for i in range(34):
        if c13[i] >= 4:
            continue
        c13[i] += 1
        s = S.shanten(c13, nm)
        c13[i] -= 1
        if s < 0:
            out[i] = max(0, 4 - seen[i])
    return out


# 未来听牌的宽度折价：1 向听的"进张宽度"不等于听牌后的等待宽度
# （进张是多种打法的并集，平均等待更窄）。0.6 是经验值。
TENPAI_UKE_DISCOUNT = 0.6
# 多向听的推进折价：进张数在多向听里是"多条路径的并集"，不能逐级沿用
# （4 向听 60 进张 ≠ 每巡 60/墙 的推进率）。按层数放大分母：
# p_adv = uke/(wall*LEVEL_SCALE[sh])，且封顶 0.6（真实推进率区间）。
LEVEL_SCALE = {1: 1.0, 2: 2.2, 3: 4.0, 4: 6.0, 5: 8.0, 6: 10.0, 7: 12.0,
               8: 14.0}


def win_prob(sh, uke_live, wall, turns, uke_tenpai=None):
    """#2/#5/#6 累积和牌概率（逐巡 DP）。

    每巡：若未听牌，以 p_adv 概率降一向听（降 sh 次到听牌）；
    听牌后每巡以 p_tenpai 概率和牌。返回 P(在 turns 巡内和牌)。
    """
    if turns <= 0 or wall <= 0 or uke_live <= 0:
        return 0.0
    if uke_tenpai is None:
        uke_tenpai = (uke_live if sh <= 0
                      else uke_live * TENPAI_UKE_DISCOUNT)
    scale = LEVEL_SCALE.get(int(max(0, sh)), 14.0)
    p = min(0.6, uke_live / (float(wall) * scale))
    pt = min(0.6, max(0.0, uke_tenpai) / float(wall))
    if sh <= 0:
        return 1.0 - (1.0 - pt) ** turns
    # 需要 sh 次推进：DP 分布在 {sh, sh-1, ..., 0}
    dist = [0.0] * (sh + 1)
    dist[0] = 1.0                      # dist[k] = 概率质量在"还差 sh-k 步"
    pwin = 0.0
    for _ in range(turns):
        new = dist[:]
        for k in range(sh + 1):
            m = dist[k]
            if m <= 0:
                continue
            if k < sh:                 # 未听牌：推进
                new[k] -= m * p
                new[k + 1] += m * p
            else:                      # 听牌：和牌或继续
                pwin += m * pt
                new[k] -= m * pt
        dist = new
    return pwin


def turn_value(t, tau=12.0):
    """#13 巡目价值衰减 V(t)=exp(-t/τ)（接口保留）。"""
    import math
    return math.exp(-t / tau)


# ── 点数表 ───────────────────────────────────────────────────
def _base_points(han, fu):
    if han >= 13:
        return 8000            # 役满
    if han >= 11:
        return 6000            # 三倍满
    if han >= 8:
        return 4000            # 倍满
    if han >= 6:
        return 3000            # 跳满
    b = fu * (2 ** (2 + han))
    return min(b, 2000)        # 满贯封顶


def score_of(han, fu, dealer=False, tsumo=False):
    """#15/#16 符数/番数 → 点数（标准表，支付额向上进位到百）。

    规则：基本点 b=fu·2^(2+番)，荣和=b×4(子)/×6(亲)，自摸=各家 b(子)/
    2b(亲)；每笔支付向上进位到 100。满贯及以上用固定值。
    """
    import math as _m
    b = _base_points(han, fu)
    def _up(x):
        return int(_m.ceil(x / 100.0) * 100)
    if tsumo:
        per = _up(b * (2 if dealer else 1))
        return per * 3
    return _up(b * (6 if dealer else 4))


# ── 危险度模型（#12 的一部分） ────────────────────────────────
def _visible(seen, i):
    return seen[i]


def p_deal_one(i, river, seen):
    """单张对"一个立直家"的放铳概率（河=该家舍牌 34 数组）。"""
    if river[i] > 0:
        return P_DEAL_GENBUTSU                     # 现物
    suit, v = S.KINDS[i]
    if suit != 'honor':
        # 筋：±3 同花色在河里
        lo = i - 3 if v > 3 else None
        hi = i + 3 if v < 7 else None
        if ((lo is not None and river[lo] > 0)
                or (hi is not None and river[hi] > 0)):
            return P_DEAL_SUJI
        return P_DEAL_BASE
    vis = seen[i]
    if vis >= 3:
        return P_DEAL_HONOR3
    if vis >= 2:
        return P_DEAL_HONOR2
    return P_DEAL_BASE


def p_deal(i, rivers, seen, dora_indices=(), open_rivers=(), wall=None):
    """对 m 个立直家(+副露家)的联合放铳概率 1-∏(1-p_s)。

    open_rivers: 副露 ≥2 的对手河（无立直也能荣和 ⇒ 按 0.6 倍计）。
    wall: 传了就做巡目缩放（越晚越危险）。
    """
    q = 1.0
    for rv in rivers:
        p = p_deal_one(i, rv, seen)
        if i in dora_indices and p > 0:
            p = min(0.5, p * 1.3)
        q *= (1.0 - p)
    for rv in open_rivers:
        p = p_deal_one(i, rv, seen) * OPEN_THREAT_FACTOR
        if i in dora_indices and p > 0:
            p = min(0.5, p * 1.3)
        q *= (1.0 - p)
    pd = 1.0 - q
    if wall is not None:
        pd = min(0.6, pd * turn_danger_factor(wall))
    return pd


def defense_efficiency(c, rivers):
    """#12 守备效率：手里对全部立直家安全的牌占比。"""
    n = sum(c)
    if not n:
        return 0.0
    safe = 0
    for i in range(34):
        if c[i] and all(rv[i] > 0 for rv in rivers):
            safe += c[i]
    return safe / float(n)


def is_furiten(waits, own_river):
    """#11/#24 振听：听牌集合 ∩ 自己河 非空 ⇒ 不能荣和。"""
    return any(own_river[w] > 0 for w in waits)


# ── 核心：单张弃牌的期望 (#25) ────────────────────────────────
FURITEN_WIN_DISCOUNT = 0.40   # 振听听牌只能自摸 ⇒ 和牌概率打骨折
# 【v3】流局听牌费的价值：4 人麻将流局时，听牌者平分未听者的 3000 点
# （2 听 2 未听 ⇒ 各 +1500）。原模型忽略该项 ⇒ 末盘"弃和保安全"被
# 系统性低估（实盘表现=末盘过弃、无谓未听罚）。
TENPAI_DRAW_VALUE = 1000      # 期望值（含 1 听 3 未听的情形）
# 【v3】副露对手的威胁：无立直也能荣和（引擎侧叫"等效威胁"，
# 11-13 实盘 4 笔危 0-3 盲区炮 -26.6k 的教训）。按立直家基准的 0.6 倍计。
OPEN_THREAT_FACTOR = 0.60
# 【v3】巡目缩放：对手的听牌在终盘更"坐实"，同样的无信息牌越晚越危险。
# factor = clamp(1.45 - wall/100, 0.7, 1.4)
def turn_danger_factor(wall):
    return max(0.7, min(1.4, 1.45 - float(wall) / 100.0))


def ev_discard(i, c14, nm, seen, rivers, wall, turns, dora_indices=(),
               own_river=None, open_rivers=()):
    """打 i 的综合期望 = P_win*E_win − P_deal*E_loss。

    c14: 14 张 counts（含摸牌）；nm: 副露数；own_river: 自己河 counts
    （振听的听牌不能荣和 ⇒ P_win 按 FURITEN_WIN_DISCOUNT 折价）。
    返回 dict(sh, uke, pwin, pdeal, ev, furiten)。
    """
    c = list(c14)
    c[i] -= 1
    sh = S.shanten(c, nm)
    furi = False
    if sh <= 0:
        wmap = wait_map(c, nm, seen)
        uke = sum(wmap.values())
        if own_river is not None:
            furi = is_furiten(list(wmap.keys()), own_river)
    else:
        uke = sum(accept_map(c, nm, seen).values())
    pw = win_prob(sh, uke, wall, turns)
    if furi:
        pw *= FURITEN_WIN_DISCOUNT
    pd = p_deal(i, rivers, seen, dora_indices, open_rivers, wall=wall)
    # 流局听牌费：听牌本身有兑现价值（3 人未听时 +1000/人）
    if sh <= 0:
        p_draw_tp = 1.0
    elif uke > 0:
        _scale = LEVEL_SCALE.get(int(sh), 14.0)
        _pa = min(0.6, uke / (float(wall) * _scale)) if wall else 0.0
        p_draw_tp = min(0.95, 1.0 - (1.0 - _pa) ** max(0, turns))
    else:
        p_draw_tp = 0.0
    ev = pw * E_WIN - pd * E_LOSS + p_draw_tp * TENPAI_DRAW_VALUE
    return dict(sh=sh, uke=uke, pwin=pw, pdeal=pd, ev=ev, furiten=furi)


def counts_from_seen_own(seen, c):
    """占位：振听由调用方用自有河判断（v1 不在 EV 内建模）。"""
    return [0] * 34


def riichi_gain(pwin, base_ev_win=E_WIN):
    """#9 立直增量 EV：胜率 × (打点提升+棒回收) − 未和时棒损失。"""
    return (pwin * (E_WIN_RIICHI - base_ev_win + STICK)
            - (1.0 - pwin) * STICK)


def should_riichi(pwin, uke, menzen, tenpai, furiten):
    """#9 立直判据：门清听牌、非振听、活张≥4（v2 上抬）、EV 增量为正。"""
    if not (menzen and tenpai and not furiten) or uke < 4:
        return False
    if pwin < RIICHI_MIN_P:
        return False
    return riichi_gain(pwin) > 0
