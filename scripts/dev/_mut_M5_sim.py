# -*- coding: utf-8 -*-
"""黑盒模拟实战台 v2 —— 全面仿真（役种 / 吃碰杠 / 宝牌 / 点数 / 番数）

## v1 的四个边界，v2 全部补齐

| 维度 | v1 | v2 |
|---|---|---|
| 副露 | 完全不实现 | 吃 / 碰 / 明杠 / 暗杠 / 加杠 |
| 振听 | 不判 | 舍て牌振听（听牌集 ∩ 自家舍牌 ≠ ∅ ⇒ 不能荣和）|
| 对手立直 | 不立直 | 四家都能立直，含一发、裏ドラ |
| 对手防守 | 从不防守 | 立直后按"现物 > 字牌 > 幺九"降り |
| 宝牌 | 无 | 表宝 / 赤宝 3 枚 / 裏宝 / 杠宝 |
| 点数 | 无 | 完整收支（荣和 / 自摸 / 立直棒 / 流局听牌料）|
| 特殊 | 无 | 海底 / 河底 / 岭上 |

## 计分口径

一律走项目自带的 `YakuAnalyzer`（已用 `verify_yaku.py` 17 项对账雀魂段位场，
17/17 PASS）。**宝牌番数由本文件另加** —— `YakuAnalyzer` 不数宝牌
（`is_red` 只用于界面显示，`compare=False` 不进任何判据）。

注意 `analyze_yaku_detail()` 的接口约定（踩过两次坑）：
  · `hand_tiles` 必须是**恰好 14 张**，且**已包含副露那 3 张**；
  · 杠的 4 张里只把前 3 张算进 14 张，第 4 张只在 `melds` 里体现；
  · `melds` 只用来告诉它"哪些刻子是明的""哪个是杠"。

## 配对对照

同一 seed、同一副牌山，四家摸到的牌与对手行为**完全相同**，
只有我方策略不同 ⇒ 差异只能归因于策略。对手一律用「牌效 + 副露」，
在两种策略下是同一套人，保证对照干净。

用法：
  ZSMJ_NO_LOCK=1 <系统Python3.14> bb_sim2.py --games 30 --seed 9000
  ZSMJ_NO_LOCK=1 <系统Python3.14> bb_sim2.py --games 30 --policies bbm,eff,effc
"""
import argparse
import importlib.util
import json
import os
import random
import sys
import threading
import time
from collections import Counter
from functools import lru_cache

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
os.environ['ZSMJ_NO_LOCK'] = '1'
sys.stdout.reconfigure(encoding='utf-8')

# ══════════════════════════════════════════════════════════════
# 牌
# ══════════════════════════════════════════════════════════════
SUITS = ('man', 'pin', 'sou')
HONOR_CN = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}
KINDS = [(s, v) for s in SUITS for v in range(1, 10)] + \
        [('honor', v) for v in range(1, 8)]
KIDX = {k: i for i, k in enumerate(KINDS)}
YAOCHU = {0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33}

_MK = None          # 由 load_mod() 注入 MahjongTile 构造器


def t2i(t):
    return KIDX[(t.suit, t.value)]


def i2name(i):
    s, v = KINDS[i]
    if s == 'man':
        return '%d万' % v
    if s == 'pin':
        return '%d筒' % v
    if s == 'sou':
        return '%d条' % v
    return HONOR_CN[v]


# 宝牌指示牌 → 宝牌（雀魂：数牌 9→1，风 北→东，三元 中→白）
DORA_NEXT = {}
for _s in SUITS:
    for _v in range(1, 9):
        DORA_NEXT[(_s, _v)] = (_s, _v + 1)
    DORA_NEXT[(_s, 9)] = (_s, 1)
for _v in (1, 2, 3):
    DORA_NEXT[('honor', _v)] = ('honor', _v + 1)
DORA_NEXT[('honor', 4)] = ('honor', 1)
for _v in (5, 6):
    DORA_NEXT[('honor', _v)] = ('honor', _v + 1)
DORA_NEXT[('honor', 7)] = ('honor', 5)


def counts_of(tiles):
    c = [0] * 34
    for t in tiles:
        c[t2i(t)] += 1
    return c


# ══════════════════════════════════════════════════════════════
# 向听（支持副露）
# ══════════════════════════════════════════════════════════════
@lru_cache(maxsize=400000)
def _shanten_std(c, n_melds=0):
    """标准形向听。c = 34 长 tuple（**仅暗手**），n_melds = 已有副露数。"""
    c = list(c)
    best = [8]

    def dfs(i, mentsu, taatsu, pair):
        while i < 34 and c[i] == 0:
            i += 1
        if i >= 34:
            tt = min(taatsu, max(0, 4 - n_melds - mentsu))
            v = 8 - 2 * (mentsu + n_melds) - tt - (1 if pair else 0)
            if v < best[0]:
                best[0] = v
            return
        dfs(i + 1, mentsu, taatsu, pair)                      # 弃孤张
        if c[i] >= 3:                                          # 刻子
            c[i] -= 3
            dfs(i, mentsu + 1, taatsu, pair)
            c[i] += 3
        if i < 27 and i % 9 <= 6 and c[i + 1] and c[i + 2]:     # 顺子
            c[i] -= 1
            c[i + 1] -= 1
            c[i + 2] -= 1
            dfs(i, mentsu + 1, taatsu, pair)
            c[i] += 1
            c[i + 1] += 1
            c[i + 2] += 1
        if c[i] >= 2:                                          # 对子
            if not pair:
                c[i] -= 2
                dfs(i, mentsu, taatsu, True)
                c[i] += 2
            c[i] -= 2
            dfs(i, mentsu, taatsu + 1, pair)
            c[i] += 2
        if i < 27:                                             # 搭子
            if i % 9 <= 7 and c[i + 1]:
                c[i] -= 1
                c[i + 1] -= 1
                dfs(i, mentsu, taatsu + 1, pair)
                c[i] += 1
                c[i + 1] += 1
            if i % 9 <= 6 and c[i + 2]:
                c[i] -= 1
                c[i + 2] -= 1
                dfs(i, mentsu, taatsu + 1, pair)
                c[i] += 1
                c[i + 2] += 1

    dfs(0, 0, 0, False)
    return best[0]


def shanten(counts34, n_melds=0):
    """综合向听：标准形 / 七对子 / 国士 取最小（七对子·国士只门清）。"""
    c = tuple(counts34)
    best = _shanten_std(c, n_melds)
    if n_melds == 0:
        pairs = sum(1 for x in c if x >= 2)
        kinds = sum(1 for x in c if x >= 1)
        chii = 6 - pairs + max(0, 7 - kinds)
        if chii < best:
            best = chii
        ky = sum(1 for i in YAOCHU if c[i] >= 1)
        hp = any(c[i] >= 2 for i in YAOCHU)
        kok = 13 - ky - (1 if hp else 0)
        if kok < best:
            best = kok
    return best


def ukeire(counts34, n_melds=0, base=None):
    """有效进张枚数（扣掉自己已见的）。"""
    c = list(counts34)
    if base is None:
        base = shanten(c, n_melds)
    total = 0
    for i in range(34):
        if c[i] >= 4:
            continue
        old = c[i]
        c[i] = old + 1
        if shanten(c, n_melds) < base:
            total += 4 - old
        c[i] = old
    return total


# ══════════════════════════════════════════════════════════════
# 手牌形状
# ══════════════════════════════════════════════════════════════
def meld_tiles(melds):
    """副露占用的 14 张额度（杠只算 3 张）。"""
    out = []
    for m in melds:
        out.extend(list(m['tiles'])[:3])
    return out


def is_menzen(melds):
    """门清：无副露，或只有暗杠。"""
    return all(m.get('type') == 'ankan' for m in melds)


def full14(concealed, melds):
    """拼成 YakuAnalyzer 要的 14 张（含副露，杠取前 3）。"""
    return list(concealed) + meld_tiles(melds)


def dora_count(tiles, indicators):
    """宝牌数 = 指示牌对应牌的张数 + 赤宝张数（赤宝只算一次）。"""
    n = 0
    for ind in (indicators or []):
        dk = DORA_NEXT[(ind.suit, ind.value)]
        for t in tiles:
            if (t.suit, t.value) == dk:
                n += 1
    for t in tiles:
        if getattr(t, 'is_red', False):
            n += 1
    return n


def wait_tiles(concealed13, n_melds):
    """听牌集（只看和了形，不看役）。返回 set of 34-index。"""
    c = counts_of(concealed13)
    out = set()
    for i in range(34):
        if c[i] >= 4:
            continue
        c[i] += 1
        if shanten(c, n_melds) == -1:
            out.add(i)
        c[i] -= 1
    return out


# ══════════════════════════════════════════════════════════════
# 牌山
# ══════════════════════════════════════════════════════════════
def build_wall(rng, MahjongTile):
    """136 张，每花色 1 张赤 5（共 3 枚，雀魂口径）。"""
    wall = [(i, False) for i in range(34) for _ in range(4)]
    for s in SUITS:
        idx5 = KIDX[(s, 5)]
        for j, (k, red) in enumerate(wall):
            if k == idx5:
                wall[j] = (k, True)
                break
    rng.shuffle(wall)
    return [MahjongTile(KINDS[k][0], KINDS[k][1], red) for k, red in wall]


SEATS = ['east', 'south', 'west', 'north']
WIND_NUM = {'east': 1, 'south': 2, 'west': 3, 'north': 4}
# 方位名 → 绝对座位号（雀魂：0=东 1=南 2=西 3=北）
_SEAT_IDX = {s: i for i, s in enumerate(SEATS)}
# 方位名 → 门风汉字（`turn_manager.set_player_wind` 的入参）
_WIND_CHAR = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}


