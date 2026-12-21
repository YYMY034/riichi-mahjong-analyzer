import json
import random
import time

import numpy as np

from actions import action_to_event, event_json
from search_core import (
    TILES, TID, state_hand_ids, parse_public_history, sample_world,
    build_replayed_states,
)


def model_q_batch(model, obs_list, mask_list):
    actions, qs, ms, _ = model.react_batch(obs_list, mask_list, None)
    return qs, ms


def legal_action_from_q(q, mask):
    q = np.asarray(q, dtype=np.float32)
    m = np.asarray(mask, dtype=bool)
    qm = np.where(m, q, -1e30)
    act = int(np.argmax(qm))
    if not m[act]:
        return 45
    return act


def terminal_value(event, our_seat):
    actor = event.get('actor')
    target = event.get('target')
    if event.get('type') == 'ryukyoku':
        return 0.0
    if actor == our_seat:
        return 1.5
    if target == our_seat:
        return -1.5
    if actor == target:
        return -0.4
    return 0.0


class Trajectory:
    __slots__ = (
        'states', 'wall', 'wall_pos', 'wall_left', 'pending_reach',
        'request', 'done', 'terminal_val', 'plies', 'last_type',
        'last_actor', 'last_target', 'cand', 'world', 'cut',
    )

    def __init__(self, states, wall, wall_left, cand, world):
        self.states = states
        self.wall = wall
        self.wall_pos = 0
        self.wall_left = wall_left
        self.pending_reach = None
        self.request = None
        self.done = False
        self.terminal_val = None
        self.plies = 0
        self.last_type = None
        self.last_actor = None
        self.last_target = None
        self.cand = cand
        self.world = world
        self.cut = False


def apply_to_states(states, ev):
    s = event_json(ev)
    for st in states:
        st.update(s)


def advance(traj, our_seat):
    if traj.done:
        return
    while True:
        t = traj.last_type
        a = traj.last_actor
        if t in ('hora', 'ryukyoku'):
            if t == 'hora':
                traj.terminal_val = terminal_value({'type': 'hora', 'actor': a, 'target': traj.last_target}, our_seat)
            else:
                traj.terminal_val = 0.0
            traj.done = True
            return
        if t == 'dahai':
            if traj.pending_reach is not None and traj.pending_reach == a:
                apply_to_states(traj.states, {'type': 'reach_accepted', 'actor': int(a)})
                traj.pending_reach = None
            for o in ((a + 1) % 4, (a + 2) % 4, (a + 3) % 4):
                if o == a:
                    continue
                if traj.states[o].last_cans.can_ron_agari:
                    if o == our_seat:
                        traj.terminal_val = 1.5
                    else:
                        traj.terminal_val = -1.5 if a == our_seat else 0.0
                    traj.done = True
                    return
            if traj.wall_left <= 0 or traj.wall_pos >= len(traj.wall):
                traj.done = True
                traj.terminal_val = 0.0
                return
            nxt = (a + 1) % 4
            tile = traj.wall[traj.wall_pos]
            traj.wall_pos += 1
            traj.wall_left -= 1
            ev = {'type': 'tsumo', 'actor': int(nxt), 'pai': TILES[tile]}
            apply_to_states(traj.states, ev)
            traj.last_type = 'tsumo'
            traj.last_actor = nxt
            traj.request = nxt
            return
        if t == 'reach':
            traj.pending_reach = a
            traj.request = a
            return
        if t == 'tsumo':
            traj.request = a
            return
        if t in ('ankan', 'kakan', 'daiminkan'):
            if traj.wall_left <= 0 or traj.wall_pos >= len(traj.wall):
                traj.done = True
                traj.terminal_val = 0.0
                return
            tile = traj.wall[traj.wall_pos]
            traj.wall_pos += 1
            traj.wall_left -= 1
            ev = {'type': 'tsumo', 'actor': int(a), 'pai': TILES[tile]}
            apply_to_states(traj.states, ev)
            traj.last_type = 'tsumo'
            traj.last_actor = a
            traj.request = a
            return
        if t in ('chi', 'pon'):
            traj.request = a
            return
        return


def auto_opponents(traj, our_seat, H, max_plies):
    guard = 0
    while not traj.done and traj.request is not None and traj.request != our_seat and traj.plies < max_plies and guard < 16:
        guard += 1
        actor = int(traj.request)
        st = traj.states[actor]
        cans = st.last_cans
        if cans.can_tsumo_agari:
            ev = {'type': 'hora', 'actor': actor, 'target': actor}
            traj.last_type = 'hora'
            traj.last_actor = actor
            traj.last_target = actor
            traj.terminal_val = terminal_value(ev, our_seat)
            traj.done = True
            return
        if not cans.can_discard:
            return
        tu = st.last_self_tsumo()
        if tu is not None:
            act = TID[tu]
        else:
            th = st.tehai
            act = 0
            for b in range(34):
                if th[b] > 0:
                    act = b
                    break
        ev = action_to_event(st, act, actor)
        try:
            apply_to_states(traj.states, ev)
        except Exception:
            traj.done = True
            traj.terminal_val = 0.0
            traj.cut = True
            return
        traj.last_type = ev.get('type')
        traj.last_actor = actor
        traj.last_target = ev.get('target')
        traj.request = None
        traj.plies += 1
        advance(traj, our_seat)


