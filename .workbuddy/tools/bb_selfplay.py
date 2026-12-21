# -*- coding: utf-8 -*-
"""四家全算法对弈引擎 —— 每个风位都可以是一个独立的"模型"。

和 `bb_sim2.py` 的区别：
  · bb_sim2：1 个我方（东家）+ 3 个牌效机器人，只统计我方；
  · 本文件：**4 家各自一个 brain**，可以全是算法、可以各带不同的模型参数，
    四家分别统计和了/番/打点/放铳/听牌/立直/EV。

「模型」= 一组策略常量（`UKEIRE_BUDGET_RATIO` 之类），不是神经网络权重。
天梯（`bb_ladder.py`）就是在这些常量上做爬山搜索。

复用 `bb_sim2` 的规则层（牌山/向听/进张/役种/符/点数/振听/宝牌），
只重写"谁来决策"这一层 —— 规则只写一份，避免两套口径打架。
"""
import random
import sys
import threading

import bb_sim2 as S

sys.stdout.reconfigure(encoding='utf-8')

SEATS = S.SEATS
_KI = S.KINDS
_MOD = None


def set_mod(mod):
    """把 `load_mod()` 拿到的被测模块注入（MahjongTile / YakuAnalyzer 从这里取）。"""
    global _MOD
    _MOD = mod
    return mod


# ══════════════════════════════════════════════════════════════
# brain：谁来决定这一家打什么
# ══════════════════════════════════════════════════════════════
def _can_meld(hand, tile, source_seat, my_seat):
    """廉价预筛：手里根本没有对子/刻子/搭子就不必跑役种分析。

    `_analyze_meld_opportunities` 会做役路评估（几十毫秒级），
    而绝大多数打出的牌跟这一家毫无关系。不预筛的话单局要多花几秒。
    """
    ti = S.t2i(tile)
    n = sum(1 for t in hand if S.t2i(t) == ti)
    if n >= 2:
        return True                     # 碰 / 明杠
    # 吃只可能发生在下家（顺时针下一家）
    if S.next_seat(source_seat) != my_seat:
        return False
    if tile.suit == 'honor':
        return False
    have = set(S.t2i(t) for t in hand)
    for lo in (tile.value - 2, tile.value - 1, tile.value):
        if lo < 1 or lo + 2 > 9:
            continue
        need = [S.KIDX[(tile.suit, x)] for x in (lo, lo + 1, lo + 2)
                if x != tile.value]
        if all(i in have for i in need):
            return True
    return False


class AlgoBrain(object):
    """跑真算法（28k 行主程序）的 brain。

    `model` 是 {模块常量名: 值}，只在**本家这次决策**期间生效。
    """

    kind = 'algo'

    def __init__(self, bb, name, model=None, melds=False):
        self.bb = bb
        self.name = name
        self.model = dict(model or {})
        self.melds = melds
        self.n_decide = 0
        self.n_fallback = 0
        self.n_meld_call = 0
        self.meld_accept = tuple(self.model.get('MELD_ACCEPT', ('✅',)))

    def meld_decide(self, pl, ctx, tile, source_seat):
        """走主程序 `_meld_verdict` 的副露裁决（不是牌效启发式）。"""
        if not _can_meld(pl['hand'], tile, source_seat, pl['seat']):
            return None, None
        self.n_meld_call += 1
        return self.bb.meld_decide(
            pl['seat'], pl['hand'],
            {s: x['discards'] for s, x in ctx['P'].items()},
            {s: x['melds'] for s, x in ctx['P'].items()},
            ctx['dora_ind'][0] if ctx['dora_ind'] else None,
            ctx['riichi_seats'],
            pl['seat'] == ctx['dealer'],
            ctx['round_wind'],
            tile, source_seat,
            accept=self.meld_accept)

    def discard(self, pl, ctx):
        best, verdict, diag = self.bb.decide(
            pl['hand'],
            {s: x['discards'] for s, x in ctx['P'].items()},
            {s: x['melds'] for s, x in ctx['P'].items()},
            ctx['dora_ind'][0] if ctx['dora_ind'] else None,
            ctx['riichi_seats'],
            pl['seat'] == ctx['dealer'],
            ctx['round_wind'],
            seat=pl['seat'],
            model=self.model)
        self.n_decide += 1
        idx = None
        if best is not None:
            for j, t in enumerate(pl['hand']):
                if str(t) == best:
                    idx = S.t2i(t)
                    break
        if idx is None:
            # 算法没给出可落地的牌 ⇒ 回落到牌效（并记一笔，报告里要写）
            self.n_fallback += 1
            idx = S.eff_discard_index(pl['hand'], pl['melds'])
            return idx, False
        return idx, bool(verdict and '✅' in verdict)


