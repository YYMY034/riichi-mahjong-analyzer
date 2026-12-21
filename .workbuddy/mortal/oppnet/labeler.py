import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MORTAL = os.path.join(ROOT, '.workbuddy', 'mortal')
for p in (os.path.join(MORTAL, 'lab', 'arena'), os.path.join(MORTAL, 'vendored'), MORTAL, ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

from libriichi.state import PlayerState
import common as C
from mahjong_analyzer_complete import YakuAnalyzer, MahjongTile


DORA_NEXT = {}
for s in range(3):
    for v in range(9):
        DORA_NEXT[s * 9 + v] = s * 9 + ((v + 1) % 9)
for v in range(4):
    DORA_NEXT[27 + v] = 27 + ((v + 1) % 4)
for v in range(3):
    DORA_NEXT[31 + v] = 31 + ((v + 1) % 3)


def mj_tile(b):
    if b < 27:
        return MahjongTile('m' if b < 9 else 'p' if b < 18 else 's', b % 9 + 1)
    return MahjongTile('honor', b - 26)


def dora_count(actual_counts, indicators, red_count):
    n = 0
    for ind in indicators:
        target = DORA_NEXT.get(C.base_of_tile(ind), 0)
        n += actual_counts[target]
    return n + red_count


def opponent_value_and_legal(state, seat, oya, bakaze, riichi, dora_indicators, honba, waits, mask):
    waits = np.asarray(waits, dtype=bool) & np.asarray(mask, dtype=bool)
    if not waits.any():
        return waits, 0.0, 0.0
    furi = bool(state.at_furiten)
    if furi:
        return np.zeros(34, dtype=bool), 0.0, 0.0
    chis = [int(x) for x in state.chis]
    pons = [int(x) for x in state.pons]
    minkans = [int(x) for x in state.minkans]
    ankans = [int(x) for x in state.ankans]
    menzen = (len(chis) == 0 and len(pons) == 0 and len(minkans) == 0)
    base_counts = [int(x) for x in state.tehai]
    equiv = base_counts[:]
    actual = base_counts[:]
    melds = []
    for m in chis:
        vals = [m, m + 1, m + 2]
        for v in vals:
            equiv[v] += 1
            actual[v] += 1
        melds.append({'tiles': [mj_tile(v) for v in vals], 'type': 'chi', 'is_ankan': False})
    for p in pons:
        for _ in range(3):
            equiv[p] += 1
            actual[p] += 1
        melds.append({'tiles': [mj_tile(p)] * 3, 'type': 'pon', 'is_ankan': False})
    for k in minkans:
        for _ in range(3):
            equiv[k] += 1
        actual[k] += 4
        melds.append({'tiles': [mj_tile(k)] * 4, 'type': 'kan', 'is_ankan': False})
    for k in ankans:
        for _ in range(3):
            equiv[k] += 1
        actual[k] += 4
        melds.append({'tiles': [mj_tile(k)] * 4, 'type': 'kan', 'is_ankan': True})
    red_count = sum(1 for x in state.akas_in_hand if x)
    rw = C.WIND_NUM.get(bakaze, 1)
    sw = ((int(seat) - int(oya)) % 4) + 1
    is_dealer = int(seat) == int(oya)
    legal = np.zeros(34, dtype=bool)
    scores = []
    for t in range(34):
        if not waits[t]:
            continue
        eq = equiv[:]
        eq[t] += 1
        if sum(eq) != 14:
            continue
        tiles = []
        for b, c in enumerate(eq):
            if c > 0:
                tiles.extend([mj_tile(b)] * c)
        win_tile = mj_tile(t)
        try:
            detail = YakuAnalyzer.analyze_yaku_detail(
                tiles, winning_tile=win_tile, is_menzen=menzen,
                is_richi=bool(riichi), is_tsumo=False, round_wind=rw,
                seat_wind=sw, melds=melds, context={'is_dealer': is_dealer})
        except Exception:
            continue
        if not detail.get('is_win_form'):
            continue
        han = int(detail.get('total_han') or 0)
        yak = int(detail.get('yakuman') or 0)
        fu = detail.get('fu')
        if (han <= 0 and yak <= 0) or fu is None:
            continue
        ac = actual[:]
        ac[t] += 1
        dora_han = dora_count(ac, dora_indicators, red_count)
        total_han = han + (0 if yak > 0 else dora_han)
        sc = YakuAnalyzer.score(total_han, int(fu), is_dealer=is_dealer,
                                is_tsumo=False, yakuman=yak)
        ron = int(sc.get('ron') or 0)
        if ron <= 0:
            continue
        ron += int(honba) * 300
        legal[t] = True
        scores.append(ron)
    if not scores:
        return legal, 0.0, 0.0
    mean_score = float(sum(scores)) / len(scores)
    return legal, mean_score, math.log1p(mean_score / 1000.0)


def game_labels(events):
    states = [PlayerState(p) for p in range(4)]
    n = 0
    ev_idx = []
    y_wait = []
    y_ron = []
    y_tenpai = []
    y_hand = []
    y_val = []
    wait_mask = []
    opp_riichi = []
    opp_open = []
    opp_menzen = []
    opp_furiten = []
    cur_oya = 0
    cur_bakaze = 'E'
    cur_honba = 0
    riichi = [False] * 4
    dora_ind = []
    public = [0] * 34
    for i, ev in enumerate(events):
        t = ev.get('type')
        if t == 'start_kyoku':
            cur_oya = int(ev.get('oya', 0))
            cur_bakaze = ev.get('bakaze', 'E')
            cur_honba = int(ev.get('honba', 0))
            riichi = [False] * 4
            public = [0] * 34
            dora_ind = []
            dm = ev.get('dora_marker')
            if dm and dm in C.TID and C.TID[dm] < 37:
                b = C.base_of_tile(C.TID[dm])
                dora_ind.append(b)
                public[b] += 1
        elif t == 'dora':
            dm = ev.get('dora_marker')
            if dm and dm in C.TID and C.TID[dm] < 37:
                b = C.base_of_tile(C.TID[dm])
                dora_ind.append(b)
                public[b] += 1
        elif t == 'dahai':
            actor = int(ev.get('actor', -1))
            if 0 <= actor < 4 and states[actor].last_cans.can_discard:
                st_actor = states[actor]
                vis = list(public)
                for b, c in enumerate(st_actor.tehai):
                    vis[b] += int(c)
                mask = np.array([vis[b] < 4 for b in range(34)], dtype=bool)
                ww = []
                wr = []
                tp = []
                hh = []
                vv = []
                rr = []
                oo = []
                mm = []
                ff = []
                for rel in range(1, 4):
                    seat = (actor + rel) % 4
                    st = states[seat]
                    waits = np.array(st.waits, dtype=bool)
                    ten = int(int(st.shanten) == 0)
                    wmasked = waits & mask
                    if ten:
                        legal, score, val = opponent_value_and_legal(
                            st, seat, cur_oya, cur_bakaze, riichi[seat],
                            dora_ind, cur_honba, wmasked, mask)
                    else:
                        legal = np.zeros(34, dtype=bool)
                        score = 0.0
                        val = 0.0
                    ww.append(wmasked)
                    wr.append(legal)
                    tp.append(ten)
                    hh.append(np.clip(np.array(list(st.tehai), dtype=np.int16), 0, 3).astype(np.uint8))
                    vv.append(val)
                    rr.append(1 if riichi[seat] else 0)
                    oo.append(len(st.chis) + len(st.pons) + len(st.minkans))
                    mm.append(1 if (len(st.chis) == 0 and len(st.pons) == 0 and len(st.minkans) == 0) else 0)
                    ff.append(1 if st.at_furiten else 0)
                ev_idx.append(i)
                y_wait.append(np.stack(ww))
                y_ron.append(np.stack(wr))
                y_tenpai.append(np.array(tp, dtype=np.uint8))
                y_hand.append(np.stack(hh))
                y_val.append(np.array(vv, dtype=np.float32))
                wait_mask.append(mask.astype(np.uint8))
                opp_riichi.append(np.array(rr, dtype=np.uint8))
                opp_open.append(np.array(oo, dtype=np.uint8))
                opp_menzen.append(np.array(mm, dtype=np.uint8))
                opp_furiten.append(np.array(ff, dtype=np.uint8))
                n += 1
        js = json.dumps(ev, ensure_ascii=False)
        for st in states:
            st.update(js)
        if t == 'reach':
            riichi[int(ev.get('actor', -1))] = True
        elif t == 'dahai':
            p = ev.get('pai')
            if p in C.TID and C.TID[p] < 37:
                public[C.base_of_tile(C.TID[p])] += 1
        elif t in ('chi', 'pon', 'daiminkan'):
            for p in ev.get('consumed') or []:
                if p in C.TID and C.TID[p] < 37:
                    public[C.base_of_tile(C.TID[p])] += 1
        elif t == 'ankan':
            for p in ev.get('consumed') or []:
                if p in C.TID and C.TID[p] < 37:
                    public[C.base_of_tile(C.TID[p])] += 1
        elif t == 'kakan':
            p = ev.get('pai')
            if p in C.TID and C.TID[p] < 37:
                public[C.base_of_tile(C.TID[p])] += 1
    return {
        'n': n,
        'event_idx': np.asarray(ev_idx, dtype=np.int32),
        'y_wait': np.asarray(y_wait, dtype=np.uint8).reshape(n, 3, 34),
        'y_ron': np.asarray(y_ron, dtype=np.uint8).reshape(n, 3, 34),
        'y_tenpai': np.asarray(y_tenpai, dtype=np.uint8).reshape(n, 3),
        'y_hand': np.asarray(y_hand, dtype=np.uint8).reshape(n, 3, 34),
        'y_val': np.asarray(y_val, dtype=np.float32).reshape(n, 3),
        'wait_mask': np.asarray(wait_mask, dtype=np.uint8).reshape(n, 34),
        'opp_riichi': np.asarray(opp_riichi, dtype=np.uint8).reshape(n, 3),
        'opp_open': np.asarray(opp_open, dtype=np.uint8).reshape(n, 3),
        'opp_menzen': np.asarray(opp_menzen, dtype=np.uint8).reshape(n, 3),
        'opp_furiten': np.asarray(opp_furiten, dtype=np.uint8).reshape(n, 3),
    }
