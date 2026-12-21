import json
import random

TILES = [
    '1m', '2m', '3m', '4m', '5m', '6m', '7m', '8m', '9m',
    '1p', '2p', '3p', '4p', '5p', '6p', '7p', '8p', '9p',
    '1s', '2s', '3s', '4s', '5s', '6s', '7s', '8s', '9s',
    'E', 'S', 'W', 'N', 'P', 'F', 'C',
    '5mr', '5pr', '5sr',
    '?',
]
TID = {s: i for i, s in enumerate(TILES)}
AKA_OF = {4: 34, 13: 35, 22: 36}
BASE_OF_AKA = {34: 4, 35: 13, 36: 22}


def full_counts():
    c = [4] * 34
    for b in (4, 13, 22):
        c[b] = 3
    c.extend([1, 1, 1])
    c.append(0)
    return c


def state_hand_ids(state):
    th = state.tehai
    akas = state.akas_in_hand
    out = []
    for b in range(34):
        n = int(th[b])
        if b in AKA_OF:
            suit = {4: 0, 13: 1, 22: 2}[b]
            if akas[suit] and n > 0:
                out.append(AKA_OF[b])
                n -= 1
        if n > 0:
            out.extend([b] * n)
    return out


def tiles_to_counts(tiles):
    c = [0] * 38
    for t in tiles:
        c[int(t)] += 1
    return c


def counts_to_tiles(c):
    out = []
    for i, n in enumerate(c):
        if n > 0:
            out.extend([i] * int(n))
    return out


def parse_public_history(events, our_seat):
    start_idx = None
    for i, e in enumerate(events):
        if e.get('type') == 'start_kyoku':
            start_idx = i
    if start_idx is None:
        raise ValueError('missing start_kyoku')
    evs = events[start_idx:]
    pub = []
    for e in evs:
        d = {k: v for k, v in e.items() if k != 'meta'}
        t = d.get('type')
        if t == 'start_kyoku':
            d.pop('tehais', None)
            d['our_seat'] = int(our_seat)
        elif t == 'tsumo':
            d.pop('pai', None)
        elif t == 'hora':
            d.pop('ura_markers', None)
        pub.append(d)
    removed = [[] for _ in range(4)]
    draws = [[] for _ in range(4)]
    melds = [0] * 4
    dora_tiles = []
    for i, e in enumerate(pub):
        t = e.get('type')
        if t == 'start_kyoku':
            dm = e.get('dora_marker')
            if dm:
                dora_tiles.append(TID[dm])
        elif t == 'dora':
            dm = e.get('dora_marker')
            if dm:
                dora_tiles.append(TID[dm])
        elif t == 'tsumo':
            draws[int(e['actor'])].append(i)
        elif t == 'dahai':
            removed[int(e['actor'])].append((i, TID[e['pai']]))
        elif t in ('chi', 'pon', 'daiminkan'):
            a = int(e['actor'])
            for tile in e.get('consumed') or []:
                removed[a].append((i, TID[tile]))
            melds[a] += 1
        elif t == 'ankan':
            a = int(e['actor'])
            for tile in e.get('consumed') or []:
                removed[a].append((i, TID[tile]))
            melds[a] += 1
        elif t == 'kakan':
            a = int(e['actor'])
            removed[a].append((i, TID[e['pai']]))
    return {
        'events': pub,
        'removed': removed,
        'draws': draws,
        'melds': melds,
        'dora_tiles': dora_tiles,
        'our_seat': int(our_seat),
    }


def opponent_hand_sizes(hist):
    actor = hist['our_seat']
    sizes = {}
    for p in range(4):
        if p == actor:
            continue
        sizes[p] = 13 - 3 * hist['melds'][p]
    return sizes


def unseen_counts(hist, our_hand_ids):
    c = full_counts()
    for t in our_hand_ids:
        c[int(t)] -= 1
    for p in range(4):
        for _, t in hist['removed'][p]:
            c[t] -= 1
    for t in hist['dora_tiles']:
        c[t] -= 1
    if any(x < 0 for x in c):
        raise ValueError('negative unseen counts')
    return c