def rollout_search(model, hist, current_state, q0_by_action, candidates, rng,
                   K=32, H=4, max_plies=12, sampler=None, alpha=0.5,
                   terminal_scale=1.0, fast_opponents=False):
    t0 = time.perf_counter()
    our_seat = int(hist['our_seat'])
    our_hand = state_hand_ids(current_state)
    cand_events = {c: action_to_event(current_state, c, our_seat) for c in candidates}
    total_tsumo = sum(len(x) for x in hist['draws'])
    base_wall_left = 70 - total_tsumo
    trajs = []
    t_sample = 0.0
    t_replay = 0.0
    for wi in range(K):
        tt = time.perf_counter()
        if sampler is None:
            world = sample_world(hist, our_hand, rng)
        else:
            world = sampler(hist, our_hand, rng)
        t_sample += time.perf_counter() - tt
        wall = list(world['wall'])
        rng.shuffle(wall)
        for c in candidates:
            tt = time.perf_counter()
            states, _ = build_replayed_states(hist, world['hands'], type(current_state))
            t_replay += time.perf_counter() - tt
            tr = Trajectory(states, wall, base_wall_left, c, wi)
            ev = cand_events[c]
            try:
                apply_to_states(states, ev)
            except Exception:
                tr.done = True
                tr.terminal_val = None
            tr.last_type = ev.get('type')
            tr.last_actor = int(our_seat)
            tr.last_target = ev.get('target')
            if ev.get('type') == 'ryukyoku':
                tr.done = True
                tr.terminal_val = 0.0
            else:
                advance(tr, our_seat)
                if fast_opponents:
                    auto_opponents(tr, our_seat, H, max_plies)
            trajs.append(tr)
    t_roll_start = time.perf_counter()
    n_batches = 0
    n_states = 0
    while True:
        active = []
        for tr in trajs:
            if tr.done:
                continue
            if tr.request == our_seat and tr.plies >= H - 1:
                continue
            if tr.plies >= max_plies:
                tr.done = True
                tr.terminal_val = 0.0
                tr.cut = True
                continue
            if tr.request is None:
                continue
            active.append(tr)
        if not active:
            break
        obs = []
        masks = []
        for tr in active:
            st = tr.states[tr.request]
            o, m = st.encode_obs(4, False)
            obs.append(o)
            masks.append(m)
        qs, ms = model_q_batch(model, obs, masks)
        n_batches += 1
        n_states += len(active)
        for i, tr in enumerate(active):
            act = legal_action_from_q(qs[i], masks[i])
            st = tr.states[tr.request]
            actor = tr.request
            ev = action_to_event(st, act, actor)
            try:
                apply_to_states(tr.states, ev)
            except Exception:
                tr.done = True
                tr.terminal_val = 0.0
                tr.cut = True
                continue
            tr.last_type = ev.get('type')
            tr.last_actor = actor
            tr.last_target = ev.get('target')
            tr.request = None
            tr.plies += 1
            if tr.last_type == 'ryukyoku':
                tr.done = True
                tr.terminal_val = 0.0
                advance(tr, our_seat)
            else:
                advance(tr, our_seat)
                if fast_opponents:
                    auto_opponents(tr, our_seat, H, max_plies)
    t_roll_end = time.perf_counter()
    leaf = []
    for tr in trajs:
        if tr.done or tr.plies >= max_plies or tr.request != our_seat:
            continue
        leaf.append(tr)
    leaf_vals = {}
    if leaf:
        obs = []
        masks = []
        for tr in leaf:
            st = tr.states[our_seat]
            o, m = st.encode_obs(4, False)
            obs.append(o)
            masks.append(m)
        qs, ms = model_q_batch(model, obs, masks)
        n_batches += 1
        n_states += len(leaf)
        for i, tr in enumerate(leaf):
            q = np.asarray(qs[i], dtype=np.float32)
            m = np.asarray(masks[i], dtype=bool)
            qm = np.where(m, q, -1e30)
            leaf_vals[id(tr)] = float(np.max(qm))
    vals = {}
    counts = {}
    for c in candidates:
        xs = []
        for tr in trajs:
            if tr.cand != c:
                continue
            if tr.done:
                v = tr.terminal_val
                if v is None:
                    v = float(q0_by_action.get(c, 0.0))
                v = v * terminal_scale
            elif id(tr) in leaf_vals:
                v = leaf_vals[id(tr)]
            else:
                v = float(q0_by_action.get(c, 0.0))
            xs.append(v)
        vals[c] = float(np.mean(xs)) if xs else float(q0_by_action.get(c, 0.0))
        counts[c] = len(xs)
    blended = {}
    for c in candidates:
        blended[c] = (1.0 - alpha) * float(q0_by_action.get(c, 0.0)) + alpha * vals[c]
    best = max(candidates, key=lambda c: blended[c])
    stats = {
        'total_ms': (time.perf_counter() - t0) * 1000.0,
        'sample_ms': t_sample * 1000.0,
        'replay_ms': t_replay * 1000.0,
        'rollout_ms': (t_roll_end - t_roll_start) * 1000.0,
        'leaf_ms': (time.perf_counter() - t_roll_end) * 1000.0,
        'trajs': len(trajs),
        'batches': n_batches,
        'states': n_states,
        'leaf_n': len(leaf),
        'done_terminal': sum(1 for tr in trajs if tr.done),
        'cut': sum(1 for tr in trajs if tr.cut),
        'vals': vals,
        'blended': blended,
        'best': best,
    }
    return best, stats
