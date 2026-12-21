import atexit
import glob
import json
import os
import random
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MORTAL = os.path.join(ROOT, '.workbuddy', 'mortal')
if os.path.join(MORTAL, 'lab', 'arena') not in sys.path:
    sys.path.insert(0, os.path.join(MORTAL, 'lab', 'arena'))
if os.path.join(MORTAL, 'vendored') not in sys.path:
    sys.path.insert(0, os.path.join(MORTAL, 'vendored'))
if MORTAL not in sys.path:
    sys.path.insert(0, MORTAL)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
import torch
from model import Brain, DQN
from engine import MortalEngine

import actions
import rollout as RO
import sampler as SP
import search_core as SC


def load_s42(device, name='s42'):
    path = os.path.join(MORTAL, 'weights', 's42-inference.pth')
    st = torch.load(path, map_location='cpu', weights_only=True)
    brain = Brain(version=4, num_blocks=40, conv_channels=192)
    dqn = DQN(version=4)
    brain.load_state_dict(st['mortal'])
    dqn.load_state_dict(st['current_dqn'])
    return MortalEngine(brain, dqn, is_oracle=False, version=4, device=device,
                        enable_amp=True, enable_quick_eval=True,
                        enable_rule_based_agari_guard=True, name=name)


def env_int(k, d):
    try:
        return int(os.environ.get(k, d))
    except Exception:
        return int(d)


def env_float(k, d):
    try:
        return float(os.environ.get(k, d))
    except Exception:
        return float(d)


