import json
import os
import random
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import common as C
SM = os.path.join(C.ROOT, '.workbuddy', 'mortal', 'search_mvp')
if SM not in sys.path:
    sys.path.insert(0, SM)

from search_core import parse_public_history, state_hand_ids, build_replayed_states, sample_world
import sampler as SP
import stage1_sampler as S1
from evaluate import safe_auc, safe_ap


def main():
    from libriichi.state import PlayerState
    path = os.path.join(C.MORTAL, 'search_mvp', 'stage1_sampler_result.json')
    recs = json.load(open(path, encoding='utf-8'))['records']
    K = 32
    res = {}
    for name, fn in (('uniform', sample_world), ('constrained', SP.sample_world_constrained)):
        probs = []
        labels = []
        hits = {1: 0, 3: 0, 5: 0, 8: 0}
        den = 0
        state_hits = []
        for i, rec in enumerate(recs):
            try:
                hist, states, truth_hands, truth_base, truth_waits, truth_shanten = S1.build_truth(rec)
            except BaseException:
                continue
            actor = int(rec['actor'])
            our = truth_hands[actor]
            riichi = SP.riichi_seats(hist)
            opps = [p for p in range(4) if p != actor]
            rng = random.Random(20261218 + i + (0 if name == 'uniform' else 100000))
            counts = {p: [0] * 34 for p in opps}
            nvalid = {p: 0 for p in opps}
            for k in range(K):
                w = fn(hist, our, rng)
                try:
                    wst, _ = build_replayed_states(hist, w['hands'], PlayerState)
                except BaseException:
                    continue
                for p in opps:
                    if int(wst[p].shanten) == 0:
                        nvalid[p] += 1
                        ws = list(wst[p].waits)
                        for t in range(34):
                            if ws[t]:
                                counts[p][t] += 1
            for p in opps:
                if p not in riichi:
                    continue
                tw = truth_waits[p]
                if not any(tw):
                    continue
                den += 1
                sc = np.array(counts[p], dtype=np.float32) / max(1, K)
                probs.append(sc)
                labels.append(np.array(tw, dtype=bool))
                order = np.argsort(-sc)
                for k in hits:
                    if any(tw[t] for t in order[:k]):
                        hits[k] += 1
                state_hits.append({'uuid': rec.get('uuid'), 'i': i, 'p': p,
                                   'nvalid': nvalid[p], 'true_wait': [t for t in range(34) if tw[t]]})
        P = np.stack(probs) if probs else np.zeros((0, 34), np.float32)
        Y = np.stack(labels) if labels else np.zeros((0, 34), bool)
        res[name] = {
            'riichi_states': den,
            'topk': {str(k): (hits[k] / den if den else None) for k in hits},
            'wait_tile_auc': safe_auc(Y.ravel(), P.ravel()),
            'wait_tile_ap': safe_ap(Y.ravel(), P.ravel()),
            'mean_n_valid_worlds': float(np.mean([h['nvalid'] for h in state_hits])) if state_hits else None,
            'states': state_hits,
        }
        print(name, {k: v for k, v in res[name].items() if k != 'states'})
    ref = json.load(open(path, encoding='utf-8'))['summary']
    out = {'K': K, 'baseline_recheck': res,
           'existing_stage1_summary': ref}
    with open(os.path.join(HERE, 'stage1_baseline_recheck.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