def next_seat(s):
    return SEATS[(SEATS.index(s) + 1) % 4]


def new_player(seat, hand):
    return {'seat': seat, 'hand': list(hand), 'melds': [], 'riichi': False,
            'ippatsu': False, 'discards': [], 'tsumogiri': [],
            'furiten': False, 'waits': set(), 'pass_ron': False}


# ══════════════════════════════════════════════════════════════
# 和了判定 + 计分
# ══════════════════════════════════════════════════════════════
def check_win(YA, pl, win_tile, is_tsumo, is_richi, round_wind, seat_wind,
              is_dealer, dora_ind, ura_ind, extra=None):
    """返回 None（没和）或 dict（番/符/宝牌/打点）。"""
    melds = pl['melds']
    nm = len(melds)
    c14 = list(pl['hand']) if is_tsumo else list(pl['hand']) + [win_tile]
    # 先做便宜的"和了形"预筛，不成立就不进昂贵的役种分析
    if shanten(counts_of(c14), nm) != -1:
        return None

    h14 = full14(c14, melds)
    ctx = dict(extra or {})
    ctx['is_dealer'] = is_dealer
    try:
        r = YA.analyze_yaku_detail(
            h14, winning_tile=win_tile, is_menzen=is_menzen(melds),
            is_richi=is_richi, is_tsumo=is_tsumo, round_wind=round_wind,
            seat_wind=seat_wind, melds=melds, context=ctx)
    except Exception:
        return None
    if not r.get('is_win_form'):
        return None

    ym = int(r.get('yakuman') or 0)
    yaku_han = int(r.get('total_han') or 0)
    # ★无役不能和★ 宝牌不是役，不能靠宝牌和牌
    if yaku_han <= 0 and ym <= 0:
        return None

    d = dora_count(h14, dora_ind)
    u = dora_count(h14, ura_ind) if is_richi else 0
    if ym:
        sc = YA.score(0, 0, is_dealer, is_tsumo, ym)
        han, fu = 0, None
        d = u = 0
    else:
        han = yaku_han + d + u
        fu = int(r.get('fu') or 0)
        sc = YA.score(han, fu, is_dealer, is_tsumo, 0)
    return {'han': han, 'yaku_han': yaku_han, 'fu': fu, 'yakuman': ym,
            'dora': d, 'ura': u, 'score': sc,
            'names': list(r.get('names') or []),
            'limit': (sc or {}).get('limit') or ''}


def settle_ron(winner, discarder, w, pot, dealer):
    d = {s: 0 for s in SEATS}
    pts = (w['score'] or {}).get('ron') or 0
    d[winner] += pts + pot
    d[discarder] -= pts
    return d


def settle_tsumo(winner, w, pot, dealer):
    d = {s: 0 for s in SEATS}
    sc = w['score'] or {}
    if winner == dealer:
        each = sc.get('tsumo_dealer') or 0
        for s in SEATS:
            if s != winner:
                d[s] -= each
        d[winner] += each * 3 + pot
    else:
        dz = sc.get('tsumo_dealer') or 0
        dn = sc.get('tsumo_non') or 0
        d[dealer] -= dz
        for s in SEATS:
            if s not in (winner, dealer):
                d[s] -= dn
        d[winner] += dz + dn * 2 + pot
    return d


def settle_draw(tenpai_seats, dealer):
    """流局听牌料：总额 3000，听牌者均分、未听牌者均摊。"""
    d = {s: 0 for s in SEATS}
    n = len(tenpai_seats)
    if n == 0 or n == 4:
        return d
    per_pay = 3000 // (4 - n)
    per_get = 3000 // n
    for s in SEATS:
        if s in tenpai_seats:
            d[s] += per_get
        else:
            d[s] -= per_pay
    return d


# ══════════════════════════════════════════════════════════════
# 役路线预判（副露前问一句"这副露会不会做死"）
# ══════════════════════════════════════════════════════════════
def yaku_route_ok(counts, melds, round_wind=1, seat_wind=2):
    """副露后还有没有活路。宁可宽松（漏判比错杀好）。"""
    kinds = [KINDS[i] for i in range(34) if counts[i]]
    for m in melds:
        for t in list(m['tiles'])[:3]:
            kinds.append((t.suit, t.value))
    if not kinds:
        return False
    # ① 食断：全手无幺九字牌
    if all(not (k[0] == 'honor' or k[1] in (1, 9)) for k in kinds):
        return True
    # ② 役牌刻子（手内或副露）
    for i in range(27, 34):
        if counts[i] >= 3:
            return True
    for m in melds:
        ts = list(m['tiles'])
        if ts and ts[0].suit == 'honor':
            return True
    # ③ 混一色 / 清一色：只剩一门数牌
    suits = set(k[0] for k in kinds if k[0] != 'honor')
    if len(suits) <= 1:
        return True
    # ④ 混全带幺九 / 纯全：每张都沾幺九
    if all(k[0] == 'honor' or k[1] in (1, 9) for k in kinds):
        return True
    # ⑤ 一气通贯（副露降 1 番，仍是有役）
    for s in SUITS:
        if all(any(k == (s, v) for k in kinds) for v in (1, 4, 7)):
            return True
    # ★曾经这里有个"对对和"分支写成 `n_kind_ge2 <= 2` —— 方向反了★
    # 对对和需要**很多**对子/刻子，写成"≤2 就放行"等于对散手全放行，
    # 实测把无役死听率顶到 60%。已删除；对对和路线交给听牌后的真分析器验。
    return False


# ══════════════════════════════════════════════════════════════
# 出牌策略
# ══════════════════════════════════════════════════════════════
def eff_discard_index(hand, melds):
    """纯牌效：向听最小 → 进张最大 → 字牌/幺九优先。"""
    nm = len(melds)
    c = counts_of(hand)
    base = shanten(c, nm)
    cands = []
    for i in range(34):
        if c[i] == 0:
            continue
        c[i] -= 1
        cands.append((i, shanten(c, nm)))
        c[i] += 1
    if not cands:
        return t2i(hand[-1]) if hand else 0
    min_sh = min(s for _, s in cands)
    keep = [i for i, s in cands if s == min_sh]
    if len(keep) == 1:
        return keep[0]
    best = None
    for i in keep:
        c[i] -= 1
        uk = ukeire(c, nm, min_sh)
        c[i] += 1
        is_honor = 1 if KINDS[i][0] == 'honor' else 0
        is_yao = 1 if (KINDS[i][0] == 'honor' or KINDS[i][1] in (1, 9)) else 0
        key = (-uk, -is_honor, -is_yao, i)
        if best is None or key < best[0]:
            best = (key, i)
    return best[1] if best else keep[0]


def safe_discard_index(hand, melds, threats, seen_discards):
    """降り：现物 > 字牌 > 幺九 > 牌效。threats = 立直家的舍牌集合。"""
    c = counts_of(hand)
    genbutsu = set()
    for s in threats:
        genbutsu |= s
    # 现物：绝对安全
    cands = [i for i in range(34) if c[i] and i in genbutsu]
    if cands:
        return max(cands, key=lambda i: c[i])
    # 字牌：只输单骑/国士
    cands = [i for i in range(27, 34) if c[i]]
    if cands:
        return min(cands, key=lambda i: (c[i], -i))
    # 幺九：只输 1/9 周边
    cands = [i for i in range(34) if c[i] and i in YAOCHU]
    if cands:
        return min(cands, key=lambda i: c[i])
    return eff_discard_index(hand, melds)


def eff_choose(pl, threats):
    """纯牌效出牌 + 降り判定。返回 (牌索引, 是否想立直)。

    降り口径（四家共用，保证对照干净）：
      · 2 向听以上、且有人在立直 ⇒ 降り
      · 1 向听、且**两家以上**在立直 ⇒ 降り
      · 已经听牌 ⇒ 推（听牌不降，这是日麻的基本收益结构）
    """
    nm = len(pl['melds'])
    sh = shanten(counts_of(pl['hand']), nm)
    fold = False
    if threats:
        if sh >= 2:
            fold = True
        elif sh == 1 and len(threats) >= 2:
            fold = True
    if fold:
        return safe_discard_index(pl['hand'], pl['melds'], threats, None), False
    return eff_discard_index(pl['hand'], pl['melds']), True


# ══════════════════════════════════════════════════════════════
# 副露裁决
# ══════════════════════════════════════════════════════════════
def _best_shanten_after(c, nm):
    """给定暗手 counts 与副露数，取"打掉一张后"的最小向听。"""
    best = 99
    for i in range(34):
        if c[i] == 0:
            continue
        c[i] -= 1
        s = shanten(c, nm)
        c[i] += 1
        if s < best:
            best = s
    return best


def _concealed_after(pl, used):
    """从暗手里扣掉 used 之后的牌列表。"""
    c = counts_of(pl['hand'])
    for t in used:
        c[t2i(t)] -= 1
    out = []
    for i in range(34):
        out.extend([_MK(*KINDS[i])] * c[i])
    return out


def _best_discard_of(concealed, nm):
    """给定暗手与副露数，返回 (最小向听, 打哪张)。"""
    c = counts_of(concealed)
    best, bi = 99, None
    for i in range(34):
        if c[i] == 0:
            continue
        c[i] -= 1
        s = shanten(c, nm)
        c[i] += 1
        if s < best:
            best, bi = s, i
    return best, bi


