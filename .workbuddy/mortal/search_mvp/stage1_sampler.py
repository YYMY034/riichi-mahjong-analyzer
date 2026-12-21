import argparse
import glob
import json
import math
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
import sampler as SP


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


def read_mjson(path):
    evs = []
    with open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                evs.append(json.loads(line))
    return evs


def split_kyoku(evs):
    starts = [i for i, e in enumerate(evs) if e.get('type') == 'start_kyoku']
    segs = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else len(evs)
        segs.append((s, e))
    return segs


def collect_critical(model, paths, target):
    out = []
    games_used = 0
    decisions = 0
    t0 = time.time()
    for path in paths:
        evs = read_mjson(path)
        segs = split_kyoku(evs)
        game_recs = []
        obs_batch = []
        mask_batch = []
        for si, (s, e) in enumerate(segs):
            seg = evs[s:e]
            states = [PlayerState(p) for p in range(4)]
            riichi = [False] * 4
            for j, ev in enumerate(seg):
                t = ev.get('type')
                js = json.dumps({k: v for k, v in ev.items() if k != 'meta'}, ensure_ascii=False)
                if t == 'dahai':
                    actor = int(ev['actor'])
                    st = states[actor]
                    if st.last_cans.can_discard:
                        o, m = st.encode_obs(4, False)
                        legal = [x for x in range(46) if bool(m[x])]
                        if len(legal) >= 2:
                            opp_ri = any(riichi[x] for x in range(4) if x != actor)
                            rec = {
                                'path': path, 'start': s, 'local_j': j, 'end': e,
                                'actor': actor, 'opp_riichi': opp_ri,
                            }
                            game_recs.append(rec)
                            obs_batch.append(o)
                            mask_batch.append(m)
                            decisions += 1
                try:
                    for st in states:
                        st.update(js)
                except Exception:
                    break
                if t == 'reach':
                    riichi[int(ev['actor'])] = True
        if not game_recs:
            continue
        qs, ms = [], []
        bs = 64
        for i in range(0, len(obs_batch), bs):
            _, q_b, _, _ = model.react_batch(obs_batch[i:i + bs], mask_batch[i:i + bs], None)
            qs.extend(q_b)
        for rec, q, m in zip(game_recs, qs, mask_batch):
            q = np.asarray(q, dtype=np.float32)
            mask = np.asarray(m, dtype=bool)
            legal = [i for i in range(46) if bool(mask[i])]
            order = sorted(legal, key=lambda i: -q[i])
            gap = float(q[order[0]] - q[order[1]])
            crit = (gap < 0.35) or (rec['opp_riichi'] and gap < 0.60)
            if crit and order[0] <= 37:
                rec2 = dict(rec)
                rec2['gap'] = gap
                rec2['greedy'] = int(order[0])
                out.append(rec2)
                if len(out) >= target:
                    break
        games_used += 1
        if len(out) >= target:
            break
    print('selected', len(out), 'from games', games_used, 'decisions', decisions,
          'sec', round(time.time() - t0, 2))
    return out


def build_truth(rec):
    evs = read_mjson(rec['path'])
    seg = evs[rec['start']:rec['start'] + rec['local_j']]
    states = [PlayerState(p) for p in range(4)]
    for ev in seg:
        js = json.dumps({k: v for k, v in ev.items() if k != 'meta'}, ensure_ascii=False)
        for st in states:
            st.update(js)
    hist = SC.parse_public_history(seg, rec['actor'])
    truth_hands = {p: SC.state_hand_ids(states[p]) for p in range(4)}
    truth_base = {p: list(states[p].tehai) for p in range(4)}
    truth_waits = {p: list(states[p].waits) for p in range(4)}
    truth_shanten = {p: int(states[p].shanten) for p in range(4)}
    return hist, states, truth_hands, truth_base, truth_waits, truth_shanten


