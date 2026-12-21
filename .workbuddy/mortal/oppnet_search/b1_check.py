import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
import torch

import base as B
import search_core as SC
import sampler as SP
from neural_sampler import NeuralSampler


def read_mjson(path):
    return B.read_lines(path)


def reconstruct(rec):
    evs = read_mjson(rec['path'])
    seg = evs[rec['start']:rec['start'] + rec['local_j']]
    states = [B.PlayerState(p) for p in range(4)]
    for ev in seg:
        js = json.dumps({k: v for k, v in ev.items() if k != 'meta'}, ensure_ascii=False)
        for st in states:
            st.update(js)
    actor = int(rec['actor'])
    hist = SC.parse_public_history(seg, actor)
    return states, hist, actor, seg


def eval_one(hist, states, actor, sampler, K, seed, tags):
    our_hand = SC.state_hand_ids(states[actor])
    opps = [p for p in range(4) if p != actor]
    riichi = set(p for p in opps if tags.get(p) == 'riichi')
    hi = set(p for p in opps if tags.get(p) == 'hi')
    truth_base = {p: list(states[p].tehai) for p in opps}
    truth_waits = {p: list(states[p].waits) for p in opps}
    truth_tenpai = {p: int(states[p].shanten) == 0 for p in opps}
    acc = {k: 0 for k in ('feasible', 'infeasible')}
    rkey = ('ri_worlds', 'ri_tenpai', 'ri_hit', 'ri_prec', 'ri_rec', 'ri_tw',
            'hi_worlds', 'hi_tenpai', 'hi_hit', 'hi_prec', 'hi_rec', 'hi_tw')
    for k in rkey:
        acc[k] = 0.0
    sum_counts = {p: [0] * 34 for p in opps}
    union_waits = {p: set() for p in opps}
    exact = {p: False for p in opps}
    ms = []
    for wi in range(K):
        t0 = time.perf_counter()
        world = sampler(hist, our_hand, random.Random(seed * 100003 + wi))
        ms.append((time.perf_counter() - t0) * 1000.0)
        for p in opps:
            cb = [0] * 34
            for tid in world['hands'][p]:
                cb[SP.base_of(tid)] += 1
            for b, c in enumerate(cb):
                sum_counts[p][b] += c
            if cb == truth_base[p]:
                exact[p] = True
        try:
            wstates, _ = SC.build_replayed_states(hist, world['hands'], B.PlayerState)
        except Exception:
            acc['infeasible'] += 1
            continue
        acc['feasible'] += 1
        for p in opps:
            if p not in riichi and p not in hi:
                continue
            ws = wstates[p]
            pre = 'ri' if p in riichi else 'hi'
            sh = int(ws.shanten)
            acc[pre + '_worlds'] += 1
            acc[pre + '_tenpai'] += int(sh == 0)
            sw = [i for i, x in enumerate(ws.waits) if x]
            tw = [i for i, x in enumerate(truth_waits[p]) if x]
            inter = len(set(sw) & set(tw))
            if sw:
                acc[pre + '_prec'] += inter / len(sw)
                for x in sw:
                    union_waits[p].add(x)
            if tw:
                acc[pre + '_tw'] += 1
                acc[pre + '_rec'] += inter / len(tw)
                if inter > 0:
                    acc[pre + '_hit'] += 1
    ms = np.asarray(ms)
    ll = kl = 0.0
    cov_n = cov_d = 0
    ex = 0
    union = 0
    for p in opps:
        base = truth_base[p]
        tot = sum(base)
        q = np.asarray([(sum_counts[p][b] + 0.5) / (K * max(1, tot) + 0.5 * 34) for b in range(34)])
        p_true = np.asarray([c / max(1, tot) for c in base], dtype=np.float64)
        nz = p_true > 0
        ll += float(np.sum(p_true[nz] * np.log(q[nz])))
        kl += float(np.sum(p_true[nz] * np.log(p_true[nz] / q[nz])))
        cov_n += sum(c for b, c in enumerate(base) if c and sum_counts[p][b] > 0)
        cov_d += tot
        ex += int(exact[p])
        if p in riichi:
            union += int(any(truth_waits[p][x] and x in union_waits[p] for x in range(34)))
    return {
        'feasible': acc['feasible'], 'infeasible': acc['infeasible'],
        'ri_worlds': acc['ri_worlds'], 'ri_tenpai': acc['ri_tenpai'], 'ri_hit': acc['ri_hit'],
        'ri_prec': acc['ri_prec'], 'ri_rec': acc['ri_rec'], 'ri_tw': acc['ri_tw'],
        'hi_worlds': acc['hi_worlds'], 'hi_tenpai': acc['hi_tenpai'], 'hi_hit': acc['hi_hit'],
        'hi_prec': acc['hi_prec'], 'hi_rec': acc['hi_rec'], 'hi_tw': acc['hi_tw'],
        'll': ll, 'kl': kl, 'seats': len(opps), 'cov_n': cov_n, 'cov_d': cov_d,
        'exact': ex, 'union': union, 'ri_seats': len(riichi), 'hi_seats': len(hi),
        'true_hi_tenpai': sum(1 for p in hi if truth_tenpai[p]),
        'ms_mean': float(ms.mean()), 'ms_p95': float(np.percentile(ms, 95)), 'ms_max': float(ms.max()),
        'total_ms': float(ms.sum()),
    }


