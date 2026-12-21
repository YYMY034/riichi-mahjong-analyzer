import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
import torch

import base as B
from scoring import KyokuInfo
from actions import action_to_event, event_json


def tile_of_action(a, reach_tile):
    if a is None or a > 37:
        return None
    if a <= 33:
        return int(a)
    if a <= 36:
        return int(B.BASE_OF_AKA[a])
    if reach_tile is None or reach_tile < 0:
        return None
    return int(reach_tile)


def risk_vector(wait, ten, score, riichi, safe):
    ten = np.asarray(ten, dtype=np.float64)
    cond = np.asarray(wait, dtype=np.float64) / np.clip(ten, 0.05, 1.0)[:, None]
    p_eff = np.where(np.asarray(riichi) > 0, 1.0, ten)
    r = (p_eff[:, None] * cond * np.asarray(score, dtype=np.float64)[:, None]) * \
        (1.0 - np.asarray(safe, dtype=np.float64))
    return r.sum(axis=0)


def pre_check(q, mask, tau):
    q = np.asarray(q, dtype=np.float64)
    m = np.asarray(mask, dtype=bool)
    qm = np.where(m, q, -1e30)
    legal = [int(j) for j in np.argsort(-qm) if m[j]]
    if len(legal) < 2:
        return False
    a1, a2 = legal[0], legal[1]
    if a1 > 37 or a2 > 37:
        return False
    return bool(q[a1] - q[a2] < tau)


def apply_rule(q, mask, risk, reach_tile, tau, beta):
    q = np.asarray(q, dtype=np.float64)
    m = np.asarray(mask, dtype=bool)
    qm = np.where(m, q, -1e30)
    legal = [int(j) for j in np.argsort(-qm) if m[j]]
    if len(legal) < 2:
        return None
    a1, a2 = legal[0], legal[1]
    if a1 > 37 or a2 > 37:
        return None
    t1 = tile_of_action(a1, reach_tile)
    t2 = tile_of_action(a2, reach_tile)
    if t1 is None or t2 is None:
        return None
    gap = float(q[a1] - q[a2])
    if not gap < tau:
        return None
    s1 = q[a1] - beta * float(risk[t1])
    s2 = q[a2] - beta * float(risk[t2])
    return {'top1': a1, 'top2': a2, 'gap': gap, 'changed': bool(s2 > s1),
            'chosen': a2 if s2 > s1 else a1,
            'risk1': float(risk[t1]), 'risk2': float(risk[t2])}


def public_info(events_json):
    evs = json.loads(events_json)
    info = KyokuInfo()
    for i, e in enumerate(evs):
        info.update(e, i)
    return evs, info


