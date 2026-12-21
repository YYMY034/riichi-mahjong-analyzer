import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.dirname(HERE)
OPP = os.path.join(MORTAL, 'oppnet_search')
SEARCH = os.path.join(MORTAL, 'search_mvp')
for _p in (OPP, SEARCH, HERE, MORTAL, os.path.join(MORTAL, 'lab', 'arena'), os.path.join(MORTAL, 'vendored')):
    if _p not in sys.path:
        sys.path.append(_p)

import numpy as np
import torch

import base as B
import ms_scoring as MS
import grp_pot as G
import rollout_b as RB
import search_core as SC
from actions import action_to_event
from b1_check import reconstruct
from neural_sampler import NeuralSampler


def search_records(rt, grp, events, me, root_state, q0, candidates, sampler, our_hand, K, H, rng,
                   ptq=1.0, max_plies=14):
    hist = SC.parse_public_history(events, me)
    info0 = RB.root_info(events)
    phi_cur, _ = G.e_pt(grp, min(info0.stage(), G.STAGE_DIM - 1), info0.honba, info0.kyotaku,
                        info0.scores, me, info0.oya)
    cand_events = {c: action_to_event(root_state, int(c), int(me)) for c in candidates}
    trajs = []
    for wi in range(K):
        world = None
        for _try in range(4):
            try:
                w = sampler(hist, our_hand, rng)
                SC.build_replayed_states(hist, w['hands'], B.PlayerState)
                world = w
                break
            except Exception:
                continue
        if world is None:
            continue
        for c in candidates:
            try:
                states, _ = SC.build_replayed_states(hist, world['hands'], B.PlayerState)
            except Exception:
                continue
            tr = RB.Traj(states, info0.clone(), list(world['wall']), me, c, wi)
            try:
                RB.apply_ev(tr, cand_events[c])
            except Exception:
                tr.done = True
                tr.err = True
            trajs.append(tr)
    for _round in range(96):
        reqs_all = []
        leaf_tr = []
        for tr in trajs:
            if tr.done:
                continue
            try:
                reqs = RB.advance(tr)
            except Exception:
                tr.done = True
                tr.err = True
                continue
            if tr.terminal is not None:
                tr.done = True
                try:
                    RB.finish(tr, grp, phi_cur)
                except Exception:
                    tr.err = True
                continue
            if not reqs:
                tr.done = True
                tr.err = True
                continue
            mine = [(a, k) for a, k in reqs if a == tr.me]
            if mine:
                kind = mine[0][1]
                forced = kind == 'reach_discard' or tr.info.riichi_acc[tr.me]
                if kind == 'reach_discard' or (len(reqs) == 1 and kind == 'turn' and forced):
                    tr.pending = 'me_turn'
                    reqs_all.append((tr, tr.me, kind))
                    continue
                tr.done = True
                tr.leaf = True
                leaf_tr.append(tr)
                continue
            if tr.plies >= max_plies:
                tr.done = True
                tr.cut = True
                continue
            tr.pending = 'opp'
            for a, k in reqs:
                reqs_all.append((tr, a, k))
        if not reqs_all and not leaf_tr:
            break
        if reqs_all:
            obs, masks = [], []
            for tr, a, k in reqs_all:
                o, m = tr.states[a].encode_obs(4, False)
                obs.append(o)
                masks.append(m)
            q, _ = rt.graph.q_np(obs, masks)
            by_tr = []
            cur = None
            for i, (tr, a, k) in enumerate(reqs_all):
                act = int(np.argmax(np.where(np.asarray(masks[i], dtype=bool), q[i], -1e30)))
                if cur is None or cur[0] is not tr:
                    cur = (tr, {})
                    by_tr.append(cur)
                cur[1][a] = (act, k)
            for tr, acts_d in by_tr:
                try:
                    if tr.pending == 'me_turn':
                        a = tr.me
                        RB.apply_turn(tr, a, acts_d[a][0])
                        if tr.terminal is not None:
                            tr.done = True
                            RB.finish(tr, grp, phi_cur)
                    else:
                        if len(acts_d) == 1 and list(acts_d.values())[0][1] in ('turn', 'reach_discard'):
                            a = list(acts_d)[0]
                            RB.apply_turn(tr, a, acts_d[a][0])
                        else:
                            decl = int(tr.last['actor'])
                            chosen = {}
                            if tr.last['type'] == 'kakan':
                                for o, (act, k) in acts_d.items():
                                    ev = action_to_event(tr.states[o], act, o)
                                    if ev.get('type') == 'hora':
                                        chosen[o] = ev
                            else:
                                for o, (act, k) in acts_d.items():
                                    chosen[o] = action_to_event(tr.states[o], act, o)
                            RB.resolve_call(tr, chosen, decl)
                        if tr.terminal is not None:
                            tr.done = True
                            RB.finish(tr, grp, phi_cur)
                        else:
                            tr.plies += 1
                except Exception:
                    tr.done = True
                    tr.err = True
        if leaf_tr:
            obs, masks = [], []
            for tr in leaf_tr:
                o, m = tr.states[tr.me].encode_obs(4, False)
                obs.append(o)
                masks.append(m)
            q, _ = rt.graph.q_np(obs, masks)
            for i, tr in enumerate(leaf_tr):
                mm = np.asarray(masks[i], dtype=bool)
                if mm.any():
                    tr.value = ptq * float(np.max(np.where(mm, q[i], -1e30)))
    return trajs, phi_cur


