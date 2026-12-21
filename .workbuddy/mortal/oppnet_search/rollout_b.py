import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np

import base as B
from actions import action_to_event
import search_core as SC
import sampler as SP
from scoring import KyokuInfo
import grp_pot as G

LENGTH = 8
CALL_PRI = {'hora': 0, 'pon': 1, 'daiminkan': 1, 'chi': 2}


def e_js(ev):
    return json.dumps(ev, ensure_ascii=False)


class Traj:
    __slots__ = ('states', 'info', 'wall', 'me', 'cand', 'wi', 'done', 'leaf', 'cut', 'err', 'value',
                 'plies', 'last', 'need_dora', 'terminal', 'depth', 'pending', 'hora_pts')

    def __init__(self, states, info, wall, me, cand, wi):
        self.states = states
        self.info = info
        self.wall = wall
        self.me = me
        self.cand = cand
        self.wi = wi
        self.done = False
        self.leaf = False
        self.cut = False
        self.err = False
        self.value = None
        self.plies = 0
        self.last = None
        self.need_dora = False
        self.terminal = None
        self.depth = 0
        self.pending = None
        self.hora_pts = None


def apply_ev(tr, ev):
    js = e_js(ev)
    for st in tr.states:
        st.update(js)
    tr.info.update(ev, 1000000 + tr.depth)
    tr.depth += 1
    tr.last = ev


def draw(tr, actor):
    if tr.info.tiles_left <= 0 or not tr.wall:
        return False
    tile = tr.wall.pop()
    apply_ev(tr, {'type': 'tsumo', 'actor': int(actor), 'pai': B.TILES[int(tile)]})
    return True


def rinshan(tr, actor):
    if not tr.wall:
        return False
    tile = tr.wall.pop()
    apply_ev(tr, {'type': 'tsumo', 'actor': int(actor), 'pai': B.TILES[int(tile)]})
    return True


def new_dora(tr):
    if not tr.wall:
        return False
    tile = tr.wall.pop()
    apply_ev(tr, {'type': 'dora', 'dora_marker': B.TILES[int(tile)]})
    return True


def after_order(a):
    return [(a + 1) % 4, (a + 2) % 4, (a + 3) % 4]


def kyoku_end(info, scores, has_hora, can_renchan, abortive, grp, me, phi_cur):
    scores = [int(x) for x in scores]
    kyoku = info.stage()
    honba = int(info.honba)
    kyotaku = int(info.kyotaku)
    oya = int(info.oya)
    in_renchan = False
    ended = False
    if any(s < 0 for s in scores):
        ended = True
    elif abortive:
        honba += 1
    elif not can_renchan:
        kyoku += 1
        honba = 0 if has_hora else honba + 1
    else:
        if kyoku >= LENGTH - 1 and scores[oya] >= 30000:
            top = max(range(4), key=lambda i: (scores[i], -i))
            if top == oya:
                ended = True
        if not ended:
            in_renchan = True
            honba += 1
    if not ended:
        if kyoku >= LENGTH + 4 or (kyoku >= LENGTH and not in_renchan and any(s >= 30000 for s in scores)):
            ended = True
    if ended:
        fin = scores[:]
        if kyotaku > 0:
            top = max(range(4), key=lambda i: (fin[i], -i))
            fin[top] += 1000 * kyotaku
        order = sorted(range(4), key=lambda i: (-fin[i], i))
        rk = [0] * 4
        for pos, s in enumerate(order):
            rk[s] = pos
        return B.PTS[rk[me]] - phi_cur, True
    next_oya = oya if (abortive or can_renchan) else (oya + 1) % 4
    phi, _ = G.e_pt(grp, min(kyoku, G.STAGE_DIM - 1), honba, kyotaku, scores, me, next_oya)
    return phi - phi_cur, False