def eval_one(rec, K, seed):
    hist, states, truth_hands, truth_base, truth_waits, truth_shanten = build_truth(rec)
    actor = int(rec['actor'])
    our_hand = truth_hands[actor]
    riichi = SP.riichi_seats(hist)
    opps = [p for p in range(4) if p != actor]
    res = {}
    for name, sampler in (('uniform', SC.sample_world), ('constrained', SP.sample_world_constrained)):
        rng = random.Random(seed)
        acc = {
            'state_seats': 0, 'exact_hit': 0,
            'tile_cov_num': 0, 'tile_cov_den': 0,
            'riichi_state_seats': 0, 'wait_union_hit': 0,
            'riichi_worlds': 0, 'riichi_truth_wait_worlds': 0,
            'riichi_tenpai': 0, 'riichi_wait_hit': 0,
            'riichi_wait_prec_sum': 0.0, 'riichi_wait_rec_sum': 0.0,
            'll_sum': 0.0, 'kl_sum': 0.0,
            'sample_ms_sum': 0.0, 'sample_ms_p95_sum': 0.0, 'sample_ms_max': 0.0,
        }
        sum_counts = {p: [0] * 34 for p in opps}
        union_hand_types = {p: set() for p in opps}
        union_waits = {p: set() for p in opps}
        exact_seen = {p: False for p in opps}
        ms_list = []
        for wi in range(K):
            t0 = time.perf_counter()
            world = sampler(hist, our_hand, rng)
            ms_list.append((time.perf_counter() - t0) * 1000.0)
            try:
                wstates, _ = SC.build_replayed_states(hist, world['hands'], PlayerState)
            except Exception:
                wstates = None
            for p in opps:
                hand = world['hands'][p]
                cb = [0] * 34
                for tid in hand:
                    cb[SP.base_of(tid)] += 1
                for b, c in enumerate(cb):
                    if c:
                        union_hand_types[p].add(b)
                    sum_counts[p][b] += c
                if cb == truth_base[p]:
                    exact_seen[p] = True
                if wstates is None:
                    continue
                ws = wstates[p]
                s_sh = int(ws.shanten)
                s_waits = list(ws.waits)
                j = SP.base_of(0)
                if p in riichi:
                    acc['riichi_worlds'] += 1
                    acc['riichi_tenpai'] += int(s_sh == 0)
                    tw = truth_waits[p]
                    tw_n = sum(1 for x in tw if x)
                    sw_n = sum(1 for x in s_waits if x)
                    inter = sum(1 for x in range(34) if s_waits[x] and tw[x])
                    if sw_n:
                        acc['riichi_wait_prec_sum'] += inter / sw_n
                    if tw_n:
                        acc['riichi_truth_wait_worlds'] += 1
                        acc['riichi_wait_rec_sum'] += inter / tw_n
                        if inter > 0:
                            acc['riichi_wait_hit'] += 1
                    for x in range(34):
                        if s_waits[x]:
                            union_waits[p].add(x)
        ms_arr = np.asarray(ms_list, dtype=np.float64)
        acc['sample_ms_sum'] += float(ms_arr.mean())
        acc['sample_ms_p95_sum'] += float(np.percentile(ms_arr, 95))
        acc['sample_ms_max'] = max(acc['sample_ms_max'], float(ms_arr.max()))
        for p in opps:
            base = truth_base[p]
            total_c = sum(base)
            acc['state_seats'] += 1
            acc['exact_hit'] += int(exact_seen[p])
            acc['tile_cov_num'] += sum(c for b, c in enumerate(base)
                                       if c and b in union_hand_types[p])
            acc['tile_cov_den'] += total_c
            if p in riichi:
                acc['riichi_state_seats'] += 1
                tw = truth_waits[p]
                if any(tw[x] and x in union_waits[p] for x in range(34)):
                    acc['wait_union_hit'] += 1
            n_tot = K * max(1, total_c)
            alpha = 0.5
            den = n_tot + alpha * 34
            q = [(sum_counts[p][b] + alpha) / den for b in range(34)]
            ll = 0.0
            kl = 0.0
            nbase = max(1, total_c)
            for b in range(34):
                c = base[b]
                if c:
                    ll += c * math.log(max(1e-12, q[b]))
                    kl += (c / nbase) * math.log((c / nbase) / max(1e-12, q[b]))
            acc['ll_sum'] += ll
            acc['kl_sum'] += kl
        res[name] = acc
    return res, bool(riichi)