class RouteAEngine:
    engine_type = 'mjai-log'

    def __init__(self, rt, tau, beta, name='route_a', stats_out=None, enabled=True):
        self.rt = rt
        self.tau = float(tau)
        self.beta = float(beta)
        self.name = name
        self.enabled = bool(enabled)
        self.player_ids = None
        self.stats_out = stats_out or os.path.join(B.CACHE, 'engine_a_stats.json')
        self.stats = {'decisions': 0, 'eligible': 0, 'triggered': 0, 'changed': 0,
                      'errors': 0, 'fallbacks': 0, 'played': 0, 'states': 0,
                      'config': {'tau': self.tau, 'beta': self.beta},
                      'gap_hist': [0] * 12, 'risk1_sum': 0.0, 'risk2_sum': 0.0,
                      'risk1_n': 0, 'risk2_pos': 0, 'risk2_sum': 0.0, 'batch_ms': []}
        self._last_dump = 0.0

    def set_player_ids(self, player_ids):
        self.player_ids = list(player_ids)

    def start_game(self, game_idx):
        pass

    def end_kyoku(self, game_idx):
        pass

    def end_game(self, game_idx, scores):
        self.stats['played'] += 1

    def dump_stats(self):
        s = dict(self.stats)
        arr = np.asarray(s['batch_ms'], dtype=np.float64)
        s['batch_ms_n'] = int(arr.size)
        if arr.size:
            s['batch_ms_p50'] = float(np.percentile(arr, 50))
            s['batch_ms_p90'] = float(np.percentile(arr, 90))
        s['batch_ms'] = s['batch_ms'][-2000:]
        try:
            B.dump_json(s, self.stats_out)
        except Exception:
            pass

    def react_batch(self, game_states):
        t_start = time.perf_counter()
        obs, masks, meta = [], [], []
        for gs in game_states:
            st = gs.state
            actor = int(st.player_id)
            o, m = st.encode_obs(4, False)
            obs.append(o)
            masks.append(m)
            meta.append((gs, st, actor, gs.events_json))
        q, h = self.rt.graph.q_np(obs, masks, want_h=True)
        plans = [None] * len(meta)
        need = []
        for i in range(len(meta)):
            m = np.asarray(masks[i], dtype=bool)
            if m.sum() < 2:
                continue
            if pre_check(q[i], masks[i], self.tau):
                need.append(i)
        if need:
            try:
                hh = h.index_select(0, torch.as_tensor(need, device=self.rt.device))
                cal = self.rt.opp(hh)
                cats = []
                infos = []
                for i in need:
                    evs, info = public_info(meta[i][3])
                    infos.append(info)
                    cats.append(B.opponent_cats(evs, meta[i][2]))
                pr = self.rt.opp.probs(cal, cats)
                for k, i in enumerate(need):
                    me = meta[i][2]
                    seats = [(me + r) % 4 for r in (1, 2, 3)]
                    ss = infos[k].safe_sets()
                    safe = np.asarray([[1.0 if b in ss[p] else 0.0 for b in range(34)] for p in seats])
                    risk = risk_vector(pr['wait'][k], pr['tenpai'][k], pr['score'][k],
                                       [1 if infos[k].riichi_decl[p] else 0 for p in seats], safe)
                    plans[i] = apply_rule(q[i], masks[i], risk, -1, self.tau, self.beta)
            except Exception:
                self.stats['errors'] += 1
        out = []
        for i, (gs, st, actor, raw) in enumerate(meta):
            q_row = np.asarray(q[i], dtype=np.float64)
            m = np.asarray(masks[i], dtype=bool)
            legal = [j for j in range(46) if m[j]]
            self.stats['states'] += 1
            if not legal:
                out.append('{"type":"none"}')
                continue
            order = sorted(legal, key=lambda j: -q_row[j])
            act = int(order[0])
            d = plans[i]
            if self.enabled and d is not None:
                act = int(d['chosen'])
            ev = action_to_event(st, act, actor)
            ej = event_json(ev)
            try:
                st.validate_reaction(ej)
            except Exception:
                for j in order:
                    if j == act:
                        continue
                    try:
                        ev2 = action_to_event(st, j, actor)
                        ej2 = event_json(ev2)
                        st.validate_reaction(ej2)
                        ev, ej, act = ev2, ej2, j
                        self.stats['fallbacks'] += 1
                        break
                    except Exception:
                        continue
            out.append(ej)
            self.stats['decisions'] += 1
            if d is not None:
                self.stats['eligible'] += 1
                self.stats['triggered'] += 1
                self.stats['changed'] += int(d['changed'] and act == d['top2'])
                self.stats['risk1_sum'] += d['risk1']
                self.stats['risk1_n'] += 1
                self.stats['risk2_sum'] += d['risk2']
                self.stats['risk2_pos'] += int(d['risk2'] > 0.0)
                self.stats['gap_hist'][min(11, int(d['gap'] * 20))] += 1
        self.stats['batch_ms'].append((time.perf_counter() - t_start) * 1000.0)
        if time.time() - self._last_dump > 120:
            self._last_dump = time.time()
            self.dump_stats()
        return out
