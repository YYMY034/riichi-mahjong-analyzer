import json
import os
import sys
import time
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MORTAL = os.path.join(ROOT, '.workbuddy', 'mortal')
sys.path.insert(0, os.path.join(MORTAL, 'lab', 'arena'))
sys.path.insert(0, os.path.join(MORTAL, 'vendored'))
sys.path.insert(0, MORTAL)

import numpy as np
import torch
from libriichi.arena import TwoVsTwo
from model import Brain, DQN
from engine import MortalEngine

TILES = [
    '1m', '2m', '3m', '4m', '5m', '6m', '7m', '8m', '9m',
    '1p', '2p', '3p', '4p', '5p', '6p', '7p', '8p', '9p',
    '1s', '2s', '3s', '4s', '5s', '6s', '7s', '8s', '9s',
    'E', 'S', 'W', 'N', 'P', 'F', 'C',
    '5mr', '5pr', '5sr',
    '?',
]
TID = {s: i for i, s in enumerate(TILES)}
SUITS = ('m', 'p', 's')


def tile_str(t):
    return TILES[int(t)]


def tile_next(t):
    s = TILES[t]
    n = int(s[0])
    return TID[str(n + 1) + s[1]]


def tile_prev(t):
    s = TILES[t]
    n = int(s[0])
    return TID[str(n - 1) + s[1]]


def tile_akaize(t):
    s = TILES[t]
    if s in ('5m', '5p', '5s'):
        return TID[s + 'r']
    return t


def tile_deaka(t):
    s = TILES[t]
    if s.endswith('r'):
        return TID[s[:2]]
    return t


def load_s42(device, name):
    path = os.path.join(MORTAL, 'weights', 's42-inference.pth')
    st = torch.load(path, map_location='cpu', weights_only=True)
    cfg = st.get('config') or {}
    ctl = cfg.get('control') or {}
    rs = cfg.get('resnet') or {}
    ver = int(ctl.get('version', 4))
    blocks = int(rs.get('num_blocks', 40))
    ch = int(rs.get('conv_channels', 192))
    brain = Brain(version=ver, num_blocks=blocks, conv_channels=ch)
    dqn = DQN(version=ver)
    brain.load_state_dict(st['mortal'])
    dqn.load_state_dict(st['current_dqn'])
    return MortalEngine(brain, dqn, is_oracle=False, version=ver, device=device,
                        enable_amp=True, enable_quick_eval=True,
                        enable_rule_based_agari_guard=True, name=name)


