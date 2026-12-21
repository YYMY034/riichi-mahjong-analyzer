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

import rollout as RO
import search_core as SC
import sampler as SP
import stage0_rollout_probe as P
import stage1_sampler as S1


def reconstruct(rec):
    evs = P.read_log(rec['path']) if rec['path'].endswith('.mjson') else []
    seg = evs[rec['start']:rec['start'] + rec['local_j']]
    states = [PlayerState(p) for p in range(4)]
    for ev in seg:
        js = json.dumps({k: v for k, v in ev.items() if k != 'meta'}, ensure_ascii=False)
        for st in states:
            st.update(js)
    actor = int(rec['actor'])
    hist = SC.parse_public_history(seg, actor)
    return states[actor], hist, actor


def main():
    device = torch.device('cuda')
    model = P.load_s42(device)
    result_path = os.path.join(HERE, 'stage1_sampler_result.json')
    d = json.load(open(result_path, encoding='utf-8'))
    recs = d['records']
    n = int(sys.argv[1]) if len(sys.argv) > 1 else len(recs)
    recs = recs[:n]
    rows = []
    t0 = time.time()
    for i, rec in enumerate(recs):
        st, hist, actor = reconstruct(rec)
        o, m = st.encode_obs(4, False)
        _, qs, _, _ = model.react_batch([o], [m], None)
        q = np.asarray(qs[0], dtype=np.float32)
        mask = np.asarray(m, dtype=bool)
        legal = [j for j in range(46) if bool(mask[j])]
        order = sorted(legal, key=lambda j: -q[j])
        greedy = int(order[0])
        cands = [j for j in order if j <= 37][:2]
        if len(cands) < 2:
            continue
        qmap = {j: float(q[j]) for j in legal}
        rng = random.Random(20261218 + i)
        best, stats = RO.rollout_search(
            model, hist, st, qmap, cands, rng,
            K=32, H=4, alpha=0.5, sampler=SP.sample_world_constrained,
            fast_opponents=True)
        vals = stats['vals']
        chosen = {}
        for alpha in (0.3, 0.5, 1.0):
            ss = {c: (1 - alpha) * qmap[c] + alpha * vals[c] for c in cands}
            chosen[str(alpha)] = max(cands, key=lambda c: ss[c])
        rows.append({
            'i': i, 'greedy': greedy, 'cands': cands, 'gap': float(q[order[0]] - q[order[1]]),
            'qmap': {str(c): qmap[c] for c in cands},
            'vals': {str(c): vals[c] for c in cands},
            'chosen': chosen, 'total_ms': stats['total_ms'],
            'leaf_ms': stats['leaf_ms'], 'rollout_ms': stats['rollout_ms'],
            'sample_ms': stats['sample_ms'], 'replay_ms': stats['replay_ms'],
            'batches': stats['batches'], 'states': stats['states'],
            'done': stats['done_terminal'], 'cut': stats['cut'],
        })
        if (i + 1) % 25 == 0:
            print('progress', i + 1, '/', len(recs), 'sec', round(time.time() - t0, 1))
    arr = np.array([r['total_ms'] for r in rows], dtype=np.float64)
    out = {
        'n_critical': len(rows),
        'elapsed_s': round(time.time() - t0, 2),
        'latency_ms': {
            'mean': float(arr.mean()), 'p50': float(np.percentile(arr, 50)),
            'p90': float(np.percentile(arr, 90)), 'p95': float(np.percentile(arr, 95)),
            'p99': float(np.percentile(arr, 99)), 'max': float(arr.max()),
        },
        'changed_vs_s42': {
            a: {'n': sum(1 for r in rows if r['chosen'][a] != r['greedy']),
                'rate': sum(1 for r in rows if r['chosen'][a] != r['greedy']) / max(1, len(rows))}
            for a in ('0.3', '0.5', '1.0')
        },
        'chosen_agree': {
            a: sum(1 for r in rows if r['chosen'][a] == r['chosen']['0.5']) / max(1, len(rows))
            for a in ('0.3', '0.5', '1.0')
        },
        'terminal_rate': sum(1 for r in rows if r['done'] > 0) / max(1, len(rows)),
        'mean_leaf_ms': float(np.mean([r['leaf_ms'] for r in rows])),
        'mean_rollout_ms': float(np.mean([r['rollout_ms'] for r in rows])),
        'mean_sample_ms': float(np.mean([r['sample_ms'] for r in rows])),
        'mean_replay_ms': float(np.mean([r['replay_ms'] for r in rows])),
        'mean_batches': float(np.mean([r['batches'] for r in rows])),
        'mean_states': float(np.mean([r['states'] for r in rows])),
        'rows': rows,
    }
    out_path = os.path.join(HERE, 'stage2_validate_result.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != 'rows'}, ensure_ascii=False, indent=1))
    print('saved', out_path)


if __name__ == '__main__':
    main()