class EffBrain(object):
    """纯牌效机器人（v1/v2 里那三个"对手"）。"""

    kind = 'eff'

    def __init__(self, name, melds=True, riichi_always=True):
        self.name = name
        self.melds = melds
        self.riichi_always = riichi_always

    def discard(self, pl, ctx):
        threats = []
        for s in ctx['riichi_seats']:
            if s != pl['seat']:
                threats.append(set(S.t2i(t) for t in ctx['P'][s]['discards']))
        return S.eff_choose(pl, threats)

    def meld_decide(self, pl, ctx, tile, source_seat):
        return None, None


# ══════════════════════════════════════════════════════════════
# 单局
# ══════════════════════════════════════════════════════════════
def _new_stats():
    return {'win': False, 'way': '', 'han': 0, 'fu': None, 'pts': 0,
            'dora': 0, 'ura': 0, 'names': [], 'limit': '',
            'delta': 0, 'riichi': False, 'melds': 0, 'dealin': False,
            'dealin_pts': 0, 'tenpai': False, 'tenpai_turn': None,
            'tenpai_best_han': 0, 'tenpai_live': 0, 'turns': 0,
            'final_shanten': None, 'furiten': False, 'win_turn': None}


def simulate_game(seed, brains, dealer='east', round_wind=1, on_decide=None):
    """四家全 brain 的一局。返回 {seat: stats}。

    `on_decide(pl, P, info)` 可选回调：**在 brain 决策完之后、出牌之前**调用。
    之所以必须"决策完之后"：算法侧的防守评分（`_danger_against` /
    `_read_opponent_profile`）依赖 `BlackBox.decide()` 铺好的 app 状态
    （public_discards / player_hands[seat] / riichi_players），
    决策前调用读到的是**上一家**的视角。
    立直后的摸切不走 brain ⇒ 不回调（app 状态是别人的，测了也不算）。
    """
    rng = random.Random(seed)
    T = _MOD.MahjongTile
    YA = _MOD.YakuAnalyzer
    cfg_melds = {s: bool(brains[s].melds) for s in SEATS}

    wall = S.build_wall(rng, T)
    P = {}
    p = 0
    for s in SEATS:
        P[s] = S.new_player(s, wall[p:p + 13])
        p += 13
    dead = wall[p:p + 14]
    live = wall[p + 14:]

    dora_ind = [dead[0]]
    ura_ind = [dead[5]]
    kan_pool = [dead[10], dead[11], dead[12], dead[13]]
    kan_used = 0
    pot = 0

    st = {s: _new_stats() for s in SEATS}
    res = {'seed': seed, 'dealer': dealer, 'seats': st, 'result': 'draw',
           'winner': None, 'draws': 0, 'winner_han': 0, 'winner_pts': 0,
           'winner_way': ''}

    def seat_wind(s):
        return S.WIND_NUM[s]

    def riichi_seats():
        return [s for s in SEATS if P[s]['riichi']]

    def gctx(seat):
        return {'YA': YA, 'dora_ind': dora_ind, 'ura_ind': ura_ind,
                'is_dealer': seat == dealer, 'round_wind': round_wind,
                'seat_wind': S.WIND_NUM[seat]}

    def ctx_for(seat):
        return {'P': P, 'dora_ind': dora_ind, 'riichi_seats': riichi_seats(),
                'dealer': dealer, 'round_wind': round_wind}

    def record_tenpai(pl, turn_no):
        s = st[pl['seat']]
        if s['tenpai_turn'] is not None:
            return
        nm = len(pl['melds'])
        c13 = S.counts_of(pl['hand'])
        if S.shanten(c13, nm) != 0:
            return
        s['tenpai'] = True
        s['tenpai_turn'] = turn_no
        waits = S.wait_tiles(pl['hand'], nm)
        seen = list(c13)
        for x in SEATS:
            seen = [a + b for a, b in zip(seen, S.counts_of(P[x]['discards']))]
            seen = [a + b for a, b in
                    zip(seen, S.counts_of(S.meld_tiles(P[x]['melds'])))]
        seen = [a + b for a, b in zip(seen, S.counts_of(dora_ind))]
        s['tenpai_live'] = sum(max(0, 4 - seen[i]) for i in waits)
        # ★不算"待牌打点上限"★ 那要对每张待牌跑一次役种分析，
        #   四家 × 每巡一次 ⇒ 单局从 1 秒涨到 8 秒（实测 12 局 104 秒）。
        #   天梯的目标函数只用到 和了/番/打点/放铳，不需要这个字段。
        if waits & set(S.t2i(t) for t in pl['discards']):
            pl['furiten'] = True
            s['furiten'] = True

    def take_win(pl, w, way, pts=0):
        s = st[pl['seat']]
        s.update(win=True, way=way, han=w['han'], fu=w['fu'],
                 dora=w['dora'], ura=w['ura'], names=w['names'],
                 limit=w['limit'], melds=len(pl['melds']),
                 win_turn=s['turns'], pts=pts)
        res['winner'] = pl['seat']
        res['winner_han'] = w['han']
        res['winner_way'] = way
        res['winner_pts'] = pts
        res['result'] = 'win_%s' % pl['seat']

    turn = dealer
    pending_draw = True
    rinshan = False

    for _round in range(600):
        pl = P[turn]
        turn_no = st[pl['seat']]['turns']

        # ============ 摸牌 ============
        if pending_draw:
            if not live:
                break
            t = live.pop(0)
            pl['hand'].append(t)
            st[pl['seat']]['turns'] += 1
            turn_no = st[pl['seat']]['turns']
            res['draws'] += 1
            last_draw_was_last = (len(live) == 0)
            pl['pass_ron'] = False

            w = S.check_win(YA, pl, t, True, pl['riichi'], round_wind,
                            seat_wind(pl['seat']), pl['seat'] == dealer,
                            dora_ind, ura_ind,
                            {'is_haitei': last_draw_was_last and not rinshan,
                             'is_rinshan': rinshan,
                             'is_ippatsu': pl['ippatsu']})
            if w:
                d = S.settle_tsumo(pl['seat'], w, pot, dealer)
                for s2 in SEATS:
                    st[s2]['delta'] += d.get(s2, 0)
                take_win(pl, w, 'tsumo',
                         (w['score'] or {}).get('total', 0))
                return res
            rinshan = False

            # ============ 杠（可连续） ============
            for _k in range(4):
                if not cfg_melds[pl['seat']]:
                    break
                kk = S.decide_kan(pl, None, round_wind)
                if not kk:
                    break
                kind, kt = kk
                if kan_used >= len(kan_pool):
                    break
                if kind == 'ankan':
                    for _x in range(4):
                        for j, tt in enumerate(pl['hand']):
                            if S.t2i(tt) == S.t2i(kt):
                                pl['hand'].pop(j)
                                break
                    pl['melds'].append({'type': 'ankan',
                                        'tiles': [T(kt.suit, kt.value)
                                                  for _ in range(4)],
                                        'is_ankan': True})
                elif kind == 'kakan':
                    for j, tt in enumerate(pl['hand']):
                        if S.t2i(tt) == S.t2i(kt):
                            pl['hand'].pop(j)
                            break
                    for m in pl['melds']:
                        if m.get('type') == 'pon' and \
                                S.t2i(m['tiles'][0]) == S.t2i(kt):
                            m['type'] = 'kan'
                            m['tiles'] = list(m['tiles']) + [kt]
                            m['is_ankan'] = False
                            break
                if len(dora_ind) < 5:
                    dora_ind.append(dead[len(dora_ind)])
                    ura_ind.append(dead[5 + len(ura_ind)])
                rep = kan_pool[kan_used]
                kan_used += 1
                pl['hand'].append(rep)
                res['draws'] += 1
                rinshan = True
                pl['ippatsu'] = False
                w = S.check_win(YA, pl, rep, True, pl['riichi'], round_wind,
                                seat_wind(pl['seat']), pl['seat'] == dealer,
                                dora_ind, ura_ind, {'is_rinshan': True})
                if w:
                    d = S.settle_tsumo(pl['seat'], w, pot, dealer)
                    for s2 in SEATS:
                        st[s2]['delta'] += d.get(s2, 0)
                    take_win(pl, w, 'tsumo',
                             (w['score'] or {}).get('total', 0))
                    return res
                rinshan = False

        # ============ 出牌（brain 决定） ============
        _hooked = False
        if pl['riichi']:
            idx, want_riichi = S.t2i(pl['hand'][-1]), False   # 立直后摸切
        else:
            idx, want_riichi = brains[pl['seat']].discard(pl, ctx_for(pl['seat']))
            _hooked = True

        if _hooked and on_decide is not None:
            try:
                on_decide(pl, P, {'turn_no': turn_no, 'live': len(live),
                                  'riichi_seats': riichi_seats(),
                                  'dealer': dealer,
                                  'round_wind': round_wind,
                                  'picked': idx})
            except Exception as _e:
                res.setdefault('probe_err', []).append(repr(_e))

        # 立直必须真听牌（brain 说立但没听 ⇒ 否决）
        if want_riichi and S.is_menzen(pl['melds']):
            c = S.counts_of(pl['hand'])
            if idx in range(34):
                c[idx] -= 1
            if S.shanten(c, len(pl['melds'])) != 0:
                want_riichi = False

        discarded = None
        pos = None
        for j, t2 in enumerate(pl['hand']):
            if S.t2i(t2) == idx:
                discarded = pl['hand'].pop(j)
                pos = j
                break
        if discarded is None:
            pos = len(pl['hand']) - 1
            discarded = pl['hand'].pop()
        tsug = (pos == len(pl['hand']))
        pl['discards'].append(discarded)
        pl['tsumogiri'].append(tsug)
        pl['ippatsu'] = False

        # ---- 立直生效 ----
        if want_riichi and not pl['riichi'] and S.is_menzen(pl['melds']):
            if S.shanten(S.counts_of(pl['hand']), len(pl['melds'])) == 0:
                pl['riichi'] = True
                pl['ippatsu'] = True
                pot += 1000
                st[pl['seat']]['riichi'] = True
                st[pl['seat']]['delta'] -= 1000
                record_tenpai(pl, turn_no)
        if st[pl['seat']]['tenpai_turn'] is None:
            record_tenpai(pl, turn_no)
        st[pl['seat']]['final_shanten'] = S.shanten(
            S.counts_of(pl['hand']), len(pl['melds']))
        st[pl['seat']]['melds'] = len(pl['melds'])

        # ============ 荣和 ============
        is_last_discard = (not live)
        ron = None
        for k in range(1, 4):
            other = SEATS[(SEATS.index(turn) + k) % 4]
            op = P[other]
            if op['furiten']:
                continue
            if S.shanten(S.counts_of(op['hand'] + [discarded]),
                         len(op['melds'])) != -1:
                continue
            w = S.check_win(YA, op, discarded, False, op['riichi'], round_wind,
                            seat_wind(other), other == dealer, dora_ind,
                            ura_ind, {'is_houtei': is_last_discard,
                                      'is_ippatsu': op['ippatsu']})
            if not w:
                continue
            ron = (other, w)
            break
        if ron:
            other, w = ron
            d = S.settle_ron(other, pl['seat'], w, pot, dealer)
            for s2 in SEATS:
                st[s2]['delta'] += d.get(s2, 0)
            take_win(P[other], w, 'ron', (w['score'] or {}).get('ron', 0))
            st[pl['seat']]['dealin'] = True
            st[pl['seat']]['dealin_pts'] = st[other]['pts']
            return res

        # ============ 碰 / 明杠 / 吃 ============
        # ★算法 brain 走主程序 `_meld_verdict`★；牌效 brain 仍走牌效启发式。
        #   这是用户"天梯要参照真实对局里的吃碰杠等做法一样"的落点 ——
        #   原来四家全走 `decide_pon/chi`，天梯是在一个用户从不使用的
        #   副露环境里测模型。
        claimer, ckind, cdata = None, None, None
        for k in range(1, 4):
            other = SEATS[(SEATS.index(turn) + k) % 4]
            op = P[other]
            if not cfg_melds[other] or op['riichi']:
                continue
            b = brains[other]
            if getattr(b, 'kind', '') == 'algo':
                k2, d2 = b.meld_decide(op, ctx_for(other), discarded, turn)
                if k2 == 'kan':
                    if kan_used < len(kan_pool):
                        claimer, ckind = other, 'daiminkan'
                        break
                elif k2 == 'pon':
                    claimer, ckind = other, 'pon'
                    break
            else:
                kk = S.decide_kan(op, discarded, round_wind)
                if kk and kk[0] == 'daiminkan' and kan_used < len(kan_pool):
                    claimer, ckind = other, 'daiminkan'
                    break
                if S.decide_pon(op, discarded, gctx(other)):
                    claimer, ckind = other, 'pon'
                    break
        if claimer is None:
            nxt = S.next_seat(turn)
            if cfg_melds[nxt] and not P[nxt]['riichi']:
                b = brains[nxt]
                if getattr(b, 'kind', '') == 'algo':
                    k2, d2 = b.meld_decide(P[nxt], ctx_for(nxt), discarded, turn)
                    if k2 == 'chi' and d2:
                        claimer, ckind, cdata = nxt, 'chi', d2
                else:
                    ci = S.decide_chi(P[nxt], discarded, gctx(nxt))
                    if ci:
                        claimer, ckind, cdata = nxt, 'chi', ci

        if claimer:
            op = P[claimer]
            if ckind == 'pon':
                ti = S.t2i(discarded)
                for _x in range(2):
                    for j, tt in enumerate(op['hand']):
                        if S.t2i(tt) == ti:
                            op['hand'].pop(j)
                            break
                op['melds'].append({'type': 'pon',
                                    'tiles': [discarded, discarded, discarded]})
                pl['discards'].pop()
                pl['tsumogiri'].pop()
            elif ckind == 'daiminkan':
                ti = S.t2i(discarded)
                for _x in range(3):
                    for j, tt in enumerate(op['hand']):
                        if S.t2i(tt) == ti:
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
                op['hand'].append(kan_pool[kan_used])
                kan_used += 1
                res['draws'] += 1
            elif ckind == 'chi':
                used = []
                for i in cdata:
                    for j, tt in enumerate(op['hand']):
                        if S.t2i(tt) == i:
                            used.append(op['hand'].pop(j))
                            break
                op['melds'].append({'type': 'chi',
                                    'tiles': used + [discarded]})
                pl['discards'].pop()
                pl['tsumogiri'].pop()
            st[op['seat']]['melds'] = len(op['melds'])
            turn = claimer
            pending_draw = False
            continue

        turn = S.next_seat(turn)
        pending_draw = True

    # ============ 流局 ============
    tenpai = [s for s in SEATS
              if S.shanten(S.counts_of(P[s]['hand']), len(P[s]['melds'])) == 0]
    d = S.settle_draw(tenpai, dealer)
    for s2 in SEATS:
        st[s2]['delta'] += d.get(s2, 0)
    res['result'] = 'draw'
    res['tenpai_seats'] = tenpai
    for s in tenpai:
        if st[s]['tenpai_turn'] is None:
            st[s]['tenpai'] = True
            st[s]['tenpai_turn'] = st[s]['turns']
    return res


