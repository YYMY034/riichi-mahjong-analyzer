# -*- coding: utf-8 -*-
"""MathBrain —— 纯数学玩家：每一手 = argmax_弃牌 EV。

决策模型（公式见 math_ev 的编号注释）：
  EV(discard i) = P_win(i) * E_WIN − P_deal(i) * E_LOSS
  · P_win：向听 + 活进张 + 牌山剩的逐巡 DP（#2/#5）
  · P_deal：对全部立直家的现物/筋/字牌模型（#12 的分子）
  · 攻守判断不设独立阈值：#8 的"攻守抉择"被吸收进 argmax——
    退向听保安全的牌 EV 自然下降，安全牌 EV 自然上升，谁大听谁的（#7/#25）
  · 立直：#9 增量 EV > 0 且胜率过线 ⇒ 立
  · 副露：v1 不副露（纯门清），保证理论对照干净；meld_decide 返回空

kind='algo' + meld_decide=(None,None)：让模拟器不启用"路人爱碰"启发式，
四家环境里 MathBrain 就是纯门清数学打法。
"""
import bb_sim2 as S
import math_ev as M


class MathBrain(object):
    kind = 'algo'

    def __init__(self, name, melds=False, **kw):
        self.name = name
        self.melds = False          # 纯门清
        self.n_decide = 0
        self.n_fallback = 0
        self.last = None

    # 副露 v2（最简数学版）：
    #   碰：向听 -1 且（役牌字牌 或 断幺九近路：幺九字 ≤2 张）
    #   吃：向听 -1 且 断幺九近路（吃后幺九字 ≤2 张）
    #   杠：不杠（杠的期望与守备复杂，v2 跳过）
    def meld_decide(self, pl, ctx, tile, source_seat):
        try:
            nm = len(pl['melds'])
            c = S.counts_of(pl['hand'])
            ti = S.t2i(tile)
            suit, v = S.KINDS[ti]
            before = S.shanten(c, nm)
            if c[ti] < 1:
                return None, None
            # 役牌判定：三元(5/6/7) 或 场风/自风
            rw = int(ctx.get('round_wind') or 1)
            my_wind = self._my_wind(pl, ctx)
            honor_yaku = (suit == 'honor' and
                          (v >= 5 or v == rw or v == my_wind))
            # 断幺九近路：幺九+字 <= 2 张（含副露后的暗手口径）
            yao = sum(c[i] for i in range(34)
                      if S.KINDS[i][0] == 'honor' or S.KINDS[i][1] in (1, 9))
            allsimples_ok = yao <= 2
            # 碰
            if c[ti] >= 2:
                c2 = list(c); c2[ti] -= 2
                if S.shanten(c2, nm + 1) == before - 1 and (honor_yaku or allsimples_ok):
                    return 'pon', None
            # 吃：三种顺子组合（前2/夹1/后2），同花色内
            if suit != 'honor' and 0 <= ti < 27:
                combos = [(ti - 2, ti - 1), (ti - 1, ti + 1), (ti + 1, ti + 2)]
                for use in combos:
                    if any(not (0 <= u < 27 and u // 9 == ti // 9)
                           for u in use):
                        continue
                    if any(c[u] < 1 for u in use):
                        continue
                    c2 = list(c)
                    for u in use:
                        c2[u] -= 1
                    if S.shanten(c2, nm + 1) == before - 1 and allsimples_ok:
                        return 'chi', list(use)
        except Exception:
            return None, None
        return None, None

    @staticmethod
    def _my_wind(pl, ctx):
        """自风（1=东..4=北）：按 dealer 与座位轮转。"""
        SEATS = ['east', 'south', 'west', 'north']
        try:
            di = SEATS.index(ctx.get('dealer'))
            mi = SEATS.index(pl['seat'])
            return ((mi - di) % 4) + 1
        except Exception:
            return 0

    def discard(self, pl, ctx):
        self.n_decide += 1
        hand = pl['hand']
        nm = len(pl['melds'])
        c14 = S.counts_of(hand)
        if sum(c14) % 3 == 1:      # 14/11/8... 张（摸牌后）
            pass
        P = ctx['P']
        seats = list(P.keys())
        # 已见牌 = 自己手牌 + 全场河 + 全场副露 + 宝牌指示
        seen = list(c14)
        rivers_full = []
        for s in seats:
            rv = S.counts_of(P[s]['discards'])
            rivers_full.append(rv)
            seen = [a + b for a, b in zip(seen, rv)]
            seen = [a + b for a, b in zip(seen, S.counts_of(S.meld_tiles(P[s]['melds'])))]
        dora_ind = S.counts_of(ctx.get('dora_ind') or [])
        seen = [a + b for a, b in zip(seen, dora_ind)]
        dora_idx = set(i for i in range(34) if dora_ind[i])
        own_river = S.counts_of(pl['discards'])
        # 立直家的河（P_deal 用）
        my = pl['seat']
        riichi = [s for s in ctx.get('riichi_seats') or () if s != my]
        rivers_riichi = [S.counts_of(P[s]['discards']) for s in riichi]
        # v3：副露 ≥2 的对手（无立直也能荣和）
        open_rivers = [S.counts_of(P[s]['discards']) for s in seats
                       if s != my and s not in riichi
                       and len(P[s]['melds']) >= 2]
        # 牌山估算：70 − 全场河里张数（近似；相对排序为准）
        wall = max(4, 70 - sum(sum(S.counts_of(P[s]['discards'])) for s in seats))
        turns = max(1, wall // 4)
        # #7/#8/#25：牌效档内 argmax EV（同档 uke 可比），
        # 退向听只在"危险度差距 >=3.3 倍"时才有资格参与（显式攻守判据）。
        # 跨向听档的 pwin 不可比（进张是路径并集不能逐级沿用），
        # 所以不做跨档 EV 混排——这是 v2 模型的核心纪律。
        rows = []
        for i in range(34):
            if c14[i] == 0:
                continue
            r = M.ev_discard(i, c14, nm, seen, rivers_riichi, wall, turns,
                             dora_idx, own_river=own_river,
                             open_rivers=open_rivers)
            rows.append((i, r))
        if not rows:
            self.n_fallback += 1
            return S.eff_discard_index(hand, pl['melds']), False
        min_sh = min(r['sh'] for _, r in rows)
        base = [(i, r) for i, r in rows if r['sh'] == min_sh]
        idx, r = max(base, key=lambda x: (x[1]['ev'], x[1]['uke']))
        if riichi:
            alts = [(i, r2) for i, r2 in rows
                    if r2['sh'] <= min_sh + 1
                    and r2['pdeal'] <= r['pdeal'] * 0.30 + 1e-9]
            if alts:
                i2, r2 = max(alts, key=lambda x: (x[1]['ev'], x[1]['uke']))
                if r2['ev'] > r['ev']:
                    idx, r = i2, r2
        self.last = r
        # #9 立直：门清听牌、非振听、EV 增量 >0
        want_riichi = False
        if nm == 0 and r['sh'] == 0:
            c13 = list(c14)
            c13[idx] -= 1
            waits = M.wait_map(c13, 0, seen)
            own = S.counts_of(pl['discards'])
            furi = M.is_furiten(list(waits.keys()), own)
            want_riichi = M.should_riichi(
                r['pwin'], r['uke'], True, True, furi)
        return idx, want_riichi