def _yaku_ok_after_meld(pl, used, new_meld, g):
    """副露后到底有没有役。

    ★这是 v2 修的最关键一处★ 只用启发式（`yaku_route_ok`）判断时，
    实测副露手的**无役死听率高达 60%** —— 因为启发式只能回答"有没有
    可能的役种方向"，回答不了"这个具体形状到底能不能和"。
    所以：只要副露后能听牌，就用真分析器逐张待牌验；只有非听牌才退回启发式。

    `g['strict_meld']` = ④「副露必须绑定确定役种路线」：
    置 True 后，**非听牌一律不猜**（启发式不再兜底），只有"副露完就是听牌、
    且至少一张待牌真有役"才允许副露。实测宽松版副露死听率 27.8%、EV −2183。
    """
    nm2 = len(pl['melds']) + 1
    concealed = _concealed_after(pl, used)
    melds2 = list(pl['melds']) + [new_meld]
    sh, bi = _best_discard_of(concealed, nm2)
    if sh == 0 and bi is not None:
        for j, t in enumerate(concealed):
            if t2i(t) == bi:
                concealed = concealed[:j] + concealed[j + 1:]
                break
        for i in wait_tiles(concealed, nm2):
            w = check_win(g['YA'], {'hand': concealed, 'melds': melds2},
                          _MK(*KINDS[i]), False, False, g['round_wind'],
                          g['seat_wind'], g['is_dealer'],
                          g['dora_ind'], g['ura_ind'])
            if w:
                return True
        return False
    if g.get('strict_meld'):
        return False
    return yaku_route_ok(counts_of(concealed), melds2, g['round_wind'],
                         g['seat_wind'])


def _claim_eval(pl, used, n_new_melds):
    """副露收益评估。used = 从暗手里拿掉的牌。返回 (前向听, 后向听)。"""
    nm = len(pl['melds'])
    before = shanten(counts_of(pl['hand']), nm)
    c = counts_of(pl['hand'])
    for t in used:
        c[t2i(t)] -= 1
    after = _best_shanten_after(c, n_new_melds)
    return before, after


def decide_pon(pl, tile, g):
    """碰不碰。"""
    c = counts_of(pl['hand'])
    ti = t2i(tile)
    if c[ti] < 2 or pl['riichi']:
        return False
    used = [tile, tile]
    before, after = _claim_eval(pl, used, len(pl['melds']) + 1)
    if after > before:
        return False
    # 役牌刻子：役已确定，只要不退向听就碰（速度优先）
    if tile.suit == 'honor' and tile.value in (5, 6, 7,
                                               g['round_wind'], g['seat_wind']):
        return True
    return _yaku_ok_after_meld(pl, used, {'type': 'pon',
                                          'tiles': [tile] * 3}, g)


def chi_options(pl, tile):
    """吃的候选（返回可用的两张牌索引组合列表）。"""
    if pl['riichi'] or tile.suit == 'honor':
        return []
    c = counts_of(pl['hand'])
    v, suit = tile.value, tile.suit
    outs = []
    for lo in (v - 2, v - 1, v):
        if lo < 1 or lo + 2 > 9:
            continue
        need = [lo, lo + 1, lo + 2]
        if v not in need:
            continue
        idxs = [KIDX[(suit, x)] for x in need if x != v]
        if all(c[i] >= 1 for i in idxs):
            outs.append(idxs)
    return outs


def decide_chi(pl, tile, g):
    """吃不吃。返回选中的两张牌索引列表，或 None。

    比碰严格：必须**真进向听**才吃（同向听的吃只会白送一次摸牌机会）。
    """
    best = None
    for idxs in chi_options(pl, tile):
        used = [_MK(*KINDS[i]) for i in idxs]
        before, after = _claim_eval(pl, used, len(pl['melds']) + 1)
        if after >= before:
            continue
        if not _yaku_ok_after_meld(pl, used, {'type': 'chi',
                                              'tiles': used + [tile]}, g):
            continue
        if best is None or after < best[0]:
            best = (after, idxs)
    return best[1] if best else None


def decide_kan(pl, tile=None, round_wind=1):
    """杠不杠。tile=None 时只看暗杠/加杠。返回 ('ankan'|'kakan'|'daiminkan', 牌)。"""
    if pl['riichi']:
        return None
    c = counts_of(pl['hand'])
    if tile is not None:
        ti = t2i(tile)
        if c[ti] >= 3:
            return ('daiminkan', tile)
        return None
    # 暗杠
    for i in range(34):
        if c[i] >= 4:
            return ('ankan', _MK(*KINDS[i]))
    # 加杠
    for m in pl['melds']:
        if m.get('type') == 'pon':
            t = m['tiles'][0]
            if c[t2i(t)] >= 1:
                return ('kakan', t)
    return None


# ══════════════════════════════════════════════════════════════
# 黑盒：驱动被测算法
# ══════════════════════════════════════════════════════════════
# 模型常量可能挂在这些类上（`self.XXX` 读法），而非模块级。
# ★它必须是模块级常量★：写成 `self._MODEL_OWNER_CLASSES` 会让
# 未绑定调用（探针/变异体）AttributeError ⇒ 假杀。
_MODEL_OWNER_CLASSES = ('CompleteMahjongRecordEnhancedGUI', 'MajsoulMiniOverlay')


def _model_owner_of(mod, app, k):
    """常量 k 挂在谁身上？→ (owner, kind)

    查找顺序：模块级 → GUI 类（`self.XXX` 读法）→ 实例。
    模块级函数（不是方法）是刻意的：探针/变异体会**未绑定调用**，
    写成方法会让 `self` 不是 BlackBox 时抛 AttributeError ⇒ 假杀。

    ★这条修的是一个真实假阴性★：`RIICHI_CRAFT_TY` 挂在 GUI 类上，
    旧实现只 `hasattr(mod, k)` ⇒ 静默跳过 ⇒ A/B 两臂同一版本 ⇒ Δ≈0
    ⇒ 结论"这个常量没用"。
    """
    if hasattr(mod, k):
        return mod, 'module'
    for cn in _MODEL_OWNER_CLASSES:
        c = getattr(mod, cn, None)
        if c is not None and hasattr(c, k):
            return c, 'class:' + cn
    if app is not None and hasattr(app, k):
        return app, 'instance'
    return None, ''