def merge(accs):
    out = {}
    for name in ('uniform', 'constrained'):
        d = accs[name]
        m = {}
        for k, v in d.items():
            m[k] = m.get(k, 0.0) + v
        out[name] = m
    return out


def summarize(merged, n_states, riichi_states):
    out = {}
    for name, d in merged.items():
        rw = max(1.0, d['riichi_worlds'])
        rs = max(1.0, d['riichi_state_seats'])
        ss = max(1.0, d['state_seats'])
        rt = max(1.0, d['riichi_truth_wait_worlds'])
        out[name] = {
            'states': n_states,
            'riichi_states': riichi_states,
            'riichi_tenpai_rate': d['riichi_tenpai'] / rw,
            'riichi_wait_hit_rate_world': d['riichi_wait_hit'] / rt,
            'riichi_wait_precision_world': d['riichi_wait_prec_sum'] / rw,
            'riichi_wait_recall_world': d['riichi_wait_rec_sum'] / rt,
            'wait_union_coverage': d['wait_union_hit'] / rs,
            'tile_type_coverage': d['tile_cov_num'] / max(1.0, d['tile_cov_den']),
            'exact_hand_hit_rate': d['exact_hit'] / ss,
            'tile_ll_per_state_seat': d['ll_sum'] / ss,
            'tile_kl_per_state_seat': d['kl_sum'] / ss,
            'sample_ms_mean': d['sample_ms_sum'] / n_states,
            'sample_ms_p95': d['sample_ms_p95_sum'] / n_states,
            'sample_ms_max': d['sample_ms_max'],
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--states', type=int, default=200)
    ap.add_argument('--k', type=int, default=32)
    ap.add_argument('--seed', type=int, default=20261218)
    ap.add_argument('--out', default='')
    ap.add_argument('--scan-games', type=int, default=80)
    args = ap.parse_args()
    device = torch.device('cuda')
    model = load_s42(device)
    paths = sorted(glob.glob(os.path.join(ROOT, 'logs', 'paipu', 'mjai', '*.mjson')))
    print('mjson files', len(paths))
    recs = collect_critical(model, paths[:args.scan_games], args.states)
    if not recs:
        print('no recs')
        return
    all_acc = {name: {} for name in ('uniform', 'constrained')}
    t0 = time.time()
    n_riichi = 0
    per = []
    for i, rec in enumerate(recs):
        res, has_riichi = eval_one(rec, args.k, args.seed + i)
        n_riichi += int(has_riichi)
        for name in ('uniform', 'constrained'):
            for k, v in res[name].items():
                all_acc[name][k] = all_acc[name].get(k, 0.0) + v
        per.append({'i': i, 'gap': rec['gap'], 'opp_riichi': rec['opp_riichi'],
                    'has_riichi': has_riichi, 'actor': rec['actor'],
                    'uniform_wait_hit': res['uniform']['riichi_wait_hit'],
                    'constrained_wait_hit': res['constrained']['riichi_wait_hit']})
        if (i + 1) % 10 == 0:
            print('progress', i + 1, '/', len(recs), 'sec', round(time.time() - t0, 1))
    summ = summarize(all_acc, len(recs), n_riichi)
    print(json.dumps(summ, ensure_ascii=False, indent=1))
    out = {
        'config': {'states': len(recs), 'k': args.k, 'seed': args.seed,
                   'riichi_states': n_riichi, 'elapsed_s': round(time.time() - t0, 1)},
        'summary': summ,
        'records': recs,
    }
    out_path = args.out or os.path.join(HERE, 'stage1_sampler_result.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('saved', out_path)


if __name__ == '__main__':
    main()