def summarize(rows):
    tot = {}
    for r in rows:
        for k, v in r.items():
            tot[k] = tot.get(k, 0.0) + v
    n = len(rows)
    rw = max(1.0, tot['ri_worlds'])
    rtw = max(1.0, tot['ri_tw'])
    hw = max(1.0, tot['hi_worlds'])
    htw = max(1.0, tot['hi_tw'])
    ss = max(1.0, tot['seats'])
    return {
        'states': n,
        'feasible_rate': tot['feasible'] / max(1.0, tot['feasible'] + tot['infeasible']),
        'riichi_tenpai_rate': tot['ri_tenpai'] / rw,
        'riichi_wait_precision_world': tot['ri_prec'] / rw,
        'riichi_wait_recall_world': tot['ri_rec'] / rtw,
        'riichi_wait_hit_rate_world': tot['ri_hit'] / rtw,
        'riichi_wait_union_coverage': tot['union'] / max(1.0, tot['ri_seats']),
        'hi_tenpai_rate_sampled': tot['hi_tenpai'] / hw,
        'hi_true_tenpai_rate': tot['true_hi_tenpai'] / max(1.0, tot['hi_seats']),
        'hi_wait_precision_world': tot['hi_prec'] / hw,
        'hi_wait_recall_world': tot['hi_rec'] / htw,
        'hi_wait_hit_rate_world': tot['hi_hit'] / htw,
        'exact_hand_hit_rate': tot['exact'] / ss,
        'tile_type_coverage': tot['cov_n'] / max(1.0, tot['cov_d']),
        'tile_ll_per_state_seat': tot['ll'] / ss,
        'tile_kl_per_state_seat': tot['kl'] / ss,
        'sample_ms_mean_per_world': tot['ms_mean'] / n,
        'sample_ms_p95_per_world': float(np.mean([r['ms_p95'] for r in rows])),
        'sample_ms_max': tot['ms_max'] / n,
        'k32_total_ms_mean': tot['total_ms'] / n,
        'k32_total_ms_p95': float(np.percentile([r['total_ms'] for r in rows], 95)),
        'k32_total_ms_max': float(np.max([r['total_ms'] for r in rows])),
    }


def main():
    K = int(sys.argv[1]) if len(sys.argv) > 1 else 32
    n_states = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    wp = os.path.join(B.CACHE, 'wait_sharp.json')
    sharp = float(sys.argv[3]) if len(sys.argv) > 3 else (
        float(json.load(open(wp, encoding='utf-8'))['c']) if os.path.isfile(wp) else 1.0)
    rt = B.Runtime(torch.device('cuda'))
    s1 = json.load(open(os.path.join(B.SEARCH_MVP, 'stage1_sampler_result.json'), encoding='utf-8'))
    recs = s1['records'][:n_states]
    rows = {'uniform': [], 'constrained': [], 'neural': []}
    t0 = time.time()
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
        tags = {}
        for k in range(3):
            p = (actor + k + 1) % 4
            if cats[k] == 0:
                tags[p] = 'riichi'
            elif float(pr['tenpai'][0][k]) >= 0.70:
                tags[p] = 'hi'
        ns = NeuralSampler(hist, SC.state_hand_ids(st), {'wait': pr['wait'][0], 'tenpai': pr['tenpai'][0],
                                                         'hand_exp': pr['hand_exp'][0]}, actor, sharp=sharp)
        seed = 20261218 + i
        rows['uniform'].append(eval_one(hist, states, actor, SC.sample_world, K, seed, tags))
        rows['constrained'].append(eval_one(hist, states, actor, SP.sample_world_constrained, K, seed, tags))
        rows['neural'].append(eval_one(hist, states, actor, ns, K, seed, tags))
        if (i + 1) % 20 == 0:
            print('progress', i + 1, 'sec', round(time.time() - t0, 1), flush=True)
    out = {'k': K, 'states': len(rows['neural']), 'sharp': sharp,
           'baseline_ref': s1.get('summary'),
           'results': {k: summarize(v) for k, v in rows.items()}}
    r = out['results']['neural']
    out['gate'] = {
        'precision_up': r['riichi_wait_precision_world'] > out['results']['constrained']['riichi_wait_precision_world'],
        'recall_up': r['riichi_wait_recall_world'] > out['results']['constrained']['riichi_wait_recall_world'],
        'kl_better': r['tile_kl_per_state_seat'] < out['results']['constrained']['tile_kl_per_state_seat'],
        'k32_ms_lt_50': r['k32_total_ms_p95'] < 50.0,
        'k32_ms_mean': r['k32_total_ms_mean'], 'k32_ms_p95': r['k32_total_ms_p95'],
    }
    B.dump_json(out, os.path.join(B.CACHE, 'b1_check_s%s.json' % str(sharp).replace('.', '')))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