class BlackBox(object):
    def __init__(self, mod, GUI):
        self.mod = mod
        self.app = GUI()
        self.app.root.withdraw()
        for fn in ('_maybe_auto_play', '_bump_rec_streak', '_update_work_log',
                   '_stop_meld_flash', '_stop_analysis_loading',
                   '_stop_mini_meld_flash', '_render_meld_alert'):
            if hasattr(self.app, fn):
                setattr(self.app, fn, lambda *a, **k: None)
        self.diag = []
        self.unapplied = []          # ★模型里没能写进去的常量名（不许静默）★
        self._orig_diag = mod.auto_diag
        mod.auto_diag = self._hook

    def _hook(self, msg, tag='AUTO'):
        try:
            self.diag.append(str(msg))
        except Exception:
            pass

    def close(self):
        self.mod.auto_diag = self._orig_diag
        try:
            self.app.root.destroy()
        except Exception:
            pass

    def decide(self, concealed, public_discards, melds, dora_ind,
               riichi_players, is_dealer, round_wind='东', seat='east',
               model=None):
        """让算法替 `seat` 这一家做决策。

        【r57.40】两个真 bug（四家风位对弈前必须修，否则防守通道全程失效）：
          1. **座位写死东家**：`set_player_wind('东')` + `player_hands['east']`
             ⇒ 只有东家能问算法。改成按 `seat` 参数化，同时把
             `_get_my_abs_seat_num()` 用实例属性覆盖（比造假的
             `majsoul_game_state` 安全：不碰其它读该对象的代码路径）。
          2. **`riichi_players` 传了方位名字符串**：主程序 `_riichi_pos_set()`
             里 `abs_to_rel.get(seat)` 的键是**绝对座位号(int)**，传 'east'
             永远查不到 ⇒ `_riichi_pos_set()` 恒为空 ⇒ 危险度/降り/读牌三条
             通道全部静默失效。改为传 int。

        `model` = {模块常量名: 值}，只在本家这一次决策期间生效（try/finally 复原），
        这样四家可以各自跑不同"模型"而不用复制 28k 行代码。
        """
        self._setup_seat(seat, concealed, public_discards, melds, dora_ind,
                         riichi_players, is_dealer, round_wind)

        a = self.app
        self.diag = []
        _old_model = self._apply_model(model)
        try:
            # ★必须后台线程★ 主线程调用时 _mc_state_key() 返回 None
            # ⇒ MC 表 0 家 ⇒ 静默回落启发式，结论会翻转。
            if threading.current_thread() is threading.main_thread():
                raise RuntimeError('decide() 必须从后台线程调用')
            a._smart_discard_analysis_core()
            _sync = threading.Event()
            try:
                a.root.after(0, _sync.set)
            except Exception:
                pass
            if not _sync.wait(timeout=20):
                return None, '', ['EXC:ui_sync_timeout']
        except Exception as e:
            return None, '', ['EXC:%r' % (e,)]
        finally:
            self._restore_model(_old_model)

        best = getattr(a, '_current_best_discard', None)
        verdict = ''
        for line in self.diag:
            if '🎲 立直判断' in line:
                verdict = line
                break
        return best, verdict, list(self.diag)

    def _setup_seat(self, seat, concealed, public_discards, melds, dora_ind,
                    riichi_players, is_dealer, round_wind='东'):
        """把 app 铺成"`seat` 这一家正在看牌"的视角。

        `decide()` 与 `meld_decide()` 共用 —— 出牌与副露必须看**同一份**
        公开信息，否则会出现"出牌时认为某家立直、碰牌时又不知道"的分裂。
        """
        a = self.app
        _wind = _WIND_CHAR[seat]
        a.turn_manager.set_player_wind(_wind)
        a.player_wind_var.set(_wind)
        a.round_wind_var.set(round_wind)
        a.is_dealer_var.set(bool(is_dealer))
        # 座位号：实例属性覆盖类方法，只影响本实例
        a._get_my_abs_seat_num = (lambda _n: (lambda: _n))(_SEAT_IDX[seat])

        a.player_hands[seat] = list(concealed)
        # ★红线★ 他家手牌置空 —— 模拟器知道，但绝不告诉算法
        for pos in SEATS:
            if pos != seat:
                a.player_hands[pos] = []
        for pos in SEATS:
            a.public_discards[pos] = list(public_discards.get(pos, []))
            a.player_melds[pos] = list(melds.get(pos, []))
        a.current_dora_indicators = [dora_ind] if dora_ind else []
        # ★必须是绝对座位号★（见 decide 的 docstring 第 2 条）
        a.riichi_players = set(_SEAT_IDX[s] for s in (riichi_players or ())
                               if s in _SEAT_IDX)
        a._current_best_discard = None
        a._last_drawn_tile = str(concealed[-1]) if concealed else ''
        # ★跨局状态必须清干净★
        for attr in ('_analysis_hand_snapshot', '_last_hand_snapshot',
                     '_opp_tsumogiri', '_meld_alert'):
            if hasattr(a, attr):
                try:
                    delattr(a, attr)
                except Exception:
                    pass
        a._opp_tsumogiri = {}
        a._meld_alert = None
        a._rec_streak_tile = ''
        a._rec_streak_n = 0

    def meld_decide(self, seat, concealed, public_discards, melds, dora_ind,
                    riichi_players, is_dealer, round_wind, called_tile,
                    source_seat, accept=('✅',)):
        """让算法决定"要不要碰/吃/明杠"，而不是牌效启发式。

        【为什么必须做】天梯原来四家的副露全走 `bb_sim2.decide_pon/chi`
        —— 那是**牌效机器人**的判据（进向听就吃、有役就碰），跟主程序
        15k 行里那套 `_meld_verdict` 完全是两套逻辑。于是"天梯测出来的
        模型"是在一个**用户从不使用**的副露环境里测的。

        口径：
          · 直接调 `_analyze_meld_opportunities()` —— 与浮窗/大字位**同一个**
            函数，裁决前缀由 `_meld_verdict` 统一给出，不另写一份判据；
          · `accept` 是"接受哪几档"。默认只收 ✅推荐。⚠️谨慎 要不要收是
            策略问题，由调用方决定（天梯里做成旋钮），这里不替用户拍板；
          · 吃的最优组合取 `_auto_chi_preferred['pair']` —— 那是主程序
            排序后真正会代选的那一组，不是我另算的。

        返回 (kind, data)：
          kind ∈ {'pon', 'chi', 'kan', None}；chi 时 data = 两张牌索引列表。
        """
        a = self.app
        self._setup_seat(seat, concealed, public_discards, melds, dora_ind,
                         riichi_players, is_dealer, round_wind)
        try:
            a._auto_chi_preferred = None
        except Exception:
            pass

        src_abs = _SEAT_IDX.get(source_seat, None)
        if src_abs is None:
            return None, None
        try:
            advice = a._analyze_meld_opportunities(called_tile, src_abs)
        except Exception:
            return None, None
        if not advice:
            return None, None

        def _ok(line, kw):
            if kw not in line:
                return False
            return any(line.startswith(p) or p in line[:12] for p in accept)

        # 优先级：杠 > 碰 > 吃（杠多一张宝牌，且不减少手牌结构）
        for line in advice:
            if '可明杠' in line and _ok(line, '可明杠'):
                return 'kan', None
        for line in advice:
            if '可碰' in line and _ok(line, '可碰'):
                return 'pon', None
        for line in advice:
            if '可吃' in line and _ok(line, '可吃'):
                pref = getattr(a, '_auto_chi_preferred', None) or {}
                pair = pref.get('pair')
                if pair and str(pref.get('called')) == str(called_tile):
                    return 'chi', list(pair)
        return None, None

    # ── 模型参数（模块常量 / 类常量）的临时覆写 ────────────────
    # ★r57.64 修：旧实现只看 `hasattr(self.mod, k)`，而 `RIICHI_CRAFT_TY`
    #   这类常量是**挂在 GUI 类上**的（`self.RIICHI_CRAFT_TY` 读），
    #   模块级根本没有 ⇒ `hasattr` 为 False ⇒ **静默跳过、A/B 两臂完全相同**。
    #   这正是"400 seed Δ 全 0"那一类假阴性的同一个陷阱：
    #   **参数没生效，测具不报错，结论是"这个常量没用"。**
    #   现在：模块级 → 找不到再试两个类；**仍然找不到就大声记进
    #   `self.unapplied`**，由调用方打印成"本轮数字不可用"。
    def _model_owner(self, k):
        """返回 (owner, kind)：模块优先，其次 GUI 类，最后实例"""
        return _model_owner_of(self.mod, getattr(self, 'app', None), k)

    def _apply_model(self, model):
        """把 `model` 里的常量写进被测模块/类，返回旧值快照。

        快照格式 `{k: (owner, old_value)}`，`_restore_model` 对称回填。
        """
        if not model:
            return None
        old = {}
        app = getattr(self, 'app', None)
        for k, v in model.items():
            # ★注意：用**模块级函数**而不是 self._model_owner★
            #   未绑定调用（探针 / 变异体）时 self 不是 BlackBox 实例，
            #   走 self.xxx 会 AttributeError ⇒ 探针崩掉 ⇒ 变异体"假杀"。
            owner, kind = _model_owner_of(self.mod, app, k)
            if owner is None:
                # ★不再静默★ 记下来，调用方负责把本轮判成"不可用"
                try:
                    self.unapplied.append(k)
                except Exception:
                    pass
                continue
            old[k] = (owner, getattr(owner, k))
            try:
                setattr(owner, k, v)
            except Exception:
                old.pop(k, None)
                try:
                    self.unapplied.append(k)
                except Exception:
                    pass
        return old or None

    def _restore_model(self, old):
        for k, rec in (old or {}).items():
            try:
                if isinstance(rec, tuple) and len(rec) == 2:
                    owner, v = rec
                    setattr(self.mod, k, v)
                else:
                    # 兼容旧快照格式（纯值）
                    setattr(self.mod, k, rec)
            except Exception:
                pass


# ══════════════════════════════════════════════════════════════
# 策略表
# ══════════════════════════════════════════════════════════════
POLICY = {
    'bb':   {'decider': 'bb',  'melds': False},   # 算法出牌，不副露（= v1 bb）
    'bbg':  {'decider': 'bb',  'melds': False, 'guard': True},  # 算法 + 四道护栏
    'bbm':  {'decider': 'bb',  'melds': True},    # 算法出牌 + 副露
    'eff':  {'decider': 'eff', 'melds': True},    # 纯牌效 + 副露（宽松）
    'effs': {'decider': 'eff', 'melds': True, 'strict_meld': True},  # ④ 严格
    'effc': {'decider': 'eff', 'melds': False},   # 纯牌效，不副露（= v1 eff）
    # ── 护栏开关（被测程序里的两个新常量）──
    'bb_g0': {'decider': 'bb', 'melds': False,
              'uk': {'RIICHI_TENPAI_GUARD': False,
                     'UKEIRE_BUDGET_GUARD': False}},      # 全关 = 原版基线
    'bb_g1': {'decider': 'bb', 'melds': False,
              'uk': {'RIICHI_TENPAI_GUARD': True,
                     'UKEIRE_BUDGET_GUARD': False}},      # 只开①听牌即立直
    'bb_g2': {'decider': 'bb', 'melds': False,
              'uk': {'RIICHI_TENPAI_GUARD': True,
                     'UKEIRE_BUDGET_GUARD': True}},       # ①+② 全开
    # ── 【r57.42】进张护栏分档：shanten_change（旧）vs 精确向听（新）──
    'bb_g2o': {'decider': 'bb', 'melds': False,
               'uk': {'RIICHI_TENPAI_GUARD': True,
                      'UKEIRE_BUDGET_GUARD': True,
                      'UKEIRE_GUARD_TIER_EXACT': False}},   # 旧：恒等式分档
    'bb_g2e': {'decider': 'bb', 'melds': False,
               'uk': {'RIICHI_TENPAI_GUARD': True,
                      'UKEIRE_BUDGET_GUARD': True,
                      'UKEIRE_GUARD_TIER_EXACT': True}},    # 新：精确向听分档
    # ── 【r57.43】「自己上一手刚打的牌不许立刻叫回来」闸门（必须带副露）──
    'bbm_s0': {'decider': 'bb', 'melds': True,
               'uk': {'MELD_SELF_CALLBACK_GUARD': False}},  # 关
    'bbm_s1': {'decider': 'bb', 'melds': True,
               'uk': {'MELD_SELF_CALLBACK_GUARD': True}},   # 开
    # ── 【r57.46】七对子保护的对子口径：刻子算不算一对 ──
    'bbm_c0': {'decider': 'bb', 'melds': True,
               'uk': {'CHIITOI_GUARD_EXACT_PAIRS': False}},  # 旧：c>=2
    'bbm_c1': {'decider': 'bb', 'melds': True,
               'uk': {'CHIITOI_GUARD_EXACT_PAIRS': True}},   # 新：真对子>=3 且 >=4
    # ── 常量扫参（只改被测程序的模块常量，不动一行逻辑）──
    # ── 【r57.88 A/B】副露口径：严格（确定有役）vs 宽松（远景役路也算）──
    # 用户 2026-10-31 23:47 拍板要「鸣牌提速」。r57.4x 的 30 局仿真结论是
    # 严格更好（和了率 36.7% vs 20.0%），但样本小、且与实盘副露率下滑矛盾
    # ⇒ 这里用同一副牌山、同 seed 重测，样本放大到 60+ 局。
    'bbm_p0': {'decider': 'bb', 'melds': True,
               'uk': {'MELD_POTENTIAL_OK': False}},   # 现状：严格副露
    'bbm_p1': {'decider': 'bb', 'melds': True,
               'uk': {'MELD_POTENTIAL_OK': True}},    # 宽松：碰/杠认远景役路
    # ── 【r57.88 A/B】副露家读牌权重（防「放铳给副露家」）──
    # 实盘 2026-10-31：22 次放铳里 18 次(82%)点的是副露家，20/22 全场无立直
    # ⇒ 旧权重 0.6/0.4 把看得见的副露威胁压得太低。
    'bbm_m0': {'decider': 'bb', 'melds': True,
               'uk': {'MELD_PROFILE_W2': 0.6, 'MELD_PROFILE_W1': 0.4}},  # 现状
    'bbm_m1': {'decider': 'bb', 'melds': True,
               'uk': {'MELD_PROFILE_W2': 1.0, 'MELD_PROFILE_W1': 0.7}},  # 上提
    'bbm_m2': {'decider': 'bb', 'melds': True,
               'uk': {'MELD_PROFILE_W2': 1.4, 'MELD_PROFILE_W1': 0.9}},  # 更狠
    'bb_u10':    {'decider': 'bb', 'melds': False,
                  'uk': {'UKEIRE_BIGYAKU_DISCOUNT': 1.0}},
    'bb_u08':    {'decider': 'bb', 'melds': False,
                  'uk': {'UKEIRE_BIGYAKU_DISCOUNT': 0.8}},
    'bb_u10c24': {'decider': 'bb', 'melds': False,
                  'uk': {'UKEIRE_BIGYAKU_DISCOUNT': 1.0,
                         'UKEIRE_GAP_CAP': 24}},
    'bb_w35':    {'decider': 'bb', 'melds': False,
                  'uk': {'UKEIRE_ABS_W_NEAR': 3.5}},
}

