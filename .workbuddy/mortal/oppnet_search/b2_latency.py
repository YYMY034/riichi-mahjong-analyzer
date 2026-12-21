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
import grp_pot as G
from engine_b import EngineB
from b1_check import reconstruct


class GS:
    def __init__(self, state, events_json):
        self.state = state
        self.events_json = events_json


def main():
    alpha = float(sys.argv[1]) if len(sys.argv) > 1 else 0.5
    K = int(sys.argv[2]) if len(sys.argv) > 2 else 24
    n_states = int(sys.argv[3]) if len(sys.argv) > 3 else 200
    ptq = float(sys.argv[4]) if len(sys.argv) > 4 else 0.4103
    sharp = float(sys.argv[5]) if len(sys.argv) > 5 else 1.0
    rt = B.Runtime(torch.device('cuda'))
    grp = G.load()
    s1 = json.load(open(os.path.join(B.SEARCH_MVP, 'stage1_sampler_result.json'), encoding='utf-8'))
    recs = s1['records'][:n_states]
    states_rows = []
    for rec in recs:
        try:
            states, hist, actor, seg = reconstruct(rec)
        except Exception:
            continue
        states_rows.append((states[actor], json.dumps(seg, ensure_ascii=False), states, actor))
    eng_gate = EngineB(rt, grp, alpha, K=K, ptq=ptq, sharp=sharp, force=False)
    gate_n = 0
    gate_rows = []
    for st, raw, states, actor in states_rows:
        o, m = st.encode_obs(4, False)
        q, h = rt.graph.q_np([o], [m], want_h=True)
        cats = B.opponent_cats(json.loads(raw), actor)
        pr = rt.opp.probs(rt.opp(h), [cats])
        gi = eng_gate.gate_info(st, np.asarray(q[0], dtype=np.float64), np.asarray(m, dtype=bool),
                                np.asarray(pr['tenpai'][0], dtype=np.float64), any(c == 0 for c in cats))
        gate_n += int(gi['gate'])
        gate_rows.append(gi)
    eng = EngineB(rt, grp, alpha, K=K, ptq=ptq, sharp=sharp, force=True, record=True)
    t0 = time.time()
    for i, (st, raw, states, actor) in enumerate(states_rows):
        try:
            eng.react_batch([GS(st, raw)])
        except Exception as ex:
            eng.stats['errors'] += 1
            eng.records.append({'error': repr(ex)[:200]})
        if (i + 1) % 25 == 0:
            print('progress', i + 1, 'sec', round(time.time() - t0, 1), flush=True)
    ms = np.asarray(eng.stats['search_ms'], dtype=np.float64)
    recs_ok = [r for r in eng.records if 'cands' in r]
    comp = {}
    for r in recs_ok:
        for c, d in r['stats']['comp'].items():
            cur = comp.setdefault(c, {})
            for k, v in d.items():
                cur[k] = cur.get(k, 0) + v
    dv = []
    dq = []
    changed = 0
    agree = 0
    for r in recs_ok:
        dv.append(r['v'][1] - r['v'][0])
        dq.append(r['q_pt'][1] - r['q_pt'][0])
        changed += int(r['changed'])
        agree += int((r['v'][1] > r['v'][0]) == (r['q_pt'][1] > r['q_pt'][0]))
    dv = np.asarray(dv)
    dq = np.asarray(dq)
    out = {
        'alpha': alpha, 'K': K, 'states': len(states_rows), 'records': len(recs_ok),
        'gate_pass': gate_n, 'gate_rate': gate_n / max(1, len(states_rows)),
        'gate_sh_hist': [int(sum(1 for g in gate_rows if g['gate'] and g['sh'] == s)) for s in range(6)],
        'gate_flag': int(sum(1 for g in gate_rows if g['gate'] and g['flag'])),
        'search_ms_p50': float(np.percentile(ms, 50)) if ms.size else None,
        'search_ms_p90': float(np.percentile(ms, 90)) if ms.size else None,
        'search_ms_p99': float(np.percentile(ms, 99)) if ms.size else None,
        'search_ms_max': float(ms.max()) if ms.size else None,
        'search_ms_mean': float(ms.mean()) if ms.size else None,
        'gate_p90_le_2500': bool(ms.size and np.percentile(ms, 90) <= 2500.0),
        'errors': eng.stats['errors'], 'fallbacks': eng.stats['fallbacks'],
        'trajs': int(sum(r['stats']['trajs'] for r in recs_ok)),
        'traj_errors': int(sum(r['stats']['errors'] for r in recs_ok)),
        'cut': int(sum(r['stats']['cut'] for r in recs_ok)),
        'fallback_worlds': int(sum(r['stats']['fallback_worlds'] for r in recs_ok)),
        'batches_mean': float(np.mean([r['stats']['batches'] for r in recs_ok])) if recs_ok else None,
        'comp': comp,
        'changed': changed, 'changed_rate': changed / max(1, len(recs_ok)),
        'sign_agree_v_vs_q': agree / max(1, len(recs_ok)),
        'dv_mean': float(dv.mean()) if dv.size else None, 'dv_abs_mean': float(np.abs(dv).mean()) if dv.size else None,
        'dq_abs_mean': float(np.abs(dq).mean()) if dq.size else None,
        'corr_dv_dq': float(np.corrcoef(dv, dq)[0, 1]) if dv.size > 2 else None,
        'sample_ms_mean': float(np.mean([r['stats']['sample_ms'] for r in recs_ok])) if recs_ok else None,
        'replay_ms_mean': float(np.mean([r['stats']['replay_ms'] for r in recs_ok])) if recs_ok else None,
        'rollout_ms_mean': float(np.mean([r['stats']['rollout_ms'] for r in recs_ok])) if recs_ok else None,
    }
    tag = 'b2_a%s_k%s' % (str(alpha).replace('.', ''), K)
    B.dump_json(out, os.path.join(B.CACHE, tag + '.json'))
    slim = [{k: v for k, v in r.items() if k != 'stats'} | {'stats': {k: v for k, v in r['stats'].items()
             if k != 'comp'}} for r in recs_ok]
    B.dump_json(slim, os.path.join(B.CACHE, tag + '_records.json'))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