class SearchMortalEngine:
    engine_type = 'mjai-log'

    def __init__(self, device=None, name='search_s42', enabled=True,
                 M=None, K=None, H=None, alpha=None, qgap=None, qgap_ri=None,
                 shanten_gate=None, shanten_max=None,
                 count_only=False, sampler='constrained', rng_seed=20261218,
                 stats_out=None, s42=None):
        self.name = name
        self.device = device or torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        self.model = s42 if s42 is not None else load_s42(self.device, name + '_s42')
        self.enabled = bool(enabled)
        self.M = env_int('ZSMJ_SEARCH_M', 2) if M is None else int(M)
        self.K = env_int('ZSMJ_SEARCH_K', 32) if K is None else int(K)
        self.H = env_int('ZSMJ_SEARCH_H', 4) if H is None else int(H)
        self.alpha = env_float('ZSMJ_SEARCH_ALPHA', 0.5) if alpha is None else float(alpha)
        self.qgap = env_float('ZSMJ_SEARCH_QGAP', 0.35) if qgap is None else float(qgap)
        self.qgap_ri = env_float('ZSMJ_SEARCH_QGAP_RI', 0.60) if qgap_ri is None else float(qgap_ri)
        self.shanten_gate = (os.environ.get('ZSMJ_SEARCH_SHANTEN_GATE', '1') != '0') if shanten_gate is None else bool(shanten_gate)
        self.shanten_max = env_int('ZSMJ_SEARCH_SHANTEN_MAX', 1) if shanten_max is None else int(shanten_max)
        self.count_only = bool(count_only) or os.environ.get('ZSMJ_SEARCH_COUNT_ONLY', '0') == '1'
        self.sampler_name = sampler
        self.rng = random.Random(rng_seed)
        self.player_ids = None
        self.stats_out = stats_out or os.environ.get('ZSMJ_SEARCH_STATS') or os.path.join(HERE, 'engine_stats.json')
        self.stats = {
            'decisions': 0,
            'normal': 0,
            'triggered': 0,
            'changed': 0,
            'errors': 0,
            'count_only': self.count_only,
            'enabled': self.enabled,
            'config': {'M': self.M, 'K': self.K, 'H': self.H, 'alpha': self.alpha,
                       'qgap': self.qgap, 'qgap_ri': self.qgap_ri,
                       'shanten_gate': self.shanten_gate, 'shanten_max': self.shanten_max,
                       'sampler': self.sampler_name},
            'normal_ms': [],
            'trigger_ms': [],
            'gap_triggered': [],
            'trigger_meta': [],
            'rollout_stats': [],
            'played': 0,
        }
        self._last_dump = 0
        atexit.register(self.dump_stats)

    def set_player_ids(self, player_ids):
        self.player_ids = list(player_ids)

    def start_game(self, game_idx):
        pass

    def end_kyoku(self, game_idx):
        pass

    def end_game(self, game_idx, scores):
        self.stats['played'] += 1
        if self.stats['played'] % 50 == 0:
            self.dump_stats()

    def dump_stats(self):
        s = dict(self.stats)
        n = len(s['normal_ms'])
        t = len(s['trigger_ms'])
        s['normal_ms_n'] = n
        s['trigger_ms_n'] = t
        if n:
            arr = np.asarray(s['normal_ms'], dtype=np.float64)
            s['normal_ms_p50'] = float(np.percentile(arr, 50))
            s['normal_ms_p90'] = float(np.percentile(arr, 90))
            s['normal_ms_p95'] = float(np.percentile(arr, 95))
            s['normal_ms_p99'] = float(np.percentile(arr, 99))
            s['normal_ms_max'] = float(arr.max())
        if t:
            arr = np.asarray(s['trigger_ms'], dtype=np.float64)
            s['trigger_ms_p50'] = float(np.percentile(arr, 50))
            s['trigger_ms_p90'] = float(np.percentile(arr, 90))
            s['trigger_ms_p95'] = float(np.percentile(arr, 95))
            s['trigger_ms_p99'] = float(np.percentile(arr, 99))
            s['trigger_ms_max'] = float(arr.max())
        s['normal_ms'] = s['normal_ms'][-2000:]
        s['trigger_ms'] = s['trigger_ms'][-2000:]
        s['rollout_stats'] = s['rollout_stats'][-200:]
        s['gap_triggered'] = s['gap_triggered'][-2000:]
        s['trigger_meta'] = s['trigger_meta'][-2000:]
        tmp = self.stats_out + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(s, f, ensure_ascii=False)
            os.replace(tmp, self.stats_out)
        except Exception:
            pass

    def opp_riichi_public(self, events, actor):
        for e in events:
            if e.get('type') == 'reach':
                try:
                    if int(e.get('actor', -1)) != actor:
                        return True
                except Exception:
                    continue
        return False

    def react_batch(self, game_states):
        t_start = time.perf_counter()
        obs = []
        masks = []
        metas = []
        for gs in game_states:
            st = gs.state
            actor = int(st.player_id)
            raw_json = gs.events_json
            o, m = st.encode_obs(4, False)
            obs.append(o)
            masks.append(m)
            metas.append((gs, st, actor, raw_json))
        qs, _ = RO.model_q_batch(self.model, obs, masks)
        t_batch = time.perf_counter()
        out = []
        for i, (gs, st, actor, raw_json) in enumerate(metas):
            events = None
            t0 = time.perf_counter()
            q = np.asarray(qs[i], dtype=np.float32)
            mask = np.asarray(masks[i], dtype=bool)
            legal = [j for j in range(46) if bool(mask[j])]
            if not legal:
                ev = {'type': 'none'}
                out.append(actions.event_json(ev))
                continue
            order = sorted(legal, key=lambda j: -q[j])
            greedy = int(order[0])
            gap = float(q[order[0]] - q[order[1]]) if len(order) >= 2 else None
            cans = st.last_cans
            act = greedy
            triggered = False
            if self.enabled and self.M >= 2 and cans.can_discard and greedy <= 37 and gap is not None:
                cands = [j for j in order if j <= 37][:self.M]
                opp_ri = False
                if len(cands) >= 2 and gap < self.qgap_ri:
                    if '"reach"' in raw_json:
                        events = json.loads(raw_json)
                        opp_ri = self.opp_riichi_public(events, actor)
                is_close = False
                if len(cands) >= 2:
                    if opp_ri and gap < self.qgap_ri:
                        is_close = True
                    elif gap < self.qgap and (not self.shanten_gate or int(st.shanten) <= self.shanten_max):
                        is_close = True
                if is_close:
                    if True:
                        triggered = True
                        if self.count_only:
                            chosen = greedy
                        else:
                            try:
                                if events is None:
                                    events = json.loads(raw_json)
                                hist = SC.parse_public_history(events, actor)
                                qmap = {j: float(q[j]) for j in legal}
                                sampler_fn = SP.sample_world_constrained if self.sampler_name == 'constrained' else None
                                best, rstats = RO.rollout_search(
                                    self.model, hist, st, qmap, cands, self.rng,
                                    K=self.K, H=self.H, alpha=self.alpha,
                                    sampler=sampler_fn,
                                    fast_opponents=(os.environ.get('ZSMJ_SEARCH_FAST_OPP', '1') != '0'))
                                chosen = int(best)
                                self.stats['rollout_stats'].append({
                                    'total_ms': rstats['total_ms'],
                                    'rollout_ms': rstats['rollout_ms'],
                                    'leaf_ms': rstats['leaf_ms'],
                                    'sample_ms': rstats['sample_ms'],
                                    'replay_ms': rstats['replay_ms'],
                                    'batches': rstats['batches'],
                                    'states': rstats['states'],
                                    'vals': {str(k): v for k, v in rstats['vals'].items()},
                                    'blended': {str(k): v for k, v in rstats['blended'].items()},
                                    'gap': gap, 'greedy': greedy, 'chosen': chosen,
                                    'cands': cands,
                                })
                                if chosen != greedy:
                                    act = chosen
                                    self.stats['changed'] += 1
                            except Exception:
                                self.stats['errors'] += 1
                                act = greedy
                        self.stats['triggered'] += 1
                        self.stats['trigger_ms'].append((time.perf_counter() - t0) * 1000.0)
                        self.stats['gap_triggered'].append(gap)
                        self.stats['trigger_meta'].append({
                            'gap': gap, 'shanten': int(st.shanten),
                            'riichi_self': bool(st.last_cans.can_riichi),
                            'opp_riichi': bool(self.opp_riichi_public(events, actor)) if events is not None else ('"reach"' in raw_json),
                            'legal': len(legal), 'greedy': greedy,
                        })
            if act == 42 and st.last_cans.can_ankan and len(st.ankan_candidates()) + len(st.kakan_candidates()) > 1:
                pass
            ev = actions.action_to_event(st, act, actor)
            ej = actions.event_json(ev)
            try:
                st.validate_reaction(ej)
            except Exception:
                for j in order:
                    if j == act:
                        continue
                    try:
                        ev2 = actions.action_to_event(st, j, actor)
                        ej2 = actions.event_json(ev2)
                        st.validate_reaction(ej2)
                        ev = ev2
                        ej = ej2
                        act = j
                        self.stats['reaction_fallbacks'] = self.stats.get('reaction_fallbacks', 0) + 1
                        break
                    except Exception:
                        continue
            out.append(ej)
            self.stats['decisions'] += 1
            if not triggered:
                self.stats['normal_ms'].append((time.perf_counter() - t0) * 1000.0)
                self.stats['normal'] += 1
            if self.stats['decisions'] % 5000 == 0:
                self.dump_stats()
        total_ms = (time.perf_counter() - t_start) * 1000.0
        self.stats.setdefault('batch_ms', []).append(total_ms)
        if len(self.stats.get('batch_ms', [])) > 2000:
            self.stats['batch_ms'] = self.stats['batch_ms'][-2000:]
        return out


class CountEngine(SearchMortalEngine):
    def __init__(self, **kw):
        kw['count_only'] = True
        super().__init__(**kw)
