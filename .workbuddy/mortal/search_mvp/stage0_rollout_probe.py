import gzip
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MORTAL = os.path.join(ROOT, '.workbuddy', 'mortal')
sys.path.insert(0, os.path.join(MORTAL, 'lab', 'arena'))
sys.path.insert(0, os.path.join(MORTAL, 'vendored'))
sys.path.insert(0, MORTAL)
sys.path.insert(0, HERE)

import numpy as np
import torch
from libriichi.state import PlayerState
from model import Brain, DQN
from engine import MortalEngine

import search_core as SC
import rollout as RO


def load_s42(device):
    path = os.path.join(MORTAL, 'weights', 's42-inference.pth')
    st = torch.load(path, map_location='cpu', weights_only=True)
    brain = Brain(version=4, num_blocks=40, conv_channels=192)
    dqn = DQN(version=4)
    brain.load_state_dict(st['mortal'])
    dqn.load_state_dict(st['current_dqn'])
    return MortalEngine(brain, dqn, is_oracle=False, version=4, device=device,
                        enable_amp=True, enable_quick_eval=True,
                        enable_rule_based_agari_guard=True, name='s42')


def read_log(path):
    evs = []
    with open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                evs.append(json.loads(line))
    return evs


def replay_raw(seg):
    states = [PlayerState(s) for s in range(4)]
    for e in seg:
        js = json.dumps({k: v for k, v in e.items() if k != 'meta'}, ensure_ascii=False)
        for st in states:
            st.update(js)
    return states


def find_critical(model, evs):
    starts = [i for i, e in enumerate(evs) if e.get('type') == 'start_kyoku']
    for ki, st_i in enumerate(starts[:2]):
        en = starts[ki + 1] if ki + 1 < len(starts) else len(evs)
        seg = evs[st_i:en]
        for cut in range(3, len(seg)):
            sub = seg[:cut]
            if sub[-1].get('type') not in ('tsumo', 'dahai'):
                continue
            states = replay_raw(sub)
            for seat in range(4):
                st = states[seat]
                cans = st.last_cans
                if not (cans.can_discard and st.player_id == seat):
                    continue
                if not st.last_cans.can_discard:
                    continue
                o, m = st.encode_obs(4, False)
                _, qs, ms, _ = model.react_batch([o], [m], None)
                q = np.asarray(qs[0], dtype=np.float32)
                mask = np.asarray(m, dtype=bool)
                legal = [i for i in range(46) if mask[i]]
                if len(legal) < 2:
                    continue
                order = sorted(legal, key=lambda i: -q[i])
                gap = float(q[order[0]] - q[order[1]])
                if gap < 0.35 and order[0] <= 37 and order[1] <= 37:
                    return sub, st, q, mask, legal, seat, gap
    return None


def main():
    device = torch.device('cuda')
    model = load_s42(device)
    path = os.path.join(ROOT, 'logs', 'paipu', 'mjai', '251024-d8d3e4b3-01b0-49d1-9a50-523e5d2e6f25.mjson')
    if not os.path.isfile(path):
        import glob
        paths = sorted(glob.glob(os.path.join(ROOT, 'logs', 'paipu', 'mjai', '*.mjson')))
        path = paths[-1]
    print('log', os.path.basename(path))
    evs = read_log(path)
    found = None
    t0 = time.time()
    for ki in range(0, 60):
        starts = [i for i, e in enumerate(evs) if e.get('type') == 'start_kyoku']
        if ki >= len(starts):
            break
        en = starts[ki + 1] if ki + 1 < len(starts) else len(evs)
        seg = evs[starts[ki]:en]
        res = find_critical(model, seg)
        if res:
            found = res
            break
    print('find_sec', round(time.time() - t0, 2))
    if not found:
        print('no critical found')
        return
    sub, st, q, mask, legal, seat, gap = found
    print('seat', seat, 'events', len(sub), 'gap', round(gap, 4), 'legal', legal[:8])
    hist = SC.parse_public_history(sub, seat)
    our_hand = SC.state_hand_ids(st)
    qmap = {i: float(q[i]) for i in legal}
    order = sorted(legal, key=lambda i: -q[i])
    cands = [i for i in order if i <= 37 and mask[i]][:2]
    print('cands', cands, 'q', [round(q[c], 4) for c in cands])
    rng = random.Random(12345)
    best, stats = RO.rollout_search(model, hist, st, qmap, cands, rng, K=32, H=4, alpha=0.5)
    print('best', best)
    for k in ('total_ms', 'sample_ms', 'replay_ms', 'rollout_ms', 'leaf_ms', 'trajs', 'batches', 'states', 'leaf_n', 'done_terminal', 'cut'):
        print(k, round(stats[k], 2) if isinstance(stats[k], float) else stats[k])
    print('vals', {k: round(v, 4) for k, v in stats['vals'].items()})
    print('blended', {k: round(v, 4) for k, v in stats['blended'].items()})
    rng2 = random.Random(12345)
    best2, stats2 = RO.rollout_search(model, hist, st, qmap, cands, rng2, K=32, H=4, alpha=1.0)
    print('alpha1 best', best2, 'total_ms', round(stats2['total_ms'], 1), 'rollout_ms', round(stats2['rollout_ms'], 1), 'vals', {k: round(v, 3) for k, v in stats2['vals'].items()})


if __name__ == '__main__':
    main()