def finish(tr, grp, phi_cur):
    kind = tr.terminal[0]
    info = tr.info
    scores = list(info.scores)
    if kind == 'hora':
        actor, target, pai = tr.terminal[1], tr.terminal[2], tr.terminal[3]
        st = tr.states[actor]
        uras = []
        if info.riichi_acc[actor]:
            for _ in range(len(info.doras)):
                if not tr.wall:
                    break
                uras.append(B.base_of(tr.wall.pop()))
        pt = info.score_hora(st, actor, target, pai, uras)
        if pt is None or 'deltas' not in pt:
            tr.err = True
            return
        before = scores[actor]
        scores = [x + y for x, y in zip(scores, pt['deltas'])]
        info.kyotaku = 0
        tr.hora_pts = (actor, target, int(scores[actor] - before))
        tr.value, _ = kyoku_end(info, scores, True, actor == info.oya, False, grp, tr.me, phi_cur)
        return
    if kind == 'exhaustive':
        ten = [int(tr.states[p].shanten) == 0 for p in range(4)]
        nt = sum(ten)
        if 0 < nt < 4:
            plus, minus = {1: (3000, -1000), 2: (1500, -1500), 3: (1000, -3000)}[nt]
            scores = [x + (plus if ten[p] else minus) for p, x in enumerate(scores)]
        tr.value, _ = kyoku_end(info, scores, False, ten[info.oya], False, grp, tr.me, phi_cur)
        return
    tr.value, _ = kyoku_end(info, scores, False, False, True, grp, tr.me, phi_cur)


def advance(tr):
    while True:
        ev = tr.last
        t = ev['type']
        a = int(ev['actor'])
        if t == 'reach':
            return [(a, 'reach_discard')]
        if t == 'dahai':
            reqs = [(o, 'call') for o in after_order(a) if tr.states[o].last_cans.can_act]
            if reqs:
                return reqs
            if tr.info.riichi_decl[a] and not tr.info.riichi_acc[a]:
                apply_ev(tr, {'type': 'reach_accepted', 'actor': a})
            if tr.info.tiles_left <= 0 or not tr.wall:
                tr.terminal = ('exhaustive',)
                return []
            if not draw(tr, (a + 1) % 4):
                tr.terminal = ('exhaustive',)
                return []
            continue
        if t in ('chi', 'pon'):
            return [(a, 'turn')]
        if t in ('daiminkan', 'ankan', 'kakan'):
            if t == 'kakan':
                ch = [(o, 'call') for o in after_order(a) if tr.states[o].last_cans.can_ron_agari]
                if ch:
                    return ch
            if t == 'ankan':
                if not new_dora(tr) or not rinshan(tr, a):
                    tr.terminal = ('exhaustive',)
                    return []
            else:
                if not rinshan(tr, a):
                    tr.terminal = ('exhaustive',)
                    return []
                tr.need_dora = True
            return [(a, 'turn')]
        if t == 'tsumo':
            return [(a, 'turn')]
        if t == 'dora':
            continue
        tr.err = True
        return []


def resolve_call(tr, chosen, decl_actor):
    best = None
    for o in after_order(decl_actor):
        ev = chosen.get(o)
        if ev is None or ev.get('type') == 'none':
            continue
        k = CALL_PRI.get(ev['type'], 2)
        if best is None or k < best[0]:
            best = (k, o, ev)
    if best is None:
        if tr.last['type'] == 'kakan':
            if not rinshan(tr, decl_actor):
                tr.terminal = ('exhaustive',)
                return
            tr.need_dora = True
            return
        if tr.info.riichi_decl[decl_actor] and not tr.info.riichi_acc[decl_actor]:
            apply_ev(tr, {'type': 'reach_accepted', 'actor': decl_actor})
        if tr.info.tiles_left <= 0 or not tr.wall:
            tr.terminal = ('exhaustive',)
            return
        if not draw(tr, (decl_actor + 1) % 4):
            tr.terminal = ('exhaustive',)
        return
    k, o, ev = best
    if ev['type'] == 'hora':
        tr.terminal = ('hora', int(ev['actor']), int(ev['target']), tr.last.get('pai'))
        return
    if tr.info.riichi_decl[decl_actor] and not tr.info.riichi_acc[decl_actor]:
        apply_ev(tr, {'type': 'reach_accepted', 'actor': decl_actor})
    apply_ev(tr, ev)


def apply_turn(tr, a, act):
    ev = action_to_event(tr.states[a], act, a)
    et = ev.get('type')
    if et == 'ryukyoku':
        tr.terminal = ('abortive',)
        return
    if et == 'hora':
        tr.terminal = ('hora', a, a, tr.states[a].last_self_tsumo())
        return
    if et == 'dahai':
        if tr.need_dora:
            tr.need_dora = False
            if not new_dora(tr):
                tr.terminal = ('exhaustive',)
                return
    else:
        tr.need_dora = False
    apply_ev(tr, ev)


def root_info(events):
    info = KyokuInfo()
    for i, e in enumerate(events):
        info.update(e, i)
    return info


