import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
import torch

import base as B
import search_core as SC
import scoring as SCOR
from b1_check import reconstruct


def main():
    rt = B.Runtime(torch.device('cuda'))
    s1 = json.load(open(os.path.join(B.SEARCH_MVP, 'stage1_sampler_result.json'), encoding='utf-8'))
    recs = s1['records'][:200]
    rows = []
    for i, rec in enumerate(recs):
        try:
            states, hist, actor, seg = reconstruct(rec)
        except Exception:
            continue
        st = states[actor]
        o, m = st.encode_obs(4, False)
        q, h = rt.graph.q_np([o], [m], want_h=True)
        cal = rt.opp(h)
        cats = B.opponent_cats(seg, actor)
        pr = rt.opp.probs(cal, cats)
        info = SCOR.KyokuInfo()
        for e in seg:
            info.update(e, 0)
        safe = info.safe_sets()
        uc = SC.unseen_counts(hist, SC.state_hand_ids(st))
        pool = SC.counts_to_tiles(uc)
        avail = np.zeros(34, dtype=np.int64)
        for t in pool:
            avail[B.BASE_OF_AKA.get(int(t), int(t))] += 1
        for k in range(3):
            p = (actor + k + 1) % 4
            so = states[p]
            tw = np.asarray([bool(x) for x in so.waits])
            wp = np.asarray(pr['wait'][0][k], dtype=np.float64)
            tp = float(pr['tenpai'][0][k])
            n_avail = int(((avail > 0) & ~np.asarray([b in safe[p] for b in range(34)])).sum())
            order = np.argsort(-wp)
            rows.append({
                'state': i, 'seat': k, 'cat': int(cats[k]), 'riichi': bool(info.riichi_decl[p]),
                'true_tenpai': int(so.shanten) == 0, 'tenpai_prob': tp,
                'n_true_waits': int(tw.sum()), 'n_avail': n_avail,
                'mass_true': float(wp[tw].sum()) if tw.any() else None,
                'mass_avail_mean': float(wp[(avail > 0)].mean()),
                'top1_hit': bool(tw[order[0]]) if tw.any() else None,
                'top3_hit': bool(tw[order[:3]].any()) if tw.any() else None,
                'top5_hit': bool(tw[order[:5]].any()) if tw.any() else None,
                'wait_sum': float(wp.sum()),
                'hand_left': int(len(so.tehai) and sum(int(x) for x in so.tehai)),
            })
    n = len(rows)
    out = {'seats': n}
    for name, sel in (('all', lambda r: True),
                      ('riichi', lambda r: r['riichi']),
                      ('true_tenpai', lambda r: r['true_tenpai']),
                      ('riichi_true_tenpai', lambda r: r['riichi'] and r['true_tenpai']),
                      ('nonriichi_true_tenpai', lambda r: (not r['riichi']) and r['true_tenpai']),
                      ('prob_ge_065', lambda r: r['tenpai_prob'] >= 0.65),
                      ('prob_ge_070', lambda r: r['tenpai_prob'] >= 0.70),
                      ('prob_lt_020', lambda r: r['tenpai_prob'] < 0.20)):
        rs = [r for r in rows if sel(r)]
        if not rs:
            continue
        tw = [r for r in rs if r['n_true_waits'] > 0]
        out[name] = {
            'n': len(rs), 'true_tenpai_rate': float(np.mean([r['true_tenpai'] for r in rs])),
            'mean_prob': float(np.mean([r['tenpai_prob'] for r in rs])),
            'n_with_wait': len(tw),
            'top1_hit': float(np.mean([r['top1_hit'] for r in tw])) if tw else None,
            'top3_hit': float(np.mean([r['top3_hit'] for r in tw])) if tw else None,
            'top5_hit': float(np.mean([r['top5_hit'] for r in tw])) if tw else None,
            'mass_true': float(np.mean([r['mass_true'] for r in tw])) if tw else None,
            'uniform_mass': float(np.mean([r['n_true_waits'] / max(1, r['n_avail']) for r in tw])) if tw else None,
            'wait_sum': float(np.mean([r['wait_sum'] for r in rs])),
            'mean_n_true_waits': float(np.mean([r['n_true_waits'] for r in tw])) if tw else None,
            'mean_n_avail': float(np.mean([r['n_avail'] for r in tw])) if tw else None,
        }
    bins = []
    edges = [0.0, 0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9, 1.01]
    nr = [r for r in rows if not r['riichi']]
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = [r for r in nr if lo <= r['tenpai_prob'] < hi]
        if m:
            tw = [r for r in m if r['n_true_waits'] > 0]
            bins.append({'lo': lo, 'hi': hi, 'n': len(m), 'true_tenpai_rate': float(np.mean([r['true_tenpai'] for r in m])),
                         'mean_prob': float(np.mean([r['tenpai_prob'] for r in m])),
                         'top1_hit': float(np.mean([r['top1_hit'] for r in tw])) if tw else None,
                         'mass_true': float(np.mean([r['mass_true'] for r in tw])) if tw else None,
                         'uniform_mass': float(np.mean([r['n_true_waits'] / max(1, r['n_avail']) for r in tw])) if tw else None})
    out['nonriichi_prob_bins'] = bins
    B.dump_json(out, os.path.join(B.CACHE, 'b1_diag.json'))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