def world_kind(tr):
    if tr.value is None:
        return 'fallback'
    if tr.leaf:
        return 'leaf'
    return 'terminal'


def run_pass(rt, grp, rows, K, H, ptq, sharp, seed):
    rng = random.Random(seed)
    out = []
    t0 = time.time()
    for i, (st, events, actor) in enumerate(rows):
        o, m = st.encode_obs(4, False)
        q, h = rt.graph.q_np([o], [m], want_h=True)
        cats = B.opponent_cats(events, actor)
        pr = rt.opp.probs(rt.opp(h), [cats])
        qr = np.asarray(q[0], dtype=np.float64)
        msk = np.asarray(m, dtype=bool)
        qm = np.where(msk, qr, -1e30)
        order = [int(j) for j in np.argsort(-qm) if msk[j]]
        cands = [j for j in order if j <= 37][:2]
        if len(cands) < 2:
            continue
        our_hand = SC.state_hand_ids(st)
        sampler = NeuralSampler(SC.parse_public_history(events, actor), our_hand,
                                {'wait': pr['wait'][0], 'tenpai': pr['tenpai'][0], 'hand_exp': pr['hand_exp'][0]},
                                actor, sharp=sharp)
        trajs, phi_cur = search_records(rt, grp, events, actor, st, qr, cands, sampler, our_hand, K, H, rng,
                                        ptq=ptq, max_plies=14)
        per = {}
        for tr in trajs:
            per.setdefault(tr.wi, {})[tr.cand] = tr
        worlds = []
        for wi in sorted(per):
            d = per[wi]
            if cands[0] not in d or cands[1] not in d:
                continue
            t0_, t1_ = d[cands[0]], d[cands[1]]
            k0, k1 = world_kind(t0_), world_kind(t1_)
            v0 = t0_.value if t0_.value is not None else ptq * float(qr[cands[0]])
            v1 = t1_.value if t1_.value is not None else ptq * float(qr[cands[1]])
            if 'fallback' in (k0, k1):
                g = 'fallback'
            elif k0 == 'leaf' and k1 == 'leaf':
                g = 'both_leaf'
            elif k0 == 'terminal' and k1 == 'terminal':
                g = 'both_terminal'
            else:
                g = 'mixed'
            worlds.append({'wi': wi, 'g': g, 'diff': float(v1 - v0), 'k0': k0, 'k1': k1})
        q_pt = [ptq * float(qr[c]) for c in cands]
        dq = q_pt[1] - q_pt[0]
        dv = float(np.mean([w['diff'] for w in worlds])) if worlds else 0.0
        out.append({'cands': cands, 'q_pt': q_pt, 'dq': dq, 'dv': dv, 'worlds': worlds,
                    'gap': float(qm[cands[0]] - qm[cands[1]])})
        if (i + 1) % 25 == 0:
            print('pass %s state %d/%d %.0fs' % (seed, i + 1, len(rows), time.time() - t0), flush=True)
    return out