# 可被策略覆写的模块常量（A/B 扫参用）
UK_KNOBS = ('UKEIRE_BIGYAKU_DISCOUNT', 'UKEIRE_GAP_CAP',
            'UKEIRE_ABS_W_NEAR', 'UKEIRE_ABS_W_FAR',
            'RIICHI_TENPAI_GUARD', 'UKEIRE_BUDGET_GUARD',
            'UKEIRE_BUDGET_RATIO', 'MELD_POTENTIAL_OK',
            'UKEIRE_GUARD_TIER_EXACT', 'MELD_SELF_CALLBACK_GUARD',
            'CHIITOI_GUARD_EXACT_PAIRS', 'MELD_PROFILE_W2', 'MELD_PROFILE_W1')


# ══════════════════════════════════════════════════════════════
# 一局
# ══════════════════════════════════════════════════════════════
def simulate_one(seed, policy, bb, mod, dealer='east', diag=None,
                 our_seat='east'):
    rng = random.Random(seed)
    T = mod.MahjongTile
    YA = mod.YakuAnalyzer
    cfg = POLICY[policy]
    # 【r57.43】每局清空"我最近打的牌" —— 生产侧由出牌注入写入，
    # 仿真侧不走注入，必须在这里自己维护，否则 MELD_SELF_CALLBACK_GUARD
    # 在仿真里一次都不会触发（A/B 会变成纯噪声）。
    try:
        if bb is not None:
            bb.app._my_recent_discards = []
    except Exception:
        pass

    wall = build_wall(rng, T)
    P = {}
    p = 0
    for s in SEATS:
        P[s] = new_player(s, wall[p:p + 13])
        p += 13
    dead = wall[p:p + 14]
    live = wall[p + 14:]

    dora_ind = [dead[0]]
    ura_ind = [dead[5]]
    kan_pool = [dead[10], dead[11], dead[12], dead[13]]
    kan_used = 0

    round_wind = 1
    pot = 0
    res = {'seed': seed, 'policy': policy, 'result': 'draw',
           'our_win': False, 'our_way': '', 'our_han': 0, 'our_fu': None,
           'our_dora': 0, 'our_ura': 0, 'our_names': [], 'our_limit': '',
           'our_ron_pts': 0, 'our_delta': 0, 'our_turn': None,
           'our_riichi': False, 'our_melds': 0, 'our_dealin': False,
           'dealin_pts': 0, 'winner': None, 'our_tenpai_turn': None,
           'tenpai_reached': False, 'tenpai_best_han': 0, 'tenpai_live': 0,
           'tenpai_kinds': 0, 'tenpai_dead': False, 'draws': 0,
           'our_turns': 0, 'our_final_shanten': None,
           'guard_ukeire': 0, 'guard_riichi': 0,
           'exc': '', 'our_furiten': False}

    # 门风：我方固定东家（庄家）
    order = list(SEATS)
    if dealer != 'east':
        i = order.index(dealer)
        order = order[i:] + order[:i]

    turn = dealer
    pending_draw = True
    rinshan = False
    last_draw_was_last = False

    def seat_wind(s):
        return WIND_NUM[s]

    def gctx(seat):
        """副露裁决需要的上下文（役种分析器 + 宝牌 + 风位）。"""
        return {'YA': YA, 'dora_ind': dora_ind, 'ura_ind': ura_ind,
                'is_dealer': seat == dealer, 'round_wind': round_wind,
                'seat_wind': WIND_NUM[seat],
                'strict_meld': bool(cfg.get('strict_meld'))}

    # ─────────────────────────────────────────────────────────
    # 四道护栏（policy='bbg'）—— 不改算法一行代码，只在外面套判据
    #   ① 听牌即立直（除振听 / 0 枚待牌）
    #   ② 同向听换牌设进张预算：换后进张 < 换前 × 0.8 ⇒ 改用牌效选牌
    #   ③ 「别为想象中的大番牺牲听牌率」= ② 的另一面（退向听一律否决）
    #   ④ 副露绑役种路线 —— 走 g['strict_meld']，不在这一层
    # ─────────────────────────────────────────────────────────
    def _tenpai_live(hand13, nm):
        """听牌集的剩余枚数（扣掉全场已见）。"""
        waits = wait_tiles(hand13, nm)
        if not waits:
            return waits, 0
        seen = counts_of(hand13)
        for s in SEATS:
            seen = [a + b for a, b in zip(seen, counts_of(P[s]['discards']))]
            seen = [a + b for a, b in
                    zip(seen, counts_of(meld_tiles(P[s]['melds'])))]
        seen = [a + b for a, b in zip(seen, counts_of(dora_ind))]
        return waits, sum(max(0, 4 - seen[i]) for i in waits)

    def apply_guard(pl, idx, want_riichi):
        nm = len(pl['melds'])
        c0 = counts_of(pl['hand'])

        # ---- ② / ③ 进张预算 ----
        eff_i = eff_discard_index(pl['hand'], pl['melds'])
        if idx != eff_i:
            c = list(c0)
            c[idx] -= 1
            sh_a = shanten(c, nm)
            uk_a = ukeire(c, nm, sh_a)
            c = list(c0)
            c[eff_i] -= 1
            sh_e = shanten(c, nm)
            uk_e = ukeire(c, nm, sh_e)
            # 退向听 ⇒ 一律否决；同向听但进张不到牌效的 80% ⇒ 否决
            if sh_a > sh_e or (sh_a == sh_e and uk_a < 0.8 * uk_e):
                res['guard_ukeire'] += 1
                idx = eff_i

        # ---- ① 听牌即立直 ----
        if is_menzen(pl['melds']) and not pl['riichi']:
            c = list(c0)
            c[idx] -= 1
            if shanten(c, nm) == 0:
                hand13 = []
                for i in range(34):
                    hand13.extend([_MK(*KINDS[i])] * c[i])
                waits, live = _tenpai_live(hand13, nm)
                own = set(t2i(t) for t in pl['discards'])
                if waits and live > 0 and not (waits & own):
                    if not want_riichi:
                        res['guard_riichi'] += 1
                    want_riichi = True
        return idx, want_riichi

    def riichi_list():
        return [s for s in SEATS if P[s]['riichi']]

    def record_tenpai(pl, turn_no):
        """听牌画像：打点上限 + 有效待牌（不受"牌有没有来"的运气影响）。"""
        if res['our_tenpai_turn'] is not None:
            return
        nm = len(pl['melds'])
        c13 = counts_of(pl['hand'])
        if shanten(c13, nm) != 0:
            return
        res['our_tenpai_turn'] = turn_no
        res['tenpai_reached'] = True
        # 已见牌：自家暗手 + 全场舍牌 + 副露 + 宝牌指示牌
        seen = counts_of(pl['hand'])
        for s in SEATS:
            seen = [a + b for a, b in zip(seen, counts_of(P[s]['discards']))]
            seen = [a + b for a, b in zip(seen, counts_of(meld_tiles(P[s]['melds'])))]
        seen = [a + b for a, b in zip(seen, counts_of(dora_ind))]

        best_han, live_n, nk, dead = 0, 0, 0, True
        for i in range(34):
            if c13[i] >= 4:
                continue
            t = _MK(*KINDS[i])
            w = check_win(YA, pl, t, False, pl['riichi'], round_wind,
                          seat_wind(pl['seat']), pl['seat'] == dealer,
                          dora_ind, ura_ind)
            if not w:
                continue
            nk += 1
            dead = False
            live_n += max(0, 4 - seen[i])
            if w['han'] > best_han:
                best_han = w['han']
        res['tenpai_best_han'] = best_han
        res['tenpai_live'] = live_n
        res['tenpai_kinds'] = nk
        res['tenpai_dead'] = dead
        # 振听
        if nk:
            waits = wait_tiles(pl['hand'], nm)
            own = set(t2i(t) for t in pl['discards'])
            if waits & own:
                pl['furiten'] = True
                res['our_furiten'] = True

    def our_decide(pl, turn_no):
        """我方出牌 + 立直裁决。返回 (牌索引, 是否立直)。"""
        if cfg['decider'] == 'bb' and bb is not None:
            melds_all = {s: P[s]['melds'] for s in SEATS}
            best, verdict, _d = bb.decide(
                pl['hand'], {s: P[s]['discards'] for s in SEATS},
                melds_all, dora_ind[0] if dora_ind else None,
                riichi_list(), pl['seat'] == dealer)
            idx = None
            if best is not None:
                for j, t2 in enumerate(pl['hand']):
                    if str(t2) == best:
                        idx = t2i(t2)
                        break
                if idx is None:
                    res['exc'] = 'bb_tile_not_in_hand:%s' % best
            if idx is None:
                idx = eff_discard_index(pl['hand'], pl['melds'])
            want_riichi = bool(verdict and '✅' in verdict)
            # 分歧诊断
            if diag is not None:
                try:
                    _e = eff_discard_index(pl['hand'], pl['melds'])
                    nm = len(pl['melds'])
                    _c = counts_of(pl['hand'])
                    _sh0 = shanten(_c, nm)
                    _c[idx] -= 1
                    _shb = shanten(_c, nm)
                    _ukb = ukeire(_c, nm, _shb)
                    _c[idx] += 1
                    _c[_e] -= 1
                    _she = shanten(_c, nm)
                    _uke = ukeire(_c, nm, _she)
                    _c[_e] += 1
                    diag.append({'seed': seed, 'turn': turn_no,
                                 'sh0': _sh0, 'bb': i2name(idx),
                                 'eff': i2name(_e), 'diverged': idx != _e,
                                 'sh_bb': _shb, 'sh_eff': _she,
                                 'uk_bb': _ukb, 'uk_eff': _uke,
                                 'd_uk': _ukb - _uke, 'd_sh': _shb - _she,
                                 'riichi': want_riichi})
                except Exception:
                    pass
            if cfg.get('guard') and not pl['riichi']:
                idx, want_riichi = apply_guard(pl, idx, want_riichi)
            # 【r57.43】镜像生产：记下这一手打的是哪张（副露闸门要读它）
            try:
                _rec = getattr(bb.app, '_my_recent_discards', None)
                if not isinstance(_rec, list):
                    _rec = []
                _rec.append((0, i2name(idx)))
                bb.app._my_recent_discards = _rec[-4:]
            except Exception:
                pass
            return idx, want_riichi
        # 纯牌效
        threats = []
        for s in riichi_list():
            if s != pl['seat']:
                threats.append(set(t2i(t) for t in P[s]['discards']))
        return eff_choose(pl, threats)

    # ─────────────────────────────────────────────────────────
    # ★轮数上限必须够★ 牌山 70 张 ⇒ 需要 70 次摸牌；每次摸牌只推进一家。
    # v2 初版写成 range(40)，结果第 40 张牌山就"假流局"了，听牌率被打到 33%。
    for _round in range(600):
        pl = P[turn]
        drew = False

        # ============ 摸牌 ============
        if pending_draw:
            if not live:
                break
            t = live.pop(0)
            pl['hand'].append(t)
            drew = True
            res['draws'] += 1
            if pl['seat'] == our_seat:
                res['our_turns'] += 1
            # ★巡目口径：用"我方第几次摸牌"★ 不是全场摸牌数（那样 4 家混算）
            turn_no = res['our_turns']
            last_draw_was_last = (len(live) == 0)
            pl['pass_ron'] = False

            # 自摸
            w = check_win(YA, pl, t, True, pl['riichi'], round_wind,
                          seat_wind(pl['seat']), pl['seat'] == dealer,
                          dora_ind, ura_ind,
                          {'is_haitei': last_draw_was_last and not rinshan,
                           'is_rinshan': rinshan,
                           'is_ippatsu': pl['ippatsu']})
            if w:
                d = settle_tsumo(pl['seat'], w, pot, dealer)
                res['our_delta'] += d.get(our_seat, 0)
                if pl['seat'] == our_seat:
                    res.update(our_win=True, our_way='tsumo', our_han=w['han'],
                               our_fu=w['fu'], our_dora=w['dora'],
                               our_ura=w['ura'], our_names=w['names'],
                               our_limit=w['limit'], our_turn=turn_no,
                               our_ron_pts=(w['score'] or {}).get('total', 0),
                               our_melds=len(pl['melds']))
                res['result'] = 'our_tsumo' if pl['seat'] == our_seat else 'opp_tsumo'
                res['winner'] = pl['seat']
                return res
            rinshan = False

            # ============ 杠（可连续） ============
            for _k in range(4):
                if not cfg['melds'] and pl['seat'] == our_seat:
                    break
                kk = decide_kan(pl, None, round_wind)
                if not kk:
                    break
                kind, kt = kk
                if kan_used >= len(kan_pool):
                    break
                if kind == 'ankan':
                    for _x in range(4):
                        for j, tt in enumerate(pl['hand']):
                            if t2i(tt) == t2i(kt):
                                pl['hand'].pop(j)
                                break
                    pl['melds'].append({'type': 'ankan',
                                        'tiles': [_MK(kt.suit, kt.value)
                                                  for _ in range(4)],
                                        'is_ankan': True})
                elif kind == 'kakan':
                    for j, tt in enumerate(pl['hand']):
                        if t2i(tt) == t2i(kt):
                            pl['hand'].pop(j)
                            break
                    for m in pl['melds']:
                        if m.get('type') == 'pon' and \
                                t2i(m['tiles'][0]) == t2i(kt):
                            m['type'] = 'kan'
                            m['tiles'] = list(m['tiles']) + [kt]
                            m['is_ankan'] = False
                            break
                # 杠宝牌翻开
                if len(dora_ind) < 5:
                    dora_ind.append(dead[len(dora_ind)])
                    ura_ind.append(dead[5 + len(ura_ind)])
                # 岭上摸牌
                rep = kan_pool[kan_used]
                kan_used += 1
                pl['hand'].append(rep)
                res['draws'] += 1
                rinshan = True
                pl['ippatsu'] = False
                w = check_win(YA, pl, rep, True, pl['riichi'], round_wind,
                              seat_wind(pl['seat']), pl['seat'] == dealer,
                              dora_ind, ura_ind, {'is_rinshan': True})
                if w:
                    d = settle_tsumo(pl['seat'], w, pot, dealer)
                    res['our_delta'] += d.get(our_seat, 0)
                    if pl['seat'] == our_seat:
                        res.update(our_win=True, our_way='tsumo',
                                   our_han=w['han'], our_fu=w['fu'],
                                   our_dora=w['dora'], our_ura=w['ura'],
                                   our_names=w['names'], our_limit=w['limit'],
                                   our_turn=turn_no, our_melds=len(pl['melds']),
                                   our_ron_pts=(w['score'] or {}).get('total', 0))
                    res['result'] = ('our_tsumo' if pl['seat'] == our_seat
                                     else 'opp_tsumo')
                    res['winner'] = pl['seat']
                    return res
                rinshan = False

        # ============ 立直裁决 ============
        want_riichi = False
        if pending_draw and not pl['riichi'] and is_menzen(pl['melds']):
            if pl['seat'] == our_seat:
                if cfg['decider'] == 'bb' and bb is not None:
                    _idx, want_riichi = our_decide(pl, res['our_turns'])
                    # 立直必须真听牌
                    c = counts_of(pl['hand'])
                    c[_idx] -= 1
                    if shanten(c, len(pl['melds'])) != 0:
                        want_riichi = False
                    pl['_pending_idx'] = _idx
                else:
                    want_riichi = True
            else:
                c13 = counts_of(pl['hand'])
                if shanten(c13, len(pl['melds'])) == 0:
                    want_riichi = True

        # ============ 出牌 ============
        if pl['seat'] == our_seat:
            if '_pending_idx' in pl:
                idx = pl.pop('_pending_idx')
            else:
                idx, want_riichi = our_decide(pl, res['our_turns'])
        else:
            idx = None

        if pl['riichi']:
            # 立直后手牌锁定：只能摸切（暗杠另算，已在上方处理）
            idx = t2i(pl['hand'][-1])
        elif idx is None:
            threats = []
            for s in riichi_list():
                if s != pl['seat']:
                    threats.append(set(t2i(t) for t in P[s]['discards']))
            idx, _ = eff_choose(pl, threats)

        # 落到实际那张牌
        discarded = None
        pos = None
        for j, t2 in enumerate(pl['hand']):
            if t2i(t2) == idx:
                discarded = pl['hand'].pop(j)
                pos = j
                break
        if discarded is None:
            pos = len(pl['hand']) - 1
            discarded = pl['hand'].pop()
        tsug = (pos == len(pl['hand']))     # 摸切
        pl['discards'].append(discarded)
        pl['tsumogiri'].append(tsug)
        pl['ippatsu'] = False

        # ---- 立直生效（打完之后确实听牌才算） ----
        if want_riichi and not pl['riichi'] and is_menzen(pl['melds']):
            if shanten(counts_of(pl['hand']), len(pl['melds'])) == 0:
                pl['riichi'] = True
                pl['ippatsu'] = True
                pot += 1000
                if pl['seat'] == our_seat:
                    res['our_riichi'] = True
                    res['our_delta'] -= 1000      # 立直棒：沉没成本，必须累计
                    record_tenpai(pl, res['our_turns'])
        if pl['seat'] == our_seat and res['our_tenpai_turn'] is None:
            record_tenpai(pl, res['our_turns'])
            if res['tenpai_reached']:
                res['our_melds'] = len(pl['melds'])
        # 终局向听（诊断"到死都没听牌"到底差多远）
        if pl['seat'] == our_seat:
            res['our_final_shanten'] = shanten(counts_of(pl['hand']),
                                               len(pl['melds']))

        # ---- 我方振听更新 ----
        if pl['seat'] == our_seat and shanten(counts_of(pl['hand']),
                                              len(pl['melds'])) == 0:
            waits = wait_tiles(pl['hand'], len(pl['melds']))
            if waits & set(t2i(t) for t in pl['discards']):
                pl['furiten'] = True
                res['our_furiten'] = True

        # ============ 荣和 ============
        is_last_discard = (not live)
        ron_seat = None
        for k in range(1, 4):
            other = SEATS[(SEATS.index(turn) + k) % 4]
            op = P[other]
            if op['furiten']:
                continue
            # 快速形态筛
            if shanten(counts_of(op['hand'] + [discarded]),
                       len(op['melds'])) != -1:
                continue
            w = check_win(YA, op, discarded, False, op['riichi'], round_wind,
                          seat_wind(other), other == dealer, dora_ind, ura_ind,
                          {'is_houtei': is_last_discard,
                           'is_ippatsu': op['ippatsu']})
            if not w:
                continue
            ron_seat = (other, w)
            break        # 头跳
        if ron_seat:
            other, w = ron_seat
            d = settle_ron(other, pl['seat'], w, pot, dealer)
            res['our_delta'] += d.get(our_seat, 0)
            if other == our_seat:
                res.update(our_win=True, our_way='ron', our_han=w['han'],
                           our_fu=w['fu'], our_dora=w['dora'],
                           our_ura=w['ura'], our_names=w['names'],
                           our_limit=w['limit'], our_turn=res['our_turns'],
                           our_ron_pts=(w['score'] or {}).get('ron', 0),
                           # ★这里 pl 是放铳者，不是我方★ 副露数必须另取
                           our_melds=len(P[our_seat]['melds']))
            else:
                res['dealin_pts'] = (w['score'] or {}).get('ron', 0)
                if pl['seat'] == our_seat:
                    res['our_dealin'] = True
            res['result'] = ('our_ron' if other == our_seat else 'opp_ron')
            res['winner'] = other
            return res

        # ============ 碰 / 杠 / 吃 ============
        claimer, ckind, cdata = None, None, None
        for k in range(1, 4):
            other = SEATS[(SEATS.index(turn) + k) % 4]
            op = P[other]
            if not cfg['melds'] and other == our_seat:
                continue
            if op['riichi']:
                continue
            # 明杠
            kk = decide_kan(op, discarded, round_wind)
            if kk and kk[0] == 'daiminkan' and kan_used < len(kan_pool):
                claimer, ckind, cdata = other, 'daiminkan', None
                break
            if decide_pon(op, discarded, gctx(other)):
                claimer, ckind = other, 'pon'
                break
        # 吃：只有下家能吃
        if claimer is None:
            nxt = next_seat(turn)
            if (cfg['melds'] or nxt != our_seat) and not P[nxt]['riichi']:
                ci = decide_chi(P[nxt], discarded, gctx(nxt))
                if ci:
                    claimer, ckind, cdata = nxt, 'chi', ci

        if claimer:
            op = P[claimer]
            if ckind == 'pon':
                ti = t2i(discarded)
                for _x in range(2):
                    for j, tt in enumerate(op['hand']):
                        if t2i(tt) == ti:
                            op['hand'].pop(j)
                            break
                op['melds'].append({'type': 'pon',
                                    'tiles': [discarded, discarded, discarded]})
                # 被碰的牌从弃牌河移除（雀魂：牌进副露）
                pl['discards'].pop()
                pl['tsumogiri'].pop()
            elif ckind == 'daiminkan':
                ti = t2i(discarded)
                for _x in range(3):
                    for j, tt in enumerate(op['hand']):
                        if t2i(tt) == ti:
                            op['hand'].pop(j)
                            break
                op['melds'].append({'type': 'kan',
                                    'tiles': [discarded] * 4,
                                    'is_ankan': False})
                pl['discards'].pop()
                pl['tsumogiri'].pop()
                if len(dora_ind) < 5:
                    dora_ind.append(dead[len(dora_ind)])
                    ura_ind.append(dead[5 + len(ura_ind)])
                rep = kan_pool[kan_used]
                kan_used += 1
                op['hand'].append(rep)
                res['draws'] += 1
            elif ckind == 'chi':
                idxs = cdata
                used = []
                for i in idxs:
                    for j, tt in enumerate(op['hand']):
                        if t2i(tt) == i:
                            used.append(op['hand'].pop(j))
                            break
                op['melds'].append({'type': 'chi', 'tiles': used + [discarded]})
                pl['discards'].pop()
                pl['tsumogiri'].pop()
            if op['seat'] == our_seat:
                res['our_melds'] = len(op['melds'])
            turn = claimer
            pending_draw = False
            continue

        # ============ 下一家 ============
        turn = next_seat(turn)
        pending_draw = True

    # ============ 流局 ============
    tenpai_seats = []
    for s in SEATS:
        if shanten(counts_of(P[s]['hand']), len(P[s]['melds'])) == 0:
            tenpai_seats.append(s)
    d = settle_draw(tenpai_seats, dealer)
    res['our_delta'] += d.get(our_seat, 0)
    res['result'] = 'draw'
    res['tenpai_seats'] = tenpai_seats
    if res['our_tenpai_turn'] is None and our_seat in tenpai_seats:
        res['tenpai_reached'] = True
        res['our_tenpai_turn'] = res['our_turns']
    return res