def sample_world(hist, our_hand_ids, rng, constrained=None, weights=None):
    uc = unseen_counts(hist, our_hand_ids)
    pool = counts_to_tiles(uc)
    sizes = opponent_hand_sizes(hist)
    opp_hands = {}
    if constrained is None:
        rng.shuffle(pool)
        pos = 0
        for p in sorted(sizes):
            n = sizes[p]
            opp_hands[p] = pool[pos:pos + n]
            pos += n
        wall = pool[pos:]
    else:
        opp_hands, wall = constrained(hist, our_hand_ids, uc, sizes, rng, weights)
    hands = {int(hist['our_seat']): list(our_hand_ids)}
    hands.update(opp_hands)
    return {'hands': hands, 'wall': wall}


def assign_history_tiles(hist, current_hands):
    pub = hist['events']
    n_ev = len(pub)
    assigned_initial = {}
    assigned_draws = {}
    for p in range(4):
        removed = sorted(hist['removed'][p], key=lambda x: x[0])
        draw_idxs = list(hist['draws'][p])
        fixed_draws = {}
        used_draw_idxs = set()
        used_removed_idxs = set()
        for e_i, e in enumerate(pub):
            if e.get('type') != 'dahai' or int(e.get('actor', -1)) != p:
                continue
            if not e.get('tsumogiri'):
                continue
            prev = [di for di in draw_idxs if di < e_i and di not in used_draw_idxs]
            if not prev:
                continue
            di = prev[-1]
            rem_candidates = [r for r in removed if r[0] == e_i and r[0] not in used_removed_idxs]
            if not rem_candidates:
                continue
            fixed_draws[di] = rem_candidates[0][1]
            used_draw_idxs.add(di)
            used_removed_idxs.add(rem_candidates[0][0])
        copies = []
        for idx, tile in removed:
            if idx in used_removed_idxs:
                continue
            copies.append((idx, tile))
        for tile in current_hands[p]:
            copies.append((n_ev + 1, tile))
        copies.sort(key=lambda x: x[0])
        slots = [(-1, None) for _ in range(13)]
        for idx in draw_idxs:
            if idx in used_draw_idxs:
                continue
            slots.append((idx, idx))
        slots.sort(key=lambda x: x[0])
        if len(copies) != len(slots):
            raise ValueError('slot mismatch p=%d copies=%d slots=%d' % (p, len(copies), len(slots)))
        init = []
        draws = dict(fixed_draws)
        for (slot_t, ev_idx), (rem_t, tile) in zip(slots, copies):
            if slot_t > rem_t:
                raise ValueError('infeasible tile assignment p=%d slot=%d rem=%d' % (p, slot_t, rem_t))
            if ev_idx is None:
                init.append(tile)
            else:
                draws[ev_idx] = tile
        assigned_initial[p] = init
        assigned_draws[p] = draws
    return assigned_initial, assigned_draws

def make_replay_events(hist, assigned_initial, assigned_draws):
    out = []
    for i, e in enumerate(hist['events']):
        d = dict(e)
        t = d.get('type')
        if t == 'start_kyoku':
            d.pop('our_seat', None)
            d['tehais'] = [[TILES[x] for x in assigned_initial[p]] for p in range(4)]
            d['dora_marker'] = TILES[d['dora_marker']] if isinstance(d['dora_marker'], int) else d['dora_marker']
        elif t == 'tsumo':
            d['pai'] = TILES[assigned_draws[int(d['actor'])][i]]
        out.append(d)
    return out


def build_replayed_states(hist, current_hands, player_state_cls):
    ai, ad = assign_history_tiles(hist, current_hands)
    rev = make_replay_events(hist, ai, ad)
    states = [player_state_cls(p) for p in range(4)]
    for e in rev:
        s = json.dumps(e, ensure_ascii=False)
        for st in states:
            st.update(s)
    return states, rev