def agg_groups(pass_rows, K):
    groups = ('both_leaf', 'mixed', 'both_terminal', 'fallback')
    res = {}
    dvs = np.asarray([r['dv'] for r in pass_rows])
    dqs = np.asarray([r['dq'] for r in pass_rows])
    total_w = sum(len(r['worlds']) for r in pass_rows)
    for g in groups:
        contrib = np.asarray([sum(w['diff'] for w in r['worlds'] if w['g'] == g) / max(1, K) for r in pass_rows])
        nw = sum(sum(1 for w in r['worlds'] if w['g'] == g) for r in pass_rows)
        diffs_g = [w['diff'] for r in pass_rows for w in r['worlds'] if w['g'] == g]
        var_c = float(np.cov(contrib, dvs, ddof=0)[0, 1]) if len(dvs) > 2 and contrib.std() > 0 else 0.0
        corr_g = float(np.corrcoef(contrib, dqs)[0, 1]) if len(dqs) > 2 and contrib.std() > 0 and dqs.std() > 0 else None
        res[g] = {'worlds': int(nw), 'share': nw / max(1, total_w), 'mean_contrib': float(contrib.mean()),
                  'var_contrib': var_c, 'corr_contrib_dq': corr_g,
                  'mean_abs_diff_in_group': float(np.mean(np.abs(diffs_g))) if diffs_g else None,
                  'mean_diff_in_group': float(np.mean(diffs_g)) if diffs_g else None,
                  'states_with_group': int(sum(1 for r in pass_rows if any(w['g'] == g for w in r['worlds'])))}
    res['total'] = {'states': len(pass_rows), 'worlds': int(total_w), 'dv_mean': float(dvs.mean()),
                    'dv_abs_mean': float(np.abs(dvs).mean()), 'dq_abs_mean': float(np.abs(dqs).mean()),
                    'corr_dv_dq': float(np.corrcoef(dvs, dqs)[0, 1]) if len(dqs) > 2 else None,
                    'var_dv': float(dvs.var(ddof=0)),
                    'var_explained_sum': float(sum(res[g]['var_contrib'] for g in groups))}
    return res


def main():
    K = int(sys.argv[1]) if len(sys.argv) > 1 else 32
    H = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    ptq = float(sys.argv[3]) if len(sys.argv) > 3 else 0.4102546586946752
    sharp = float(sys.argv[4]) if len(sys.argv) > 4 else 1.0
    n_states = int(sys.argv[5]) if len(sys.argv) > 5 else 200
    MS.set_below_normal()
    rt = B.Runtime(torch.device('cuda'))
    grp = G.load()
    s1 = json.load(open(os.path.join(SEARCH, 'stage1_sampler_result.json'), encoding='utf-8'))
    recs = s1['records'][:n_states]
    rows = []
    for rec in recs:
        try:
            states, hist, actor, seg = reconstruct(rec)
        except Exception:
            continue
        rows.append((states[actor], seg, actor))
    print('states', len(rows), flush=True)
    a = run_pass(rt, grp, rows, K, H, ptq, sharp, 101)
    b = run_pass(rt, grp, rows, K, H, ptq, sharp, 202)
    n = min(len(a), len(b))
    a = a[:n]
    b = b[:n]
    dva = np.asarray([r['dv'] for r in a])
    dvb = np.asarray([r['dv'] for r in b])
    R = float(np.corrcoef(dva, dvb)[0, 1]) if n > 2 else None
    kprime = (K * (1.0 - R) / max(R, 1e-6)) if R is not None else None
    half = []
    for r in a:
        ws = r['worlds']
        ev = [w['diff'] for i, w in enumerate(ws) if i % 2 == 0]
        od = [w['diff'] for i, w in enumerate(ws) if i % 2 == 1]
        half.append((np.mean(ev) if ev else 0.0, np.mean(od) if od else 0.0))
    h1 = np.asarray([x[0] for x in half])
    h2 = np.asarray([x[1] for x in half])
    r_half = float(np.corrcoef(h1, h2)[0, 1]) if n > 2 and h1.std() > 0 and h2.std() > 0 else None
    sb = (2.0 * r_half / (1.0 + r_half)) if r_half is not None and r_half > -1 else None
    out = {'K': K, 'H': H, 'ptq': ptq, 'sharp': sharp, 'states': n,
           'groups_A': agg_groups(a, K), 'groups_B': agg_groups(b, K),
           'repeat_R': R, 'K_prime_for_05': kprime,
           'split_half_r_16v16': r_half, 'split_half_spearman_brown_full32': sb,
           'dv_A': [float(x) for x in dva], 'dv_B': [float(x) for x in dvb],
           'dq': [float(r['dq']) for r in a],
           'gA_contrib': {g: [float(x) for x in [sum(w['diff'] for w in r['worlds'] if w['g'] == g) / K for r in a]]
                          for g in ('both_leaf', 'mixed', 'both_terminal', 'fallback')},
           'world_kinds': {g: int(sum(1 for r in a for w in r['worlds'] if w['g'] == g))
                           for g in ('both_leaf', 'mixed', 'both_terminal', 'fallback')}}
    outp = os.path.join(HERE, 'audit_search_leaves.json')
    with open(outp, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in out.items() if k not in ('dv_A', 'dv_B', 'dq', 'gA_contrib')},
                     ensure_ascii=False, indent=1))
    print('saved', outp)


if __name__ == '__main__':
    main()