# ══════════════════════════════════════════════════════════════
# 统计
# ══════════════════════════════════════════════════════════════
def summarize(rows):
    n = len(rows)
    if not n:
        return {}
    wins = [r for r in rows if r['our_win']]
    tenpai = [r for r in rows if r['tenpai_reached']]
    dealin = [r for r in rows if r['our_dealin']]
    exc = [r for r in rows if r['exc']]
    buckets = {'1番': 0, '2番': 0, '3-4番': 0, '5-7番': 0, '8番+': 0, '役满': 0}
    for r in wins:
        h = r['our_han']
        if r['our_limit'] in ('役满', '2倍役满', '3倍役满', '累计役满'):
            buckets['役满'] += 1
        elif h >= 8:
            buckets['8番+'] += 1
        elif h >= 5:
            buckets['5-7番'] += 1
        elif h >= 3:
            buckets['3-4番'] += 1
        elif h >= 2:
            buckets['2番'] += 1
        else:
            buckets['1番'] += 1
    return {
        'games': n,
        'our_win_rate': len(wins) / n,
        'our_tsumo': sum(1 for r in wins if r['our_way'] == 'tsumo'),
        'our_ron': sum(1 for r in wins if r['our_way'] == 'ron'),
        'avg_han': (sum(r['our_han'] for r in wins) / len(wins)) if wins else 0.0,
        'avg_ron_pts': (sum(r['our_ron_pts'] for r in wins) / len(wins)) if wins else 0.0,
        'avg_win_turn': (sum(r['our_turn'] for r in wins) / len(wins)) if wins else None,
        'tenpai_rate': len(tenpai) / n,
        'avg_tenpai_turn': (sum(r['our_tenpai_turn'] for r in tenpai) / len(tenpai)) if tenpai else None,
        'avg_tenpai_han': (sum(r['tenpai_best_han'] for r in tenpai) / len(tenpai)) if tenpai else None,
        'avg_tenpai_live': (sum(r['tenpai_live'] for r in tenpai) / len(tenpai)) if tenpai else None,
        'dead_rate': (sum(1 for r in tenpai if r['tenpai_dead']) / len(tenpai)) if tenpai else 0.0,
        'dealin_rate': len(dealin) / n,
        'avg_dealin_pts': (sum(r['dealin_pts'] for r in dealin) / len(dealin)) if dealin else 0.0,
        'riichi_rate': sum(1 for r in rows if r['our_riichi']) / n,
        'meld_rate': sum(1 for r in rows if r['our_melds']) / n,
        'draw_rate': sum(1 for r in rows if r['result'] == 'draw') / n,
        'furiten_rate': sum(1 for r in rows if r['our_furiten']) / n,
        'exc_rate': len(exc) / n,
        'ev': sum(r['our_delta'] for r in rows) / n,       # ★每局期望收益★
        'total_delta': sum(r['our_delta'] for r in rows),
        'han_buckets': buckets,
        'avg_dora': (sum(r['our_dora'] for r in wins) / len(wins)) if wins else 0.0,
        'avg_ura': (sum(r['our_ura'] for r in wins) / len(wins)) if wins else 0.0,
        'guard_ukeire': sum(r.get('guard_ukeire') or 0 for r in rows) / n,
        'guard_riichi': sum(r.get('guard_riichi') or 0 for r in rows) / n,
    }


