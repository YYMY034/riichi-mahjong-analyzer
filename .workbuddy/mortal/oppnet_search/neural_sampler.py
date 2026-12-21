import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np

import base as B
from actions import action_to_event
import search_core as SC
import sampler as SP
from scoring import KyokuInfo

SEQS = [(s * 9 + i, s * 9 + i + 1, s * 9 + i + 2) for s in range(3) for i in range(7)]
TENPAI_THR = 0.70
MIN_W = 0.02


def base_of(t):
    return SP.base_of(t)


def pool_counts(pool):
    c = {}
    for t in pool:
        b = base_of(t)
        c[b] = c.get(b, 0) + 1
    return c


class NeuralSampler:
    def __init__(self, hist, our_hand_ids, probs, me, grp=None, sharp=1.0):
        self.hist = hist
        self.our = list(our_hand_ids)
        self.me = int(me)
        self.sharp = float(sharp)
        self.uc = SC.unseen_counts(hist, our_hand_ids)
        self.sizes = SC.opponent_hand_sizes(hist)
        self.seats = [(self.me + r) % 4 for r in (1, 2, 3)]
        info = KyokuInfo()
        for i, e in enumerate(hist['events']):
            info.update(e, i)
        self.safe = info.safe_sets()
        self.wait = {}
        self.ten = {}
        self.hexp = {}
        self.riichi = {}
        for k, p in enumerate(self.seats):
            self.wait[p] = np.maximum(np.asarray(probs['wait'][k], dtype=np.float64), 0.0)
            self.ten[p] = float(probs['tenpai'][k])
            he = np.maximum(np.asarray(probs['hand_exp'][k], dtype=np.float64), 1e-3)
            self.hexp[p] = he / he.sum()
            self.riichi[p] = bool(info.riichi_decl[p])
        self.order = sorted(self.seats, key=lambda p: (0 if self.riichi[p] else 1, -self.ten[p]))
        self.grp = grp

    def __call__(self, hist, our_hand_ids, rng):
        nr = np.random.RandomState(rng.getrandbits(32))
        pool = SC.counts_to_tiles(self.uc)
        hands = {}
        for p in self.order:
            n = self.sizes[p]
            hand = None
            if (self.riichi[p] or self.ten[p] >= TENPAI_THR) and n % 3 == 1:
                hand = self.sample_tenpai(pool, p, n, nr, rng)
            if hand is None:
                hand = self.sample_weighted(pool, p, n, nr)
            hands[p] = hand
            pool = SP.remove_ids(pool, hand)
        hands[self.me] = list(self.our)
        wall = pool[:]
        rng.shuffle(wall)
        return {'hands': hands, 'wall': wall}

    def sample_weighted(self, pool, p, n, nr):
        if n <= 0:
            return []
        if len(pool) < n:
            return None
        w = np.asarray([max(MIN_W / 34.0, self.hexp[p][base_of(t)]) for t in pool], dtype=np.float64)
        w = w / w.sum()
        idx = nr.choice(len(pool), size=n, replace=False, p=w)
        return [pool[int(i)] for i in idx]

    def sample_tenpai(self, pool, p, n, nr, rng):
        cnt = pool_counts(pool)
        allowed = np.asarray([b not in self.safe[p] and cnt.get(b, 0) >= 1 for b in range(34)], dtype=bool)
        pr = np.clip(self.wait[p], 1e-6, 1.0 - 1e-6)
        wd = np.where(allowed, (pr / (1.0 - pr)) ** self.sharp, 0.0)
        tot = wd.sum()
        if tot <= 1e-9:
            return None
        wd = wd / tot
        nm = self.hist['melds'][p]
        need_melds = 4 - nm
        for _ in range(30):
            w = int(nr.choice(34, p=wd))
            pats = []
            if cnt.get(w, 0) >= 3:
                pats.append((w, w, w))
            if cnt.get(w, 0) >= 2:
                pats.append((w, w))
            if w < 27:
                k = w % 9
                if k >= 2:
                    pats.append((w - 2, w - 1, w))
                if 1 <= k <= 7:
                    pats.append((w - 1, w, w + 1))
                if k <= 6:
                    pats.append((w, w + 1, w + 2))
            rng.shuffle(pats)
            for pat in pats:
                rem = dict(cnt)
                ok = True
                for b in pat:
                    rem[b] = rem.get(b, 0) - 1
                    if rem[b] < 0:
                        ok = False
                if not ok:
                    continue
                is_pair = len(pat) == 2
                groups = [pat]
                need_g = need_melds - 1
                if is_pair:
                    need_g = need_melds
                good = True
                for _g in range(need_g):
                    cand = []
                    for seq in SEQS:
                        if rem.get(seq[0], 0) > 0 and rem.get(seq[1], 0) > 0 and rem.get(seq[2], 0) > 0:
                            cand.append(seq)
                    for b in range(34):
                        if rem.get(b, 0) >= 3:
                            cand.append((b, b, b))
                    if not cand:
                        good = False
                        break
                    ws = np.asarray([np.prod([self.hexp[p][b] for b in c]) for c in cand])
                    ws = ws / ws.sum()
                    g = cand[int(nr.choice(len(cand), p=ws))]
                    groups.append(g)
                    for b in g:
                        rem[b] -= 1
                if not good:
                    continue
                if not is_pair:
                    prs = [b for b in range(34) if rem.get(b, 0) >= 2]
                    if not prs:
                        continue
                    ws = np.asarray([self.hexp[p][b] for b in prs])
                    ws = ws / ws.sum()
                    b = prs[int(nr.choice(len(prs), p=ws))]
                    groups.append((b, b))
                    rem[b] -= 2
                sel = []
                for g in groups:
                    sel.extend(g)
                sel = list(sel)
                sel.remove(w)
                if len(sel) != n:
                    continue
                chosen = SP.materialize(sel, pool, rng)
                if chosen is not None and len(chosen) == n:
                    return chosen
        return None


def fallback_world(hist, our_hand_ids, rng):
    return SP.sample_world_constrained(hist, our_hand_ids, rng)
