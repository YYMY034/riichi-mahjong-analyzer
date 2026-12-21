import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np

import base as B
import rollout_b as RB
import search_core as SC
import shanten as S
from neural_sampler import NeuralSampler
from actions import action_to_event, event_json


class EngineB:
    engine_type = 'mjai-log'

    def __init__(self, rt, grp, alpha, K=24, H=4, tau1=0.35, tau2=0.60, ten_thr=0.65, ptq=1.0,
                 sharp=1.0, name='engine_b', stats_out=None, force=False, max_plies=14, record=False):
        self.rt = rt
        self.grp = grp
        self.alpha = float(alpha)
        self.K = int(K)
        self.H = int(H)
        self.tau1 = float(tau1)
        self.tau2 = float(tau2)
        self.ten_thr = float(ten_thr)
        self.ptq = float(ptq)
        self.sharp = float(sharp)
        self.name = name
        self.force = bool(force)
        self.max_plies = int(max_plies)
        self.record = bool(record)
        self.player_ids = None
        self.rng = random.Random(20261219)
        self.stats_out = stats_out or os.path.join(B.CACHE, 'engine_b_stats.json')
        self.stats = {'decisions': 0, 'two_cand': 0, 'gated': 0, 'changed': 0, 'errors': 0,
                      'fallbacks': 0, 'played': 0, 'search_ms': [], 'record_n': 0,
                      'config': {'alpha': self.alpha, 'K': self.K, 'H': self.H, 'tau1': self.tau1,
                                 'tau2': self.tau2, 'ten_thr': self.ten_thr, 'ptq': self.ptq,
                                 'sharp': self.sharp, 'force': self.force, 'max_plies': self.max_plies},
                      'sh_hist': [0] * 6, 'gap_hist': [0] * 12, 'flag_n': 0, 'reach_cand': 0,
                      'comp': {}}
        self.records = []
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
        s = {k: v for k, v in self.stats.items() if k != 'search_ms'}
        arr = np.asarray(self.stats['search_ms'], dtype=np.float64)
        if arr.size:
            s['search_ms_n'] = int(arr.size)
            s['search_ms_p50'] = float(np.percentile(arr, 50))
            s['search_ms_p90'] = float(np.percentile(arr, 90))
            s['search_ms_p99'] = float(np.percentile(arr, 99))
            s['search_ms_max'] = float(arr.max())
            s['search_ms_mean'] = float(arr.mean())
        try:
            B.dump_json(s, self.stats_out)
        except Exception:
            pass

    def gate_info(self, st, qr, m, ten, ri):
        qm = np.where(m, qr, -1e30)
        order = [int(j) for j in np.argsort(-qm) if m[j]]
        cands = [j for j in order if j <= 37][:2]
        info = {'cands': cands, 'gate': False, 'gap': None, 'sh': None, 'flag': False}
        if len(cands) < 2:
            return info
        cnt = [int(x) for x in st.tehai]
        nm = len(st.chis) + len(st.pons) + len(st.minkans) + len(st.ankans)
        sh = int(S.shanten(cnt, nm))
        gap = float(qm[cands[0]] - qm[cands[1]])
        flag = bool(ri or float(np.max(ten)) >= self.ten_thr)
        info['sh'] = sh
        info['gap'] = gap
        info['flag'] = flag
        info['gate'] = bool(sh <= 1 and (gap < self.tau1 or (flag and gap < self.tau2)))
        return info

    def run_search(self, raw, actor, st, qr, cands, pr):
        events = json.loads(raw)
        hist = SC.parse_public_history(events, actor)
        our_hand = SC.state_hand_ids(st)
        sampler = NeuralSampler(hist, our_hand, {'wait': pr['wait'], 'tenpai': pr['tenpai'],
                                                 'hand_exp': pr['hand_exp']}, actor, sharp=self.sharp)
        t0 = time.perf_counter()
        vals, stt = RB.search(self.rt, self.grp, events, actor, st, qr, cands, sampler, our_hand,
                              self.K, self.H, self.rng, ptq=self.ptq, max_plies=self.max_plies)
        ms = (time.perf_counter() - t0) * 1000.0
        stt['search_ms'] = ms
        qp = [self.ptq * float(qr[c]) for c in cands]
        vv = [float(vals[c]) for c in cands]
        sc = [(1.0 - self.alpha) * qp[j] + self.alpha * vv[j] for j in range(len(cands))]
        chosen = cands[int(np.argmax(sc))]
        return {'cands': cands, 'q_pt': qp, 'v': vv, 'score': sc, 'chosen': int(chosen),
                'changed': bool(chosen != cands[0]), 'stats': stt}

    def react_batch(self, game_states):
        t_start = time.perf_counter()
        obs, masks, meta = [], [], []
        for gs in game_states:
            st = gs.state
            o, m = st.encode_obs(4, False)
            obs.append(o)
            masks.append(m)
            meta.append((gs, st, int(st.player_id), gs.events_json))
        q, h = self.rt.graph.q_np(obs, masks, want_h=True)
        cats = [B.opponent_cats(json.loads(x[3]), x[2]) for x in meta]
        pr = self.rt.opp.probs(self.rt.opp(h), cats)
        plans = [None] * len(meta)
        for i, (gs, st, actor, raw) in enumerate(meta):
            m = np.asarray(masks[i], dtype=bool)
            qr = np.asarray(q[i], dtype=np.float64)
            if not m.any():
                continue
            ten = np.asarray(pr['tenpai'][i], dtype=np.float64)
            ri = any(c == 0 for c in cats[i])
            gi = self.gate_info(st, qr, m, ten, ri)
            if gi['cands'] is not None and len(gi['cands']) == 2:
                self.stats['two_cand'] += 1
            if len(gi['cands']) == 2 and (gi['gate'] or self.force):
                try:
                    plan = self.run_search(raw, actor, st, qr, gi['cands'],
                                           {'wait': pr['wait'][i], 'tenpai': ten, 'hand_exp': pr['hand_exp'][i]})
                    plan['gap'] = gi['gap']
                    plan['sh'] = gi['sh']
                    plan['flag'] = gi['flag']
                    plan['gate'] = gi['gate']
                    plans[i] = plan
                    self.stats['gated'] += 1
                    self.stats['search_ms'].append(plan['stats']['search_ms'])
                    self.stats['sh_hist'][min(5, max(0, gi['sh']))] += 1
                    self.stats['gap_hist'][min(11, int(gi['gap'] * 20))] += 1
                    self.stats['flag_n'] += int(gi['flag'])
                    self.stats['reach_cand'] += int(37 in gi['cands'])
                    comp = self.stats['comp']
                    for c, d in plan['stats']['comp'].items():
                        cur = comp.setdefault(c, {})
                        for k, v in d.items():
                            cur[k] = cur.get(k, 0) + v
                    if self.record:
                        self.records.append(plan)
                        self.stats['record_n'] += 1
                except Exception:
                    self.stats['errors'] += 1
        out = []
        for i, (gs, st, actor, raw) in enumerate(meta):
            qr = np.asarray(q[i], dtype=np.float64)
            m = np.asarray(masks[i], dtype=bool)
            order = [j for j in range(46) if m[j]]
            self.stats['decisions'] += 1
            if not order:
                out.append('{"type":"none"}')
                continue
            order.sort(key=lambda j: -qr[j])
            act = int(order[0])
            d = plans[i]
            if d is not None and d['changed']:
                act = int(d['chosen'])
                self.stats['changed'] += 1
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
        if time.time() - self._last_dump > 120:
            self._last_dump = time.time()
            self.dump_stats()
        return out