_ALT_LOAD = [0]


def load_mod(path=None):
    """加载被测主程序为独立 module。

    `path=None`（默认）→ 加载 ROOT/日麻记牌器增强版.py，行为与历史版本
    完全一致（模块名固定 'bb_sim2_mod'，并写入 _MK 供规则层用）。

    `path=<快照文件>` → 加载**另一个版本**作为独立 module（模块名唯一，
    不覆盖 sys.modules 里的 'bb_sim2_mod'，也不动 _MK）。
    用途：bb_arena --src-b 把历史快照作为 B 臂与当前版本对打。
    ★规则层（牌山/向听/役种/点数）永远只用第一个加载的模块★
    —— 判分必须单一来源，否则两个版本连"和了怎么算分"都可能不一致。
    ★r57.75 再修★ `_MK` 现在**每次加载都写**：bb_versus.py 的 1v3 配对
    里每个 worker 进程只加载自己臂的那一个模块（可能是快照），
    规则层 `simulate_one` 要用 `_MK` —— 若只在 path=None 时写，
    快照臂 worker 的 `_MK` 就是 None ⇒ 一开局就崩。
    （在 bb_versus 的"每进程一个模块"用法下不存在两个模块抢 _MK 的问题。）
    """
    global _MK
    src = path or SRC
    if path is None:
        name = 'bb_sim2_mod'
    else:
        _ALT_LOAD[0] += 1
        name = 'bb_mod_alt%d' % _ALT_LOAD[0]
    spec = importlib.util.spec_from_file_location(name, src)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    _MK = mod.MahjongTile
    return mod


