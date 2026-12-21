# -*- coding: utf-8 -*-
"""黑盒模拟实战台（bb_sim）· v1

目的：不接雀魂，直接给算法一副**真实牌山**，看它能不能胡得又快又大番。

## 三条设计红线

1. **不偷看**：模拟器持有四家真实手牌（上帝视角），但喂给算法时
   他家 `player_hands` 一律置空 —— 与生产环境一致（雀魂不给你看别家手牌）。
   已验证算法只读 `player_hands[my_pos]`，MC 采样池只扣公开信息。

2. **配对对照**：同一副牌（同一 seed）分别跑「算法决策」和「纯牌效决策」。
   两边摸到的牌、对手行为完全相同 ⇒ 差异只能归因于**我方策略**，
   而不是运气。这是"快不快、大不大"唯一站得住的比法。

3. **黑盒**：我方出牌只通过 `_smart_discard_analysis_core()` 拿，
   不复制、不改写它的任何评分逻辑；连立直判定也从它的诊断日志里读。

## v1 边界（不藏着）

- 无副露（不吃碰杠）：只测门清推进 + 立直 + 和牌。副露策略另做一版。
- 无振听：立直后不判振听，荣和判定只看役种是否成立。
- 无巡目上限以外的特殊规则（九种九牌/四风连打等不实现）。

用法：
  ZSMJ_NO_LOCK=1 <系统Python3.14> bb_sim.py --games 20 --seed 1000
  ZSMJ_NO_LOCK=1 <系统Python3.14> bb_sim.py --games 20 --seed 1000 --policies bb,eff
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
# 牌与向听（模拟器自用，独立于被测算法）
# ══════════════════════════════════════════════════════════════
SUITS = ('man', 'pin', 'sou')
HONOR_CN = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}

# 34 种牌 → 索引 0..33
KINDS = [(s, v) for s in SUITS for v in range(1, 10)] + \
        [('honor', v) for v in range(1, 8)]
KIDX = {k: i for i, k in enumerate(KINDS)}

# 由 load_mod() 注入：MahjongTile 构造器（避免在模块导入期就依赖被测程序）
_MK = None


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


@lru_cache(maxsize=200000)
def _shanten_std(c):
    """标准形向听（c 为 34 长 tuple）。"""
    c = list(c)
    best = [8]

    def dfs(i, mentsu, taatsu, pair):
        while i < 34 and c[i] == 0:
            i += 1
        if i >= 34:
            tt = taatsu
            if mentsu + tt > 4:
                tt = max(0, 4 - mentsu)
            v = 8 - 2 * mentsu - tt - (1 if pair else 0)
            if v < best[0]:
                best[0] = v
            return
        # 整张跳过（当孤张丢弃）
        dfs(i + 1, mentsu, taatsu, pair)
        # 刻子
        if c[i] >= 3:
            c[i] -= 3
            dfs(i, mentsu + 1, taatsu, pair)
            c[i] += 3
        # 顺子
        if i < 27 and i % 9 <= 6 and c[i + 1] and c[i + 2]:
            c[i] -= 1
            c[i + 1] -= 1
            c[i + 2] -= 1
            dfs(i, mentsu + 1, taatsu, pair)
            c[i] += 1
            c[i + 1] += 1
            c[i + 2] += 1
        # 对子
        if c[i] >= 2:
            if not pair:
                c[i] -= 2
                dfs(i, mentsu, taatsu, True)
                c[i] += 2
            c[i] -= 2
            dfs(i, mentsu, taatsu + 1, pair)
            c[i] += 2
        # 两面/嵌张
        if i < 27:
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


def shanten(counts34):
    """综合向听：标准形 / 七对子 / 国士 取最小。"""
    c = tuple(counts34)
    best = _shanten_std(c)
    # 七对子
    pairs = sum(1 for x in c if x >= 2)
    kinds = sum(1 for x in c if x >= 1)
    chiitoi = 6 - pairs + max(0, 7 - kinds)
    if chiitoi < best:
        best = chiitoi
    # 国士
    yaochu = [0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33]
    kinds_y = sum(1 for i in yaochu if c[i] >= 1)
    has_pair_y = any(c[i] >= 2 for i in yaochu)
    kokushi = 13 - kinds_y - (1 if has_pair_y else 0)
    if kokushi < best:
        best = kokushi
    return best


def ukeire(counts34, base=None):
    """有效进张枚数（打这张之后能降向听的剩余张数）。"""
    c = list(counts34)
    if base is None:
        base = shanten(c)
    total = 0
    for i in range(34):
        if c[i] >= 4:
            continue
        c[i] += 1
        if shanten(c) < base:
            total += 4 - (c[i] - 1)
        c[i] -= 1
    return total


# ══════════════════════════════════════════════════════════════
# 牌山
# ══════════════════════════════════════════════════════════════
def build_wall(rng, MahjongTile):
    """136 张，含 3 张赤5（每花色一张）。"""
    wall = []
    for i, (s, v) in enumerate(KINDS):
        for _ in range(4):
            wall.append((i, False))
    # 把每个花色的第一张 5 标成赤
    for s_i, s in enumerate(SUITS):
        idx5 = KIDX[(s, 5)]
        for j, (k, red) in enumerate(wall):
            if k == idx5:
                wall[j] = (k, True)
                break
    rng.shuffle(wall)
    tiles = [MahjongTile(KINDS[k][0], KINDS[k][1], red) for k, red in wall]
    return tiles


class Deal(object):
    """一次配牌：四家暗手 + 宝牌指示牌 + 王牌后余下的活牌山。"""
    __slots__ = ('hands', 'dora_ind', 'live')

    def __init__(self, hands, dora_ind, live):
        self.hands = hands
        self.dora_ind = dora_ind
        self.live = live


def make_deal(rng, MahjongTile, dealer='east'):
    wall = build_wall(rng, MahjongTile)
    seats = ['east', 'south', 'west', 'north']
    hands = {}
    p = 0
    for s in seats:
        hands[s] = wall[p:p + 13]
        p += 13
    # 王牌 14 张：第一张做宝牌指示牌
    dead = wall[p:p + 14]
    live = wall[p + 14:]
    return Deal(hands, dead[0], live)


# ══════════════════════════════════════════════════════════════
# 对手策略：纯牌效
# ══════════════════════════════════════════════════════════════
def eff_discard_index(hand14):
    """牌效选择：向听最小 → 进张最大 → 字牌/幺九优先（简单定型）。

    性能：先只算向听（lru 缓存命中率高，几乎免费），筛出向听最小的
    那几个候选再算进张 —— 进张（ukeire）才是真正的开销大头（每次 34 次
    向听）。14 个候选全算进张 = 1.1s/决策，筛完只剩 1~4 个 ≈ 0.2s。
    """
    c = [0] * 34
    for t in hand14:
        c[t2i(t)] += 1
    base = shanten(c)
    cands = []
    for i in range(34):
        if c[i] == 0:
            continue
        c[i] -= 1
        cands.append((i, shanten(c)))
        c[i] += 1
    if not cands:
        return t2i(hand14[-1])
    min_sh = min(sh for _, sh in cands)
    # 只在最小向听那一档里比进张；若最小档就一张，直接返回
    keep = [i for i, sh in cands if sh == min_sh]
    if len(keep) == 1:
        return keep[0]

    best = None
    for i in keep:
        c[i] -= 1
        uk = ukeire(c, min_sh)
        c[i] += 1
        is_honor = 1 if KINDS[i][0] == 'honor' else 0
        v = KINDS[i][1]
        is_yao = 1 if (KINDS[i][0] == 'honor' or v in (1, 9)) else 0
        key = (-uk, -is_honor, -is_yao, i)
        if best is None or key < best[0]:
            best = (key, i)
    return best[1] if best else keep[0]


# ══════════════════════════════════════════════════════════════
# 黑盒：把局面喂给被测算法，拿回推荐出牌
# ══════════════════════════════════════════════════════════════
class BlackBox(object):
    def __init__(self, mod, GUI):
        self.mod = mod
        self.app = GUI()
        self.app.root.withdraw()
        # 关掉一切外发/刷 UI 的旁路
        for fn in ('_maybe_auto_play', '_bump_rec_streak', '_update_work_log',
                   '_stop_meld_flash', '_stop_analysis_loading',
                   '_stop_mini_meld_flash', '_render_meld_alert'):
            if hasattr(self.app, fn):
                setattr(self.app, fn, lambda *a, **k: None)
        self.diag = []          # 本次决策期间捕获的诊断行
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

    def decide(self, my_hand14, public_discards, melds, dora_ind,
               riichi_players, is_dealer, round_wind='东'):
        """返回 (推荐牌字符串, 立直裁决, 诊断行列表)。"""
        a = self.app
        a.turn_manager.set_player_wind('东')
        a.player_wind_var.set('东')
        a.round_wind_var.set(round_wind)
        a.is_dealer_var.set(bool(is_dealer))

        a.player_hands['east'] = list(my_hand14)
        # ★红线★ 他家手牌置空 —— 模拟器知道，但绝不告诉算法
        for pos in ('south', 'west', 'north'):
            a.player_hands[pos] = []

        for pos in ('east', 'south', 'west', 'north'):
            a.public_discards[pos] = list(public_discards.get(pos, []))
            a.player_melds[pos] = list(melds.get(pos, []))

        a.current_dora_indicators = [dora_ind] if dora_ind else []
        a.riichi_players = set(riichi_players or ())
        a._current_best_discard = None
        a._last_drawn_tile = str(my_hand14[-1]) if my_hand14 else ''
        # ★跨局状态必须清干净★ 否则上一局的手牌快照/连推计数/摸切标记
        # 会漏到下一局，同一 seed 的结果会随"前面跑过什么"而变（实测复现过）。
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

        self.diag = []
        try:
            # ★调用方必须在后台线程★
            # `_smart_discard_analysis_core` 里的 `_mc_get_tables()` 有主线程闸门：
            # 主线程调用时 `_mc_state_key()` 返回 None ⇒ MC 表 0 家 ⇒ 回落启发式。
            # 生产环境是「mainloop 在主线程 + 分析在后台线程」，所以这里也一样：
            # 主线程跑 mainloop（处理 root.after 的 UI 回调），模拟在后台线程跑。
            # 若误在主线程调用，MC 会静默失效 —— 直接报错，别让结果失真。
            if threading.current_thread() is threading.main_thread():
                raise RuntimeError(
                    'decide() 必须从后台线程调用，否则 MC 表会回落启发式')
            a._smart_discard_analysis_core()
            # 结果是在 `root.after(0, show_result)` 里落到 `_current_best_discard`
            # 的 —— 那是主线程的活儿。这里排一个同队列的空回调，等它执行完，
            # 就说明 show_result 已经跑过（Tk 的 after 是 FIFO）。
            _sync = threading.Event()
            try:
                a.root.after(0, _sync.set)
            except Exception:
                pass
            if not _sync.wait(timeout=20):
                return None, '', ['EXC:ui_sync_timeout']
        except Exception as e:
            return None, '', ['EXC:%r' % (e,)]

        best = getattr(a, '_current_best_discard', None)
        verdict = ''
        for line in self.diag:
            if '🎲 立直判断' in line:
                verdict = line
                break
        return best, verdict, list(self.diag)


# ══════════════════════════════════════════════════════════════
# 单局模拟
# ══════════════════════════════════════════════════════════════
SEATS = ['east', 'south', 'west', 'north']
NEXT = {'east': 'south', 'south': 'west', 'west': 'north', 'north': 'east'}


class GameResult(dict):
    pass


def _counts(tiles):
    c = [0] * 34
    for t in tiles:
        c[t2i(t)] += 1
    return c


def _win_check(YakuAnalyzer, hand14, win_tile, is_tsumo, is_richi,
               round_wind_num, seat_wind_num):
    """和了判定 + 番数。返回 (是否和了, 番, 符, 役名列表)。"""
    try:
        r = YakuAnalyzer.analyze_yaku_detail(
            list(hand14), winning_tile=win_tile, is_menzen=True,
            is_richi=is_richi, is_tsumo=is_tsumo,
            round_wind=round_wind_num, seat_wind=seat_wind_num)
    except Exception:
        return False, 0, 0, []
    if not r.get('is_win_form'):
        return False, 0, 0, []
    han = int(r.get('total_han') or 0)
    yk = int(r.get('yakuman') or 0)
    if yk > 0:
        han = 13 * yk
    names = list(r.get('names') or [])
    if han <= 0 and yk <= 0:
        return False, 0, 0, []          # 无役不能和
    return True, han, int(r.get('fu') or 0), names


def tenpai_profile(YakuAnalyzer, hand13, is_richi, round_wind_num,
                   seat_wind_num, seen_counts):
    """听牌手的画像：打点上限 + 有效待牌枚数。

    这是「胡得大不大」最稳的度量 —— 每一手听牌都能算，不必等真和到牌，
    因此不受「牌有没有来」的运气影响。

    返回 (max_han, live_waits, n_wait_kinds, waits_desc)：
      · max_han   : 按所有和了牌里番数最高的那个算（含立直 1 番）
      · live_waits: 扣掉已见牌后，还能摸到的待牌总枚数（"剩N张"之和）
      · n_wait_kinds: 待牌种类数
    """
    c = _counts(hand13)
    best_han = 0
    live = 0
    kinds = 0
    desc = []
    for i in range(34):
        if c[i] >= 4:
            continue
        s, v = KINDS[i]
        t = _MK(s, v)
        ok, han, fu, names = _win_check(
            YakuAnalyzer, list(hand13) + [t], t, False, is_richi,
            round_wind_num, seat_wind_num)
        if not ok:
            continue
        kinds += 1
        remain = 4 - int(seen_counts[i])
        if remain < 0:
            remain = 0
        live += remain
        if han > best_han:
            best_han = han
        desc.append('%s(%d番,剩%d)' % (i2name(i), han, remain))
    return best_han, live, kinds, desc


def simulate_one(seed, policy, bb, mod, dealer='east', diag=None):
    """跑一局。policy: 'bb'（被测算法）或 'eff'（纯牌效对照）。

    diag 传入 list 时，逐巡记录「算法选牌 vs 纯牌效选牌」的分歧与代价。
    """
    rng = random.Random(seed)
    T = mod.MahjongTile
    YA = mod.YakuAnalyzer

    deal = make_deal(rng, T, dealer)
    hands = {s: list(deal.hands[s]) for s in SEATS}
    discards = {s: [] for s in SEATS}
    melds = {s: [] for s in SEATS}
    riichi = {s: False for s in SEATS}
    live = list(deal.live)

    # 门风：我固定东家（庄家），其余按座次
    wind_num = {'east': 1, 'south': 2, 'west': 3, 'north': 4}
    round_wind_num = 1

    res = GameResult(
        seed=seed, policy=policy,
        our_win=False, our_way='', our_turn=None, our_han=0,
        our_tenpai_turn=None, our_riichi=False, our_dealin=False,
        result='draw', winner=None, turns=0, our_discards=0,
        exc='', tenpai_reached=False,
        tenpai_best_han=0, tenpai_live=0, tenpai_kinds=0, tenpai_desc='',
        tenpai_dead=False,
    )

    order = ['east', 'south', 'west', 'north']
    if dealer != 'east':
        i = order.index(dealer)
        order = order[i:] + order[:i]

    turn_no = 0
    for draw_round in range(70):
        for seat in order:
            if not live:
                res['result'] = 'draw'
                return res
            t = live.pop(0)
            hands[seat].append(t)
            turn_no += 1

            # ---- 自摸判定 ----
            if len(hands[seat]) == 14:
                ok, han, fu, names = _win_check(
                    YA, hands[seat], t, True, riichi[seat],
                    round_wind_num, wind_num[seat])
                if ok:
                    res['result'] = ('our_tsumo' if seat == 'east'
                                     else 'opp_tsumo')
                    res['winner'] = seat
                    if seat == 'east':
                        res.update(our_win=True, our_way='tsumo',
                                   our_han=han, our_turn=res['our_discards'] + 1)
                    return res

            # ---- 出牌决策 ----
            want_riichi = False
            if seat == 'east':
                if policy == 'bb' and bb is not None:
                    best, verdict, _diag = bb.decide(
                        hands['east'], discards, melds, deal.dora_ind,
                        [s for s in SEATS if riichi[s]],
                        is_dealer=(dealer == 'east'))
                    if best is None:
                        res['exc'] = 'bb_returned_none'
                        best_i = eff_discard_index(hands['east'])
                    else:
                        best_i = None
                        for t2 in hands['east']:
                            if str(t2) == best:
                                best_i = t2i(t2)
                                break
                        if best_i is None:
                            res['exc'] = 'bb_tile_not_in_hand:%s' % best
                            best_i = eff_discard_index(hands['east'])
                    # 立直裁决：算法说 ✅ 才算（这就是它真实的立直判断）
                    want_riichi = bool(verdict and '✅' in verdict)
                    # ---- 分歧诊断：算法选牌 vs 纯牌效选牌 ----
                    if diag is not None and best_i is not None:
                        try:
                            _eff_i = eff_discard_index(hands['east'])
                            _c = _counts(hands['east'])
                            _sh0 = shanten(_c)
                            _c[best_i] -= 1
                            _sh_bb = shanten(_c)
                            _uk_bb = ukeire(_c, _sh_bb)
                            _c[best_i] += 1
                            _c[_eff_i] -= 1
                            _sh_eff = shanten(_c)
                            _uk_eff = ukeire(_c, _sh_eff)
                            _c[_eff_i] += 1
                            diag.append({
                                'seed': seed, 'turn': res['our_discards'] + 1,
                                'sh0': _sh0,
                                'bb': i2name(best_i), 'eff': i2name(_eff_i),
                                'diverged': best_i != _eff_i,
                                'sh_bb': _sh_bb, 'sh_eff': _sh_eff,
                                'uk_bb': _uk_bb, 'uk_eff': _uk_eff,
                                'd_uk': _uk_bb - _uk_eff,
                                'd_sh': _sh_bb - _sh_eff,
                                'riichi': want_riichi,
                            })
                        except Exception:
                            pass
                else:
                    best_i = eff_discard_index(hands['east'])
                    # 对照策略也立直（打出后确实听牌才生效）——
                    # 否则 bb 有立直 +1 番、eff 没有，比出来的番数差是假的。
                    want_riichi = True
            else:
                best_i = eff_discard_index(hands[seat])

            # 实际打出
            discarded = None
            for j, t2 in enumerate(hands[seat]):
                if t2i(t2) == best_i:
                    discarded = hands[seat].pop(j)
                    break
            if discarded is None:
                discarded = hands[seat].pop()
            discards[seat].append(discarded)
            if seat == 'east':
                res['our_discards'] += 1
                _c13 = _counts(hands['east'])
                _sh = shanten(_c13)
                # 立直：必须在打出后确实听牌，且此前未立直
                # ★必须排在听牌画像之前★ —— 立直本身给 1 番，无役门清手
                # 不立直就是"听牌但荣不了"，画像会算成 0 番 0 待牌。
                if want_riichi and (not riichi['east']) and _sh == 0:
                    riichi['east'] = True
                    res['our_riichi'] = True
                # 听牌到达巡目 + 首次听牌的画像（打点上限 / 有效待牌）
                if res['our_tenpai_turn'] is None and _sh == 0:
                    res['our_tenpai_turn'] = res['our_discards']
                    res['tenpai_reached'] = True
                    try:
                        _seen = _counts(hands['east'])
                        for _s in SEATS:
                            _seen = [a + b for a, b in
                                     zip(_seen, _counts(discards[_s]))]
                        if deal.dora_ind is not None:
                            _seen = [a + b for a, b in
                                     zip(_seen, _counts([deal.dora_ind]))]
                        _h, _live, _nk, _desc = tenpai_profile(
                            YA, hands['east'], riichi['east'],
                            round_wind_num, wind_num['east'], _seen)
                        res['tenpai_best_han'] = _h
                        res['tenpai_live'] = _live
                        res['tenpai_kinds'] = _nk
                        res['tenpai_desc'] = ' '.join(_desc[:6])
                        # ★无役死听判定★：不立直的话这手牌能不能和？
                        # 打点 0 且待牌 0 ⇒ 门清无役听牌。此时若也不立直，
                        # 这手牌在规则上**根本和不了**，只能等改听。
                        if _nk == 0:
                            _h0, _l0, _k0, _ = tenpai_profile(
                                YA, hands['east'], False,
                                round_wind_num, wind_num['east'], _seen)
                            res['tenpai_dead'] = (_k0 == 0)
                    except Exception:
                        pass

            # ---- 荣和判定 ----
            for other in SEATS:
                if other == seat:
                    continue
                h14 = list(hands[other]) + [discarded]
                if len(h14) != 14:
                    continue
                ok, han, fu, names = _win_check(
                    YA, h14, discarded, False, riichi[other],
                    round_wind_num, wind_num[other])
                if ok:
                    res['result'] = ('our_ron' if other == 'east'
                                     else 'opp_ron')
                    res['winner'] = other
                    if other == 'east':
                        res.update(our_win=True, our_way='ron',
                                   our_han=han, our_turn=res['our_discards'])
                    else:
                        if seat == 'east':
                            res['our_dealin'] = True
                    return res
            # 别家荣和我：我打出的牌被别人和 → 已在上面处理

    res['result'] = 'draw'
    return res


# ══════════════════════════════════════════════════════════════
# 主流程
# ══════════════════════════════════════════════════════════════
def load_mod():
    global _MK
    spec = importlib.util.spec_from_file_location('bb_sim_mod', SRC)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['bb_sim_mod'] = mod
    spec.loader.exec_module(mod)
    _MK = mod.MahjongTile
    return mod


def print_diag(diag):
    """分歧诊断：算法选牌 vs 纯牌效选牌，各自付了多少速度代价。"""
    n = len(diag)
    if not n:
        print('\n[diag] 无记录')
        return
    div = [d for d in diag if d['diverged']]
    print('\n' + '=' * 70)
    print(' 分歧诊断（我方 %d 次决策）' % n)
    print('=' * 70)
    print('  与纯牌效不同的选择: %d 次 (%.1f%%)' % (len(div), len(div) / n * 100))
    if not div:
        return
    # 退向听的次数（这是纯亏）
    worse_sh = [d for d in div if d['d_sh'] > 0]
    same_sh = [d for d in div if d['d_sh'] == 0]
    better_sh = [d for d in div if d['d_sh'] < 0]
    print('  ├ 退向听（纯亏速度）: %d 次' % len(worse_sh))
    print('  ├ 同向听但换牌: %d 次' % len(same_sh))
    print('  └ 反而进向听: %d 次' % len(better_sh))
    if same_sh:
        avg = sum(d['d_uk'] for d in same_sh) / len(same_sh)
        print('  同向听换牌的进张差: 平均 %+.1f 张（负数=比纯牌效少）' % avg)
        worst = sorted(same_sh, key=lambda d: d['d_uk'])[:5]
        print('  进张损失最大的 5 手:')
        for d in worst:
            print('    seed=%d 第%d巡 %d向听 算法打%s / 牌效打%s  进张 %d→%d (%+d)'
                  % (d['seed'], d['turn'], d['sh0'], d['bb'], d['eff'],
                     d['uk_eff'], d['uk_bb'], d['d_uk']))
    # 立直裁决分布
    ri = sum(1 for d in diag if d['riichi'])
    print('  立直裁决 ✅ 占比: %d/%d = %.1f%%'
          % (ri, n, ri / n * 100))


def summarize(rows):
    n = len(rows)
    if not n:
        return {}
    wins = [r for r in rows if r['our_win']]
    tenpai = [r for r in rows if r['tenpai_reached']]
    dealin = [r for r in rows if r['our_dealin']]
    exc = [r for r in rows if r['exc']]
    buckets = {'1-2番': 0, '3-4番': 0, '5番+': 0, '役满': 0}
    for r in wins:
        h = r['our_han']
        if h >= 13:
            buckets['役满'] += 1
        elif h >= 5:
            buckets['5番+'] += 1
        elif h >= 3:
            buckets['3-4番'] += 1
        else:
            buckets['1-2番'] += 1
    return {
        'games': n,
        'han_buckets': buckets,
        'opp_win_rate': sum(1 for r in rows
                            if r['result'] in ('opp_tsumo', 'opp_ron')) / n,
        'our_win_rate': len(wins) / n,
        'our_tsumo': sum(1 for r in wins if r['our_way'] == 'tsumo'),
        'our_ron': sum(1 for r in wins if r['our_way'] == 'ron'),
        'avg_han': (sum(r['our_han'] for r in wins) / len(wins)) if wins else 0.0,
        'avg_win_turn': (sum(r['our_turn'] for r in wins) / len(wins)) if wins else None,
        'tenpai_rate': len(tenpai) / n,
        'avg_tenpai_turn': (sum(r['our_tenpai_turn'] for r in tenpai) / len(tenpai)) if tenpai else None,
        'avg_tenpai_han': (sum(r['tenpai_best_han'] for r in tenpai) / len(tenpai)) if tenpai else None,
        'avg_tenpai_live': (sum(r['tenpai_live'] for r in tenpai) / len(tenpai)) if tenpai else None,
        'dealin_rate': len(dealin) / n,
        'riichi_rate': sum(1 for r in rows if r['our_riichi']) / n,
        'draw_rate': sum(1 for r in rows if r['result'] == 'draw') / n,
        'exc_rate': len(exc) / n,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=10)
    ap.add_argument('--seed', type=int, default=1000)
    ap.add_argument('--policies', default='bb,eff')
    ap.add_argument('--json', default='')
    ap.add_argument('--quiet', action='store_true')
    ap.add_argument('--diag', action='store_true',
                    help='逐巡记录「算法选牌 vs 纯牌效选牌」分歧（只对 bb 生效）')
    args = ap.parse_args()

    t0 = time.time()
    mod = load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    policies = [p.strip() for p in args.policies.split(',') if p.strip()]

    bb = None
    if 'bb' in policies:
        bb = BlackBox(mod, GUI)
        print('[sim] 黑盒就绪（GUI 已隐藏）')

    all_rows = {}
    all_diag = []

    def _run_all():
        for pol in policies:
            rows = []
            t_p = time.time()
            for g in range(args.games):
                seed = args.seed + g
                dlist = all_diag if (args.diag and pol == 'bb') else None
                r = simulate_one(seed, pol, bb, mod, diag=dlist)
                rows.append(r)
                if not args.quiet:
                    tag = ('和了 %s %d番 第%s巡' % (r['our_way'], r['our_han'],
                                                  r['our_turn'])
                           if r['our_win'] else
                           ('放铳' if r['our_dealin'] else r['result']))
                    print('  [%s] seed=%d %s%s' % (
                        pol, seed, tag,
                        ('  ⚠%s' % r['exc']) if r['exc'] else ''))
            all_rows[pol] = rows
            s = summarize(rows)
            print('[sim] %s 完成 %.1fs | 和了率 %.1f%% 平均%.2f番 '
                  '听牌率 %.1f%% 放铳 %.1f%%'
                  % (pol, time.time() - t_p, s['our_win_rate'] * 100,
                     s['avg_han'], s['tenpai_rate'] * 100,
                     s['dealin_rate'] * 100))

    if bb is not None:
        # ★主线程必须跑 mainloop★ —— 分析在后台线程，Tk 变量/控件回调
        # 只能在 mainloop 里处理；否则 MC 闸门生效、或 Tk 抛
        # "main thread is not in main loop"。
        th = threading.Thread(target=_run_all, name='bb_sim_worker',
                              daemon=True)
        th.start()
        bb.app.root.after(200, lambda: None)
        # 轮询：worker 结束就退出 mainloop（用 after 保持事件循环活着）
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

    print('\n' + '=' * 70)
    print(' 汇总（%d 局/策略，seed %d..%d）' % (args.games, args.seed,
                                              args.seed + args.games - 1))
    print('=' * 70)
    hdr = '%-8s %8s %8s %8s %9s %9s %8s' % (
        '策略', '和了率', '自摸/荣', '平均番', '和了巡目', '听牌巡目', '放铳率')
    print(hdr)
    for pol in policies:
        s = summarize(all_rows[pol])
        print('%-8s %7.1f%% %4d/%-3d %8.2f %9s %9s %7.1f%%' % (
            pol, s['our_win_rate'] * 100, s['our_tsumo'], s['our_ron'],
            s['avg_han'],
            ('%.1f' % s['avg_win_turn']) if s['avg_win_turn'] else '-',
            ('%.1f' % s['avg_tenpai_turn']) if s['avg_tenpai_turn'] else '-',
            s['dealin_rate'] * 100))
    print('-' * 70)
    for pol in policies:
        s = summarize(all_rows[pol])
        b = s['han_buckets']
        print('%-8s 听牌率 %.1f%%  流局 %.1f%%  立直 %.1f%%  异常 %.1f%%'
              % (pol, s['tenpai_rate'] * 100, s['draw_rate'] * 100,
                 s['riichi_rate'] * 100, s['exc_rate'] * 100))
        print('%-8s 番数分布 1-2番:%d  3-4番:%d  5番+:%d  役满:%d'
              % ('', b['1-2番'], b['3-4番'], b['5番+'], b['役满']))
        print('%-8s 听牌画像 打点上限 %.2f番  有效待牌 %.1f枚'
              % ('', s['avg_tenpai_han'] or 0, s['avg_tenpai_live'] or 0))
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


if __name__ == '__main__':
    main()