def search(rt, grp, events, me, root_state, q0, candidates, sampler, our_hand, K, H, rng,
           ptq=1.0, max_plies=14):
    t0 = time.perf_counter()
    hist = SC.parse_public_history(events, me)
    info0 = root_info(events)
    phi_cur, _ = G.e_pt(grp, min(info0.stage(), G.STAGE_DIM - 1), info0.honba, info0.kyotaku,
                        info0.scores, me, info0.oya)
    cand_events = {c: action_to_event(root_state, int(c), int(me)) for c in candidates}
    trajs = []
    t_sample = 0.0
    t_replay = 0.0
    n_fb = 0
    for wi in range(K):
        tt = time.perf_counter()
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
            try:
                world = SP.sample_world_constrained(hist, our_hand, rng)
                SC.build_replayed_states(hist, world['hands'], B.PlayerState)
                n_fb += 1
            except Exception:
                continue
        t_sample += time.perf_counter() - tt
        for c in candidates:
            tt = time.perf_counter()
            try:
                states, _ = SC.build_replayed_states(hist, world['hands'], B.PlayerState)
            except Exception:
                continue
            t_replay += time.perf_counter() - tt
            tr = Traj(states, info0.clone(), list(world['wall']), me, c, wi)
            try:
                apply_ev(tr, cand_events[c])
            except Exception:
                tr.done = True
                tr.err = True
            trajs.append(tr)
    t_roll0 = time.perf_counter()
    n_batches = 0
    n_states = 0
    for _round in range(96):
        reqs_all = []
        leaf_tr = []
        for tr in trajs:
            if tr.done:
                continue
            try:
                reqs = advance(tr)
            except Exception:
                tr.done = True
                tr.err = True
                continue
            if tr.terminal is not None:
                tr.done = True
                try:
                    finish(tr, grp, phi_cur)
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
            n_batches += 1
            n_states += len(obs)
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
                        apply_turn(tr, a, acts_d[a][0])
                        if tr.terminal is not None:
                            tr.done = True
                            finish(tr, grp, phi_cur)
                    else:
                        if len(acts_d) == 1 and list(acts_d.values())[0][1] in ('turn', 'reach_discard'):
                            a = list(acts_d)[0]
                            apply_turn(tr, a, acts_d[a][0])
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
                            resolve_call(tr, chosen, decl)
                        if tr.terminal is not None:
                            tr.done = True
                            finish(tr, grp, phi_cur)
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
            n_batches += 1
            n_states += len(obs)
            for i, tr in enumerate(leaf_tr):
                mm = np.asarray(masks[i], dtype=bool)
                if mm.any():
                    tr.value = ptq * float(np.max(np.where(mm, q[i], -1e30)))
    t_end = time.perf_counter()
    vals = {}
    comp = {}
    for c in candidates:
        xs = []
        cnt = {'terminal': 0, 'leaf': 0, 'fallback': 0, 'dealin_me': 0, 'tsumo_me': 0, 'ron_me': 0,
               'ended': 0}
        for tr in trajs:
            if tr.cand != c:
                continue
            if tr.value is not None:
                xs.append(tr.value)
                if tr.leaf:
                    cnt['leaf'] += 1
                else:
                    cnt['terminal'] += 1
                    if tr.hora_pts is not None:
                        a, tg, _p = tr.hora_pts
                        if tg == tr.me and a != tr.me:
                            cnt['dealin_me'] += 1
                        elif a == tr.me and tg == tr.me:
                            cnt['tsumo_me'] += 1
                        elif a == tr.me:
                            cnt['ron_me'] += 1
            else:
                xs.append(ptq * float(q0[c]))
                cnt['fallback'] += 1
        vals[c] = float(np.mean(xs)) if xs else ptq * float(q0[c])
        comp[str(c)] = cnt
    stats = {'total_ms': (t_end - t0) * 1000.0,
             'sample_ms': t_sample * 1000.0, 'replay_ms': t_replay * 1000.0,
             'rollout_ms': (t_end - t_roll0) * 1000.0,
             'trajs': len(trajs), 'batches': n_batches, 'states': n_states,
             'errors': sum(1 for tr in trajs if tr.err), 'cut': sum(1 for tr in trajs if tr.cut),
             'fallback_worlds': n_fb, 'comp': comp, 'phi_cur': phi_cur}
    return vals, stats