def print_diag(diag):
    n = len(diag)
    if not n:
        print('\n[diag] 无记录')
        return
    div = [d for d in diag if d['diverged']]
    print('\n' + '=' * 78)
    print(' 分歧诊断（我方 %d 次决策）' % n)
    print('=' * 78)
    print('  与纯牌效不同的选择: %d 次 (%.1f%%)' % (len(div), len(div) / n * 100))
    if div:
        worse = [d for d in div if d['d_sh'] > 0]
        same = [d for d in div if d['d_sh'] == 0]
        better = [d for d in div if d['d_sh'] < 0]
        print('  ├ 退向听（纯亏速度）: %d 次' % len(worse))
        print('  ├ 同向听但换牌: %d 次' % len(same))
        print('  └ 反而进向听: %d 次' % len(better))
        if same:
            avg = sum(d['d_uk'] for d in same) / len(same)
            print('  同向听换牌的进张差: 平均 %+.1f 张' % avg)
            for d in sorted(same, key=lambda x: x['d_uk'])[:5]:
                print('    seed=%d 第%d巡 %d向听 算法打%s / 牌效打%s 进张 %d→%d (%+d)'
                      % (d['seed'], d['turn'], d['sh0'], d['bb'], d['eff'],
                         d['uk_eff'], d['uk_bb'], d['d_uk']))
    ri = sum(1 for d in diag if d['riichi'])
    print('  立直裁决 ✅ 占比: %d/%d = %.1f%%' % (ri, n, ri / n * 100))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=20)
    ap.add_argument('--seed', type=int, default=9000)
    ap.add_argument('--policies', default='bbm,eff')
    ap.add_argument('--json', default='')
    ap.add_argument('--quiet', action='store_true')
    ap.add_argument('--diag', action='store_true')
    args = ap.parse_args()

    t0 = time.time()
    mod = load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    policies = [p.strip() for p in args.policies.split(',') if p.strip()]
    for p in policies:
        if p not in POLICY:
            print('!! 未知策略 %r，可选 %s' % (p, list(POLICY)))
            return 2

    bb = None
    if any(POLICY[p]['decider'] == 'bb' for p in policies):
        bb = BlackBox(mod, GUI)
        print('[sim] 黑盒就绪（GUI 已隐藏）')

    all_rows = {}
    all_diag = []
    # 记下常量原值，每个策略跑之前复位，避免上一个策略的覆写漏到下一个
    _uk_defaults = {k: getattr(mod, k) for k in UK_KNOBS if hasattr(mod, k)}

    def _apply_uk(pol):
        for k, v in _uk_defaults.items():
            setattr(mod, k, v)
        ov = POLICY[pol].get('uk') or {}
        for k, v in ov.items():
            if hasattr(mod, k):
                setattr(mod, k, v)
        if ov:
            print('[sim] %s 常量覆写 %s' % (pol, ov))

    def _run_all():
        for pol in policies:
            _apply_uk(pol)
            rows = []
            t_p = time.time()
            for g in range(args.games):
                seed = args.seed + g
                dl = all_diag if (args.diag and POLICY[pol]['decider'] == 'bb') else None
                try:
                    r = simulate_one(seed, pol, bb, mod, diag=dl)
                except Exception as e:
                    import traceback
                    traceback.print_exc()
                    r = {'seed': seed, 'policy': pol, 'result': 'exc',
                         'our_win': False, 'our_delta': 0, 'exc': repr(e),
                         'tenpai_reached': False, 'our_dealin': False,
                         'our_han': 0, 'our_turn': None, 'our_tenpai_turn': None,
                         'our_riichi': False, 'our_melds': 0, 'our_furiten': False,
                         'our_dora': 0, 'our_ura': 0, 'our_limit': '',
                         'our_names': [], 'our_ron_pts': 0, 'dealin_pts': 0,
                         'tenpai_best_han': 0, 'tenpai_live': 0,
                         'tenpai_kinds': 0, 'tenpai_dead': False, 'draws': 0,
                         'winner': None, 'our_way': ''}
                rows.append(r)
                if not args.quiet:
                    if r['our_win']:
                        tag = ('和了%s %d番%s %s点 第%s巡'
                               % (r['our_way'], r['our_han'],
                                  ('%s符' % r['our_fu']) if r['our_fu'] else '',
                                  r['our_ron_pts'], r['our_turn']))
                        if r['our_names']:
                            tag += ' [%s]' % '+'.join(r['our_names'][:4])
                        if r['our_dora'] or r['our_ura']:
                            tag += ' 宝%d裏%d' % (r['our_dora'], r['our_ura'])
                    elif r['our_dealin']:
                        tag = '放铳 %s点' % r['dealin_pts']
                    else:
                        tag = r['result']
                    print('  [%s] seed=%d %-52s Δ%+6d%s'
                          % (pol, seed, tag, r['our_delta'],
                             ('  ⚠%s' % r['exc']) if r['exc'] else ''))
            all_rows[pol] = rows
            s = summarize(rows)
            print('[sim] %s 完成 %.1fs | 和了 %.1f%% 平均%.2f番 听牌 %.1f%% '
                  '放铳 %.1f%% EV %+.0f点/局'
                  % (pol, time.time() - t_p, s['our_win_rate'] * 100,
                     s['avg_han'], s['tenpai_rate'] * 100,
                     s['dealin_rate'] * 100, s['ev']))

    if bb is not None:
        # ★主线程必须跑 mainloop★ 分析在后台线程
        th = threading.Thread(target=_run_all, name='bb_sim2_worker', daemon=True)
        th.start()
        bb.app.root.after(200, lambda: None)

        def _watch():
            if th.is_alive():
                bb.app.root.after(150, _watch)
            else:
                bb.app.root.quit()
        bb.app.root.after(150, _watch)
        bb.app.root.mainloop()
        th.join(timeout=30)
    else:
        _run_all()

    if bb:
        bb.close()

    print('\n' + '=' * 78)
    print(' 汇总（%d 局/策略，seed %d..%d）' % (args.games, args.seed,
                                              args.seed + args.games - 1))
    print('=' * 78)
    print('%-6s %7s %8s %8s %8s %9s %8s %9s' % (
        '策略', '和了率', '自摸/荣', '平均番', '平均打点', '和了巡目', '放铳率', 'EV点/局'))
    for pol in policies:
        s = summarize(all_rows[pol])
        print('%-6s %6.1f%% %3d/%-4d %8.2f %8.0f %9s %7.1f%% %+9.0f' % (
            pol, s['our_win_rate'] * 100, s['our_tsumo'], s['our_ron'],
            s['avg_han'], s['avg_ron_pts'],
            ('%.1f' % s['avg_win_turn']) if s['avg_win_turn'] else '-',
            s['dealin_rate'] * 100, s['ev']))
    print('-' * 78)
    for pol in policies:
        s = summarize(all_rows[pol])
        b = s['han_buckets']
        print('%-6s 听牌 %.1f%%(第%s巡) 流局 %.1f%% 立直 %.1f%% 副露 %.1f%% '
              '振听 %.1f%% 异常 %.1f%%'
              % (pol, s['tenpai_rate'] * 100,
                 ('%.1f' % s['avg_tenpai_turn']) if s['avg_tenpai_turn'] else '-',
                 s['draw_rate'] * 100, s['riichi_rate'] * 100,
                 s['meld_rate'] * 100, s['furiten_rate'] * 100,
                 s['exc_rate'] * 100))
        print('%-6s 番数 1:%d 2:%d 3-4:%d 5-7:%d 8+:%d 役满:%d | 平均宝牌 %.2f 裏 %.2f'
              % ('', b['1番'], b['2番'], b['3-4番'], b['5-7番'], b['8番+'],
                 b['役满'], s['avg_dora'], s['avg_ura']))
        print('%-6s 听牌画像 打点上限 %.2f番 有效待牌 %.1f枚 无役死听 %.1f%% | '
              '放铳均 %.0f点'
              % ('', s['avg_tenpai_han'] or 0, s['avg_tenpai_live'] or 0,
                 s['dead_rate'] * 100, s['avg_dealin_pts']))
    print('\n[sim] 总耗时 %.1fs' % (time.time() - t0))

    if all_diag:
        print_diag(all_diag)

    if args.json:
        payload = {'rows': all_rows,
                   'summary': {p: summarize(all_rows[p]) for p in policies}}
        if all_diag:
            payload['diag'] = all_diag
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        print('[sim] 明细写入 %s' % args.json)
    return 0


if __name__ == '__main__':
    sys.exit(main())
