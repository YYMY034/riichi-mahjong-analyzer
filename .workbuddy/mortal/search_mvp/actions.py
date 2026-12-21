import json
from search_core import TILES, TID, AKA_OF

SUITS = ('m', 'p', 's')


def tile_next(t):
    s = TILES[int(t)]
    return TID[str(int(s[0]) + 1) + s[1]]


def tile_prev(t):
    s = TILES[int(t)]
    return TID[str(int(s[0]) - 1) + s[1]]


def tile_akaize(t):
    s = TILES[int(t)]
    return TID[s + 'r'] if s in ('5m', '5p', '5s') else int(t)


def tile_deaka(t):
    s = TILES[int(t)]
    return TID[s[:2]] if s.endswith('r') else int(t)


def action_to_event(state, action, actor):
    cans = state.last_cans
    akas = state.akas_in_hand
    if 0 <= action <= 36:
        pai = TILES[action]
        tsumo = state.last_self_tsumo()
        return {'type': 'dahai', 'actor': int(actor), 'pai': pai,
                'tsumogiri': bool(tsumo is not None and tsumo == pai)}
    if action == 37:
        return {'type': 'reach', 'actor': int(actor)}
    if action in (38, 39, 40):
        pai = state.last_kawa_tile()
        pid = TID[pai]
        if action == 38:
            first = tile_next(pid)
            can_ak = pai in ('3m', '3p', '3s', '4m', '4p', '4s') and \
                akas[SUITS.index(pai[1])]
            cons = [tile_akaize(first), tile_akaize(tile_next(first))] if can_ak \
                else [first, tile_next(first)]
        elif action == 39:
            can_ak = pai in ('4m', '4p', '4s', '6m', '6p', '6s') and \
                akas[SUITS.index(pai[1])]
            cons = [tile_akaize(tile_prev(pid)), tile_akaize(tile_next(pid))] if can_ak \
                else [tile_prev(pid), tile_next(pid)]
        else:
            last = tile_prev(pid)
            can_ak = pai in ('6m', '6p', '6s', '7m', '7p', '7s') and \
                akas[SUITS.index(pai[1])]
            cons = [tile_akaize(tile_prev(last)), tile_akaize(last)] if can_ak \
                else [tile_prev(last), last]
        return {'type': 'chi', 'actor': int(actor), 'target': int(cans.target_actor),
                'pai': pai, 'consumed': [TILES[x] for x in cons]}
    if action == 41:
        pai = state.last_kawa_tile()
        pid = TID[pai]
        can_ak = pai in ('5m', '5p', '5s') and akas[SUITS.index(pai[1])]
        if can_ak:
            cons = [tile_akaize(pid), tile_deaka(pid)]
        else:
            cons = [tile_deaka(pid), tile_deaka(pid)]
        return {'type': 'pon', 'actor': int(actor), 'target': int(cans.target_actor),
                'pai': pai, 'consumed': [TILES[x] for x in cons]}
    if action == 42:
        if cans.can_daiminkan:
            pai = state.last_kawa_tile()
            pid = TID[pai]
            cons = [tile_deaka(pid)] * 3 if pai in ('5mr', '5pr', '5sr') \
                else [tile_akaize(pid), pid, pid]
            return {'type': 'daiminkan', 'actor': int(actor),
                    'target': int(cans.target_actor), 'pai': pai,
                    'consumed': [TILES[x] for x in cons]}
        if cans.can_ankan:
            tile = state.ankan_candidates()[0]
            pid = TID[tile]
            cons = [tile_akaize(pid), pid, pid, pid]
            return {'type': 'ankan', 'actor': int(actor),
                    'consumed': [TILES[x] for x in cons]}
        tile = state.kakan_candidates()[0]
        pid = TID[tile]
        pai_s = TILES[pid]
        if pai_s in ('5m', '5p', '5s') and akas[SUITS.index(pai_s[1])]:
            pai = TILES[tile_akaize(pid)]
            cons = [tile_deaka(pid)] * 3
        else:
            pai = pai_s
            cons = [tile_akaize(pid), tile_deaka(pid), tile_deaka(pid)]
        return {'type': 'kakan', 'actor': int(actor), 'pai': pai,
                'consumed': [TILES[x] for x in cons]}
    if action == 43:
        return {'type': 'hora', 'actor': int(actor), 'target': int(cans.target_actor)}
    if action == 44:
        return {'type': 'ryukyoku'}
    return {'type': 'none'}


def event_json(ev):
    return json.dumps(ev, ensure_ascii=False)