class ProbeEngine:
    engine_type = 'mjai-log'

    def __init__(self, device, name):
        self.name = name
        self.device = device
        self.model = load_s42(device, name + '_inner')
        self.player_ids = None
        self.stats = []
        self.hidden_leak = 0
        self.decisions = 0
        self.rounds = {}

    def set_player_ids(self, player_ids):
        self.player_ids = list(player_ids)

    def start_game(self, game_idx):
        pass

    def end_kyoku(self, game_idx):
        pass

    def end_game(self, game_idx, scores):
        pass

    def check_leak(self, events, actor):
        for e in events:
            t = e.get('type')
            if t == 'start_kyoku':
                th = e.get('tehais') or []
                if len(th) != 4:
                    self.hidden_leak += 1
                for s, tiles in enumerate(th):
                    if s != actor and tiles:
                        if any(str(x) not in ('?', '') for x in tiles):
                            self.hidden_leak += 1
            elif t == 'tsumo':
                if int(e.get('actor', -1)) != actor and str(e.get('pai', '?')) not in ('?', ''):
                    self.hidden_leak += 1

    def action_to_event(self, state, action, actor):
        cans = state.last_cans
        akas = state.akas_in_hand
        if 0 <= action <= 36:
            pai = tile_str(action)
            tsumo = state.last_self_tsumo()
            return {'type': 'dahai', 'actor': actor, 'pai': pai,
                    'tsumogiri': bool(tsumo is not None and tsumo == pai)}
        if action == 37:
            return {'type': 'reach', 'actor': actor}
        if action in (38, 39, 40):
            pai = state.last_kawa_tile()
            pid = TID[pai]
            if action == 38:
                first = tile_next(pid)
                ak = TID[pai[0] + 'm'] if False else None
                suit = pai[1]
                base = TID['3' + suit]
                can_ak = pai in ('3m', '3p', '3s', '4m', '4p', '4s') and \
                    akas[SUITS.index(suit)]
                consumed = [tile_str(tile_akaize(first)), tile_str(tile_akaize(tile_next(first)))] \
                    if can_ak else [tile_str(first), tile_str(tile_next(first))]
            elif action == 39:
                can_ak = pai in ('4m', '4p', '4s', '6m', '6p', '6s') and \
                    akas[SUITS.index(pai[1])]
                consumed = [tile_str(tile_akaize(tile_prev(pid))),
                            tile_str(tile_akaize(tile_next(pid)))] if can_ak else \
                    [tile_str(tile_prev(pid)), tile_str(tile_next(pid))]
            else:
                last = tile_prev(pid)
                can_ak = pai in ('6m', '6p', '6s', '7m', '7p', '7s') and \
                    akas[SUITS.index(pai[1])]
                consumed = [tile_str(tile_akaize(tile_prev(last))),
                            tile_str(tile_akaize(last))] if can_ak else \
                    [tile_str(tile_prev(last)), tile_str(last)]
            return {'type': 'chi', 'actor': actor, 'target': int(cans.target_actor),
                    'pai': pai, 'consumed': consumed}
        if action == 41:
            pai = state.last_kawa_tile()
            pid = TID[pai]
            can_ak = pai in ('5m', '5p', '5s') and akas[SUITS.index(pai[1])]
            consumed = [tile_str(tile_akaize(pid)), pai] if can_ak else [pai, pai]
            return {'type': 'pon', 'actor': actor, 'target': int(cans.target_actor),
                    'pai': pai, 'consumed': consumed}
        if action == 42:
            if cans.can_daiminkan:
                pai = state.last_kawa_tile()
                pid = TID[pai]
                if pai in ('5mr', '5pr', '5sr'):
                    cons = [tile_str(tile_deaka(pid))] * 3
                else:
                    cons = [tile_str(tile_akaize(pid)), pai, pai]
                return {'type': 'daiminkan', 'actor': actor,
                        'target': int(cans.target_actor), 'pai': pai, 'consumed': cons}
            if cans.can_ankan:
                tile = state.ankan_candidates()[0]
                pid = TID[tile]
                return {'type': 'ankan', 'actor': actor,
                        'consumed': [tile_str(tile_akaize(pid)), tile, tile, tile]}
            tile = state.kakan_candidates()[0]
            pid = TID[tile]
            pai = tile_str(pid)
            if pai in ('5m', '5p', '5s') and akas[SUITS.index(pai[1])]:
                pai = tile_str(tile_akaize(pid))
                cons = [tile] * 3
            else:
                cons = [tile_str(tile_akaize(pid)), tile, tile]
            return {'type': 'kakan', 'actor': actor, 'pai': pai, 'consumed': cons}
        if action == 43:
            return {'type': 'hora', 'actor': actor, 'target': int(cans.target_actor)}
        if action == 44:
            return {'type': 'ryukyoku'}
        return {'type': 'none'}

    def react_batch(self, game_states):
        t0 = time.perf_counter()
        obs = []
        masks = []
        meta = []
        for gs in game_states:
            st = gs.state
            actor = st.player_id
            events = json.loads(gs.events_json)
            self.check_leak(events, actor)
            o, m = st.encode_obs(4, False)
            obs.append(o)
            masks.append(m)
            meta.append((gs, st, actor, events))
        ta = time.perf_counter()
        actions, qs, ms, _ = self.model.react_batch(obs, masks, None)
        tb = time.perf_counter()
        res = []
        for i, (gs, st, actor, events) in enumerate(meta):
            q = np.asarray(qs[i], dtype=np.float32)
            m = np.asarray(masks[i], dtype=bool)
            qm = np.where(m, q, -1e30)
            act = int(np.argmax(qm))
            if not m[act]:
                act = 45
            legal = sorted(int(x) for x in np.flatnonzero(m))
            top = [float(q[j]) for j in sorted(legal, key=lambda j: -q[j])[:2]]
            gap = (top[0] - top[1]) if len(top) > 1 else None
            ev = self.action_to_event(st, act, actor)
            res.append(json.dumps(ev, ensure_ascii=False))
            self.decisions += 1
            self.stats.append({
                'dt': tb - t0,
                'enc': ta - t0,
                'fwd': tb - ta,
                'gap': gap,
                'action': act,
                'events': len(events),
                'riichi': bool(st.last_cans.can_riichi),
                'agari': bool(st.last_cans.can_agari),
            })
        return res


def main():
    device = torch.device('cuda')
    tstart = time.time()
    probe = ProbeEngine(device, 'probe')
    champ = load_s42(device, 'champ')
    tmp = tempfile.mkdtemp(prefix='stage0_')
    arena = TwoVsTwo(disable_progress_bar=True, log_dir=tmp, length=4)
    t0 = time.time()
    arena.py_vs_py(probe, champ, (130000, 424242), 1)
    elapsed = time.time() - t0
    print('games_elapsed', round(elapsed, 3))
    print('decisions', probe.decisions, 'leak', probe.hidden_leak)
    if probe.stats:
        dts = np.array([s['dt'] for s in probe.stats]) * 1000
        encs = np.array([s['enc'] for s in probe.stats]) * 1000
        fwds = np.array([s['fwd'] for s in probe.stats]) * 1000
        gaps = [s['gap'] for s in probe.stats if s['gap'] is not None]
        crit = sum(1 for g in gaps if g < 0.35)
        print('dt_ms mean/p50/p90/p99/max', [round(float(x), 2) for x in
              (dts.mean(), np.percentile(dts, 50), np.percentile(dts, 90), np.percentile(dts, 99), dts.max())])
        print('enc_ms mean/p50/p90/max', [round(float(x), 2) for x in
              (encs.mean(), np.percentile(encs, 50), np.percentile(encs, 90), encs.max())])
        print('fwd_ms mean/p50/p90/max', [round(float(x), 2) for x in
              (fwds.mean(), np.percentile(fwds, 50), np.percentile(fwds, 90), fwds.max())])
        print('gaps n', len(gaps), 'crit_lt_0.35', crit, 'gap_p10', round(float(np.percentile(gaps, 10)), 4))
    logs = [f for f in os.listdir(tmp) if f.endswith('.json.gz')]
    print('logs', logs[:3])
    if logs:
        import gzip
        with gzip.open(os.path.join(tmp, logs[0]), 'rt', encoding='utf-8') as f:
            first = f.readline()
            second = f.readline()
        print('log first', first[:240])
        print('log second', second[:300])
    print('total_sec', round(time.time() - tstart, 2))


if __name__ == '__main__':
    main()
