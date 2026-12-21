import random

from search_core import (
    TILES, TID, AKA_OF, BASE_OF_AKA, counts_to_tiles, unseen_counts,
    opponent_hand_sizes, sample_world,
)

BASE_IDS = list(range(34))


def base_of(t):
    t = int(t)
    return BASE_OF_AKA.get(t, t)


def materialize(selected_base, pool_actual, rng):
    by_base = {}
    for tid in pool_actual:
        b = base_of(tid)
        by_base.setdefault(b, []).append(tid)
    need = {}
    for b in selected_base:
        need[b] = need.get(b, 0) + 1
    chosen = []
    for b, n in need.items():
        ids = by_base.get(b, [])
        if len(ids) < n:
            return None
        if n == 1:
            pick = [ids[rng.randrange(len(ids))]]
        else:
            pick = rng.sample(ids, n)
        chosen.extend(pick)
    return chosen


def remove_ids(pool_actual, chosen):
    out = list(pool_actual)
    for tid in chosen:
        out.remove(tid)
    return out


def river_sets(hist):
    rivers = [set() for _ in range(4)]
    for e in hist['events']:
        if e.get('type') == 'dahai':
            a = int(e['actor'])
            rivers[a].add(base_of(TID[e['pai']]))
    return rivers


def riichi_seats(hist):
    out = set()
    for e in hist['events']:
        if e.get('type') == 'reach':
            out.add(int(e['actor']))
    return out


def dora_tile_of_base(b):
    if b < 27:
        suit = b // 9
        num = b % 9
        return suit * 9 + (num + 1) % 9
    if 27 <= b <= 30:
        return 27 + (b - 27 + 1) % 4
    return 31 + (b - 31 + 1) % 3


def dora_base_set(hist):
    out = set()
    for t in hist.get('dora_tiles') or []:
        out.add(dora_tile_of_base(base_of(t)))
    return out


def sample_weights(hist):
    rivers = river_sets(hist)
    doras = dora_base_set(hist)
    ws = []
    for p in range(4):
        w = {}
        for b in BASE_IDS:
            v = 1.0
            if b in rivers[p]:
                v *= 0.45
            if b in doras:
                v *= 1.25
            w[b] = v
        ws.append(w)
    return ws


def weighted_hand(pool_actual, n, weights, rng):
    by_base = {}
    for tid in pool_actual:
        by_base.setdefault(base_of(tid), []).append(tid)
    counts = {b: len(v) for b, v in by_base.items()}
    chosen = []
    for _ in range(n):
        keys = [b for b, c in counts.items() if c > 0]
        if not keys:
            return None
        tot = 0.0
        ws = []
        for b in keys:
            w = counts[b] * weights.get(b, 1.0)
            ws.append(w)
            tot += w
        r = rng.random() * tot
        acc = 0.0
        pick_b = keys[-1]
        for b, w in zip(keys, ws):
            acc += w
            if r <= acc:
                pick_b = b
                break
        ids = by_base[pick_b]
        idx = rng.randrange(len(ids))
        tid = ids.pop(idx)
        chosen.append(tid)
        counts[pick_b] -= 1
    return chosen


def sample_tenpai_hand(pool_actual, rng, river):
    by_base = {}
    for tid in pool_actual:
        by_base.setdefault(base_of(tid), []).append(tid)
    base_counts = {b: len(v) for b, v in by_base.items()}
    seqs = []
    for suit in range(3):
        o = suit * 9
        for i in range(7):
            seqs.append((o + i, o + i + 1, o + i + 2))
    for _attempt in range(120):
        rem = dict(base_counts)
        pairs = [b for b in BASE_IDS if rem.get(b, 0) >= 2]
        if not pairs:
            continue
        pair = pairs[rng.randrange(len(pairs))]
        rem[pair] -= 2
        groups = []
        ok = True
        for _ in range(4):
            cand = []
            for seq in seqs:
                if rem.get(seq[0], 0) > 0 and rem.get(seq[1], 0) > 0 and rem.get(seq[2], 0) > 0:
                    cand.append(('s', seq))
            for b in BASE_IDS:
                if rem.get(b, 0) >= 3:
                    cand.append(('t', (b, b, b)))
            if not cand:
                ok = False
                break
            kind, grp = cand[rng.randrange(len(cand))]
            for b in grp:
                rem[b] -= 1
            groups.append(grp)
        if not ok:
            continue
        tiles = [pair, pair]
        for grp in groups:
            tiles.extend(grp)
        rem_counts = {}
        for b in tiles:
            rem_counts[b] = rem_counts.get(b, 0) + 1
        wait_options = []
        for b in rem_counts:
            if b not in river:
                wait_options.append(b)
        if not wait_options:
            wait_options = list(rem_counts)
        wait = wait_options[rng.randrange(len(wait_options))]
        rem_counts[wait] -= 1
        selected = []
        for b, n in rem_counts.items():
            selected.extend([b] * n)
        chosen = materialize(selected, pool_actual, rng)
        if chosen is not None and len(chosen) == 13:
            return chosen
    return None


def sample_world_constrained(hist, our_hand_ids, rng):
    uc = unseen_counts(hist, our_hand_ids)
    pool = counts_to_tiles(uc)
    sizes = opponent_hand_sizes(hist)
    riichi = riichi_seats(hist)
    weights = sample_weights(hist)
    rivers = river_sets(hist)
    hands = {}
    riichi_first = [p for p in sorted(sizes) if p in riichi]
    others = [p for p in sorted(sizes) if p not in riichi]
    for p in riichi_first + others:
        n = sizes[p]
        chosen = None
        if p in riichi and n == 13:
            chosen = sample_tenpai_hand(pool, rng, rivers[p])
        if chosen is None:
            chosen = weighted_hand(pool, n, weights[p], rng)
        if chosen is None:
            rng.shuffle(pool)
            chosen = pool[:n]
        hands[p] = chosen
        pool = remove_ids(pool, chosen)
    hands[int(hist['our_seat'])] = list(our_hand_ids)
    return {'hands': hands, 'wall': pool}