# ══════════════════════════════════════════════════════════════
# 统计
# ══════════════════════════════════════════════════════════════
def summarize_seat(rows, seat):
    """按风位汇总。rows = [simulate_game 的返回值, ...]"""
    n = len(rows) or 1
    s = [r['seats'][seat] for r in rows]
    wins = [x for x in s if x['win']]
    nw = len(wins)
    pts = [x['pts'] for x in wins if x['pts']]
    out = {
        'n': len(rows),
        'win_rate': nw / n,
        'wins': nw,
        'tsumo': sum(1 for x in wins if x['way'] == 'tsumo'),
        'ron': sum(1 for x in wins if x['way'] == 'ron'),
        'avg_han': (sum(x['han'] for x in wins) / nw) if nw else 0.0,
        'avg_pts': (sum(pts) / len(pts)) if pts else 0.0,
        'max_pts': max(pts) if pts else 0,
        'ev': sum(x['delta'] for x in s) / n,
        'dealin_rate': sum(1 for x in s if x['dealin']) / n,
        'riichi_rate': sum(1 for x in s if x['riichi']) / n,
        'tenpai_rate': sum(1 for x in s if x['tenpai']) / n,
        'tenpai_waste': sum(1 for x in s if x['tenpai'] and not x['win']),
        'avg_melds': sum(x['melds'] for x in s) / n,
        # 「不要小番」的两个口径
        'small_win_rate': (sum(1 for x in wins if (x['pts'] or 0) < 5000) / nw)
        if nw else 0.0,
        'mangan_plus_rate': (sum(1 for x in wins if (x['pts'] or 0) >= 8000) / nw)
        if nw else 0.0,
        'big_share': (sum(1 for x in wins if (x['pts'] or 0) >= 8000) / n)
        if n else 0.0,
    }
    return out


def score_model(rows, seat):
    """天梯用的目标函数：EV 为主，但小番要罚。

    用户原话："赢的多还赢的番大"、"番还要不是 5000 以下的小番"。
    ⇒ EV 已经含了"多赢"和"赢大"，再加一条"小番率"惩罚项。
    """
    m = summarize_seat(rows, seat)
    penalty = 0.0
    if m['win_rate'] > 0:
        # 小番率每超 25% 一个点，按 40 点/局 扣（≈ 一手立直棒的量级）
        penalty = max(0.0, m['small_win_rate'] - 0.25) * 4000
    m['score'] = m['ev'] - penalty
    return m
