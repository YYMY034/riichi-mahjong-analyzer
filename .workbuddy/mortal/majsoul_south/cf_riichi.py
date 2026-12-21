import argparse
import glob
import json
import math
import os
import random
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.dirname(HERE)
OPP = os.path.join(MORTAL, 'oppnet_search')
SEARCH = os.path.join(MORTAL, 'search_mvp')
for _p in (HERE, OPP, SEARCH, MORTAL, os.path.join(MORTAL, 'lab', 'arena'), os.path.join(MORTAL, 'vendored')):
    if _p not in sys.path:
        sys.path.append(_p)

import numpy as np

import ms_scoring as MS
import grp_south_net as GN
from scoring import KyokuInfo as _KyokuInfo

BAVAZE_IDX = {'E': 0, 'S': 4, 'W': 8, 'N': 12}
LENGTH = 8


RESCUE = {'n': 0}


def _seq_only(c, win, i, ryan):
    while i < 34 and c[i] == 0:
        i += 1
    if i == 34:
        return ryan
    if i >= 27:
        return False
    if c[i] >= 1 and i % 9 <= 6 and c[i + 1] >= 1 and c[i + 2] >= 1:
        c[i] -= 1
        c[i + 1] -= 1
        c[i + 2] -= 1
        r = ryan or (win == i and i % 9 <= 5) or (win == i + 2 and i % 9 >= 1)
        if _seq_only(c, win, i, r):
            return True
        c[i] += 1
        c[i + 1] += 1
        c[i + 2] += 1
    return False


def _pinfu_ok(eq, win, round_wind, seat_wind):
    for pt in range(34):
        if eq[pt] < 2:
            continue
        if pt >= 31:
            continue
        if pt == round_wind - 1 or pt == seat_wind - 1:
            continue
        c = list(eq)
        c[pt] -= 2
        if _seq_only(c, win, 0, False):
            return True
    return False


def rescue_pinfu(info, st, actor, target, pai):
    import base as B
    from scoring import deltas_from_points, RW
    if len(st.chis) + len(st.pons) + len(st.minkans) > 0:
        return None
    if pai not in B.TID:
        return None
    win = B.base_of(B.TID[pai])
    eq = [int(x) for x in st.tehai]
    eq[win] += 1
    if sum(eq) != 14:
        return None
    sw = ((actor - info.oya) % 4) + 1
    if not _pinfu_ok(eq, win, RW[info.bakaze], sw):
        return None
    dealer = (actor == info.oya)
    pt = {'han': 1, 'fu': 30, 'yakuman': 0, 'ron': 1500 if dealer else 1000,
          'tsumo_dealer': 500, 'tsumo_non': 0, 'base': 480 if dealer else 240,
          'names': ['平和']}
    pt['deltas'] = deltas_from_points(pt, actor, target, True, dealer, info.oya, info.honba, info.kyotaku)
    RESCUE['n'] += 1
    return pt


class KyokuInfoS(_KyokuInfo):
    def reset(self):
        super().reset()
        self.tsumo_all = 0

    def update(self, ev, idx):
        if ev.get('type') == 'tsumo':
            self.tsumo_all = int(getattr(self, 'tsumo_all', 0)) + 1
        super().update(ev, idx)


def log(msg):
    sys.stderr.write('[cfriichi] %s\n' % msg)
    sys.stderr.flush()


def stage_to_bakaze_kyoku(stage):
    if stage < 4:
        return 'E', stage + 1
    if stage < 8:
        return 'S', stage - 4 + 1
    if stage < 12:
        return 'W', stage - 8 + 1
    return 'N', stage - 12 + 1


def collect_roots(args):
    import torch
    from libriichi.arena import OneVsThree
    from libriichi.state import PlayerState
    MS.set_below_normal()
    device = torch.device('cuda')
    log_dir = args.log_dir
    if os.path.isdir(log_dir):
        shutil.rmtree(log_dir)
    os.makedirs(log_dir, exist_ok=True)
    w = os.path.join(MORTAL, 'weights', 's42-inference.pth')
    chal = MS.load_s42(w, device, 's42_a')
    champ = MS.load_s42(w, device, 's42_b')
    env = OneVsThree(disable_progress_bar=True, log_dir=log_dir, length=8)
    t0 = time.time()
    env.py_vs_py(challenger=chal, champion=champ, seed_start=(args.seed_start, 0x5A17), seed_count=args.n_seeds)
    files = sorted(glob.glob(os.path.join(log_dir, '*.json.gz')))
    log('collected games=%d %.1fs' % (len(files), time.time() - t0))
    roots = []
    for fi, p in enumerate(files):
        cs = MS.SPLIT_SEAT.get(os.path.basename(p).split('_')[-1].split('.')[0])
        if cs is None:
            continue
        try:
            g = MS.read_log(p)
        except BaseException:
            continue
        evs = g['events']
        sts = [PlayerState(q) for q in range(4)]
        for i, ev in enumerate(evs):
            t = ev.get('type')
            if t in ('dahai', 'reach'):
                a = int(ev.get('actor', -1))
                if a == cs and sts[a].last_cans.can_discard and sts[a].last_cans.can_riichi:
                    roots.append({'file': p, 'fi': fi, 'i0': i, 'me': cs})
            js = json.dumps(ev, ensure_ascii=False)
            for st in sts:
                st.update(js)
    log('roots=%d' % len(roots))
    return roots


def prepare_roots(args, roots, rt, grpnet, u_raw):
    import base as B
    import search_core as SC
    import rollout_b as RB
    import shanten as S
    from scoring import hand_points, RW
    from libriichi.state import PlayerState
    from actions import action_to_event
    from libriichi.state import PlayerState as PS
    ev_cache = {}
    preps = []
    obs_root, mask_root, obs_r, mask_r = [], [], [], []
    for r in roots:
        p = r['file']
        if p not in ev_cache:
            ev_cache[p] = MS.read_log(p)['events']
        evs = ev_cache[p]
        me = r['me']
        i0 = r['i0']
        hist_events = evs[:i0]
        info0 = KyokuInfoS()
        for j, e in enumerate(hist_events):
            info0.update(e, j)
        sts_true = [PS(q) for q in range(4)]
        for e in hist_events:
            js = json.dumps(e, ensure_ascii=False)
            for st in sts_true:
                st.update(js)
        hands = [SC.state_hand_ids(sts_true[q]) for q in range(4)]
        hist = SC.parse_public_history(hist_events, me)
        states0, _ = SC.build_replayed_states(hist, {q: hands[q] for q in range(4)}, PS)
        hist_r = SC.parse_public_history(hist_events + [{'type': 'reach', 'actor': me}], me)
        states_r, _ = SC.build_replayed_states(hist_r, {q: hands[q] for q in range(4)}, PS)
        o0, m0 = states0[me].encode_obs(4, False)
        orr, mr = states_r[me].encode_obs(4, False)
        obs_root.append(o0)
        mask_root.append(np.asarray(m0, dtype=bool))
        obs_r.append(orr)
        mask_r.append(np.asarray(mr, dtype=bool))
        preps.append({'r': r, 'evs_len': len(evs), 'hist_events': hist_events, 'hands': hands,
                      'info0': info0, 'states0': states0, 'states_r': states_r, 'hist': hist})
    q_root = []
    q_r = []
    for i in range(0, len(preps), 512):
        qq, _ = rt.graph.q_np(obs_root[i:i + 512], mask_root[i:i + 512])
        q_root.append(qq)
        qq, _ = rt.graph.q_np(obs_r[i:i + 512], mask_r[i:i + 512])
        q_r.append(qq)
    q_root = np.concatenate(q_root, axis=0)
    q_r = np.concatenate(q_r, axis=0)
    ar = np.arange(46)
    out = []
    for k, pr in enumerate(preps):
        r = pr['r']
        me = r['me']
        info0 = pr['info0']
        hands = pr['hands']
        qr = np.asarray(q_root[k], dtype=np.float64)
        mr = mask_root[k]
        qm = np.where(mr, qr, -1e30)
        a1 = int(np.argmax(qm))
        qr2 = np.asarray(q_r[k], dtype=np.float64)
        mr2 = mask_r[k]
        xmask = mr2 & (ar <= 36)
        if not xmask.any():
            continue
        x = int(np.argmax(np.where(xmask, qr2, -1e30)))
        b2mask = mr & (ar != 37)
        if not b2mask.any():
            continue
        y2 = int(np.argmax(np.where(b2mask, qr, -1e30)))
        st0 = pr['states0'][me]
        ev_discard = action_to_event(st0, x, me)
        ev_b2 = action_to_event(st0, y2, me)
        hands_after = {q: list(hands[q]) for q in range(4)}
        if x not in hands_after[me]:
            continue
        hands_after[me].remove(x)
        hist_after = SC.parse_public_history(pr['hist_events'] + [ev_discard], me)
        states_after, _ = SC.build_replayed_states(hist_after, hands_after, PS)
        st_a = states_after[me]
        waits = [t for t in range(34) if st_a.waits[t]]
        flags0 = {'riichi': False, 'double_riichi': False, 'ippatsu': False, 'haitei': False, 'houtei': False,
                  'rinshan': False, 'chankan': False, 'tenhou': False, 'chiihou': False}
        sw = ((me - info0.oya) % 4) + 1
        pts = []
        has_yaku = False
        for t in waits:
            pt = hand_points(list(st_a.tehai), st_a.akas_in_hand, st_a.chis, st_a.pons, st_a.minkans,
                             st_a.ankans, info0.meld_red[me], t, False, True, flags0, info0.doras, [],
                             RW[info0.bakaze], sw, me == info0.oya)
            if pt is not None:
                has_yaku = True
                pts.append(int(pt['ron']))
        mute_pts = max(pts) if pts else 0
        own14 = [0] * 34
        for t in hands[me]:
            own14[B.base_of(t)] += 1
        live = 0
        for t in waits:
            live += max(0, 4 - int(info0.public[t]) - own14[t])
        unseen = SC.unseen_counts(pr['hist'], hands[me])
        for q in range(4):
            if q == me:
                continue
            for t in hands[q]:
                unseen[int(t)] -= 1
        pops = []
        evs_full = ev_cache[r['file']]
        for e in evs_full[r['i0'] + 1:]:
            t = e.get('type')
            if t in ('end_kyoku', 'start_kyoku', 'end_game'):
                break
            if t == 'tsumo':
                tid = B.TID.get(e.get('pai'))
                if tid is not None:
                    pops.append(int(tid))
            elif t == 'dora':
                tid = B.TID.get(e.get('dora_marker'))
                if tid is not None:
                    pops.append(int(tid))
        bad = False
        for t in pops:
            unseen[t] -= 1
            if unseen[t] < 0:
                bad = True
                break
        if bad or any(xv < 0 for xv in unseen):
            continue
        extra = SC.counts_to_tiles(unseen)
        turn = 1 + sum(1 for e in pr['hist']['events'] if e.get('type') == 'dahai' and int(e.get('actor', -1)) == me)
        stage = info0.stage()
        rk_now = MS.rank_of(info0.scores)[me]
        sc_me = int(info0.scores[me])
        if sc_me < 15000:
            state_bucket = 'low_lt15000'
        elif rk_now == 0:
            state_bucket = 'lead'
        else:
            state_bucket = 'close'
        stage_bucket = 'east' if stage < 4 else ('s12' if stage < 6 else 's34')
        if not has_yaku:
            pts_bucket = 'no_yaku'
        elif mute_pts <= 2000:
            pts_bucket = 'le2000'
        elif mute_pts <= 5200:
            pts_bucket = '2600_5200'
        else:
            pts_bucket = 'ge7700'
        if live >= 6:
            shape_bucket = 'good_ge6'
        elif live == 5:
            shape_bucket = 'mid_5'
        else:
            shape_bucket = 'bad_le4'
        if turn <= 6:
            turn_bucket = 'early_le6'
        elif turn <= 12:
            turn_bucket = 'mid_7_12'
        else:
            turn_bucket = 'late_ge13'
        opp_ri = 'any' if any(info0.riichi_decl[q] for q in range(4) if q != me) else 'none'
        st_ev = {'type': 'dahai', 'actor': me, 'pai': B.TILES[x],
                 'tsumogiri': bool(st0.last_self_tsumo() == B.TILES[x])}
        phi_c, _, _ = GN.phi_raw(grpnet, GN.build_features(stage, info0.honba, info0.kyotaku, info0.scores,
                                                           info0.oya, me)[None, :], u_raw)
        out.append({
            'id': len(out), 'game': r['fi'], 'me': me, 'x': x, 'y2': y2, 's42_riichi': bool(a1 == 37),
            'ev_discard': ev_discard, 'ev_b2': ev_b2, 'hands': hands, 'info0': info0,
            'hist': pr['hist'], 'pops': pops, 'extra': extra, 'phi_cur': float(phi_c[0]),
            'meta': {'yaku': 'has_yaku' if has_yaku else 'no_yaku', 'mute_pts': pts_bucket, 'mute_pts_max': int(mute_pts),
                     'wait_shape': shape_bucket, 'live_waits': int(live), 'turn': int(turn), 'turn_bucket': turn_bucket,
                     'stage': int(stage), 'stage_bucket': stage_bucket, 'state_bucket': state_bucket,
                     'opp_riichi': opp_ri, 'root_waits': waits},
        })
    log('prepared roots=%d skipped=%d' % (len(out), len(preps) - len(out)))
    return out


def make_world(rng):
    import base as B
    import search_core as SC
    pool = SC.counts_to_tiles(SC.full_counts())
    rng.shuffle(pool)
    hands = [pool[13 * p:13 * p + 13] for p in range(4)]
    dm = pool[52]
    wall = pool[53:]
    rng.shuffle(wall)
    return {'hands': hands, 'dora_marker': dm, 'wall': wall}


class Run:
    __slots__ = ('tr', 'root', 'branch', 'me', 'done', 'U', 'ended', 'err', 'cut', 'P', 'Escore',
                 'me_win', 'me_dealin', 'later_riichi', 'broke_tenpai', 'wait_changed', 'had_next',
                 'worlds', 'kyoku_k', 'max_depth', 'rank', 'final_score')


def make_run(root, branch, mode, wall):
    import rollout_b as RB
    me = root['me']
    from libriichi.state import PlayerState
    import search_core as SC
    sts, _ = SC.build_replayed_states(root['hist'], {q: root['hands'][q] for q in range(4)}, PlayerState)
    wall = list(wall)
    tr = RB.Traj(sts, root['info0'].clone(), wall, me, branch, root['id'])
    run = Run()
    run.tr = tr
    run.root = root
    run.branch = branch
    run.me = me
    run.done = False
    run.U = None
    run.ended = False
    run.err = False
    run.cut = False
    run.P = None
    run.Escore = None
    run.me_win = False
    run.me_dealin = False
    run.later_riichi = False
    run.broke_tenpai = False
    run.wait_changed = False
    run.had_next = False
    run.kyoku_k = 0
    run.max_depth = 900
    run.rank = None
    run.final_score = None
    if mode == 'hanchan':
        w2 = random.Random(991000 + root['id'])
        run.worlds = [make_world(w2) for _ in range(16)]
    else:
        run.worlds = None
    try:
        if branch == 'A':
            RB.apply_ev(tr, {'type': 'reach', 'actor': me})
            RB.apply_ev(tr, root['ev_discard'])
        elif branch == 'B1':
            RB.apply_ev(tr, root['ev_discard'])
        else:
            RB.apply_ev(tr, root['ev_b2'])
    except Exception:
        run.done = True
        run.err = True
        if os.environ.get('CF_DEBUG') == '1':
            import traceback
            log('ERR-mkrun root=%d branch=%s: %s' % (root['id'], branch, traceback.format_exc()[-900:]))
    return run


def finish_kyoku(tr, me, u_raw):
    import base as B
    kind = tr.terminal[0]
    info = tr.info
    scores = list(info.scores)
    has_hora = False
    can_renchan = False
    abortive = False
    me_win = False
    me_dealin = False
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
            pt = rescue_pinfu(info, st, actor, target, pai)
        if pt is None or 'deltas' not in pt:
            return None
        scores = [x + y for x, y in zip(scores, pt['deltas'])]
        info.kyotaku = 0
        has_hora = True
        can_renchan = (actor == info.oya)
        me_win = (actor == me)
        me_dealin = (target == me and actor != me)
    elif kind == 'exhaustive':
        ten = [int(tr.states[p].shanten) == 0 for p in range(4)]
        nt = sum(ten)
        if 0 < nt < 4:
            plus, minus = {1: (3000, -1000), 2: (1500, -1500), 3: (1000, -3000)}[nt]
            scores = [x + (plus if ten[p] else minus) for p, x in enumerate(scores)]
        can_renchan = ten[info.oya]
    else:
        abortive = True
    stage = info.stage()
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
        stage += 1
        honba = 0 if has_hora else honba + 1
    else:
        if stage >= LENGTH - 1 and scores[oya] >= 30000:
            top = max(range(4), key=lambda i: (scores[i], -i))
            if top == oya:
                ended = True
        if not ended:
            in_renchan = True
            honba += 1
    if not ended:
        if stage >= LENGTH + 4 or (stage >= LENGTH and not in_renchan and any(s >= 30000 for s in scores)):
            ended = True
    if ended:
        fin = scores[:]
        if kyotaku > 0:
            top = max(range(4), key=lambda i: (fin[i], -i))
            fin[top] += 1000 * kyotaku
        rk = MS.rank_of(fin)
        U = float(u_raw[rk[me]]) + (float(fin[me]) - 25000.0) / 1000.0
        return True, U, None, me_win, me_dealin, rk[me], int(fin[me])
    next_oya = oya if (abortive or can_renchan) else (oya + 1) % 4
    return False, None, (stage, honba, kyotaku, scores, next_oya), me_win, me_dealin, None, None


def on_terminal(run, grpnet, u_raw, mode):
    import base as B
    import rollout_b as RB
    tr = run.tr
    res = finish_kyoku(tr, run.me, u_raw)
    if res is None:
        if os.environ.get('CF_DEBUG') == '1':
            kind = tr.terminal[0]
            extra = ''
            if kind == 'hora':
                a, tg, pai = tr.terminal[1], tr.terminal[2], tr.terminal[3]
                st = tr.states[a]
                extra = 'actor=%s target=%s pai=%s tehai=%s waits=%s riichi_acc=%s riichi_decl=%s' % (
                    a, tg, pai, [int(x) for x in st.tehai], [i for i in range(34) if st.waits[i]],
                    tr.info.riichi_acc[a], tr.info.riichi_decl[a])
            log('ERR-fin root=%d branch=%s kind=%s %s' % (run.root['id'], run.branch, tr.terminal, extra))
        run.done = True
        run.err = True
        return
    ended, U, next_state, me_win, me_dealin, rk, fin = res
    run.me_win = run.me_win or me_win
    run.me_dealin = run.me_dealin or me_dealin
    if ended:
        run.U = U
        run.ended = True
        run.rank = rk
        run.final_score = fin
        run.done = True
        return
    if mode == 'kyoku':
        stage, honba, kyotaku, scores, next_oya = next_state
        x = GN.build_features(stage, honba, kyotaku, scores, next_oya, run.me)
        phi, prob, pred = GN.phi_raw(grpnet, x[None, :], u_raw)
        run.U = float(phi[0])
        run.P = prob[0]
        run.Escore = float(pred[0])
        run.done = True
        return
    run.kyoku_k += 1
    if run.kyoku_k > len(run.worlds):
        run.done = True
        run.cut = True
        return
    w = run.worlds[run.kyoku_k - 1]
    stage, honba, kyotaku, scores, next_oya = next_state
    bk, ky = stage_to_bakaze_kyoku(stage)
    wall = list(w['wall'])
    dm = wall.pop()
    start_ev = {'type': 'start_kyoku', 'bakaze': bk, 'dora_marker': B.TILES[dm], 'kyoku': ky,
                'honba': honba, 'kyotaku': kyotaku, 'oya': next_oya, 'scores': [int(s) for s in scores],
                'tehais': [[B.TILES[t] for t in w['hands'][p]] for p in range(4)]}
    sts = [B.PlayerState(p) for p in range(4)]
    js = json.dumps(start_ev, ensure_ascii=False)
    for st in sts:
        st.update(js)
    info = KyokuInfoS()
    info.update(start_ev, 0)
    tr2 = RB.Traj(sts, info, wall, run.me, run.branch, run.root['id'])
    run.tr = tr2
    run.max_depth = 900
    if not RB.draw(tr2, next_oya):
        tr2.terminal = ('exhaustive',)


def simulate(rt, grpnet, u_raw, roots, branches, mode, rng_seed):
    import base as B
    import rollout_b as RB
    from actions import action_to_event
    import shanten as S
    runs = []
    for root in roots:
        wrng = random.Random(rng_seed + root['id'] * 7919)
        extra_shuf = list(root['extra'])
        wrng.shuffle(extra_shuf)
        wall0 = extra_shuf + list(reversed(root['pops']))
        for b in branches:
            runs.append(make_run(root, b, mode, wall0))
    n_rounds = 0
    t0 = time.time()
    while True:
        active = [r for r in runs if not r.done]
        if not active:
            break
        n_rounds += 1
        if n_rounds > 4000:
            for r in active:
                r.done = True
                r.cut = True
            break
        reqs_all = []
        for r in active:
            tr = r.tr
            try:
                tr.info.tiles_left = max(0, 70 - int(getattr(tr.info, 'tsumo_all', 0)))
                reqs = RB.advance(tr)
            except Exception:
                r.done = True
                r.err = True
                if os.environ.get('CF_DEBUG') == '1':
                    import traceback
                    log('ERR-adv root=%d branch=%s: %s' % (r.root['id'], r.branch, traceback.format_exc()[-1600:]))
                continue
            if tr.terminal is not None:
                on_terminal(r, grpnet, u_raw, mode)
                continue
            if not reqs:
                r.done = True
                r.err = True
                if os.environ.get('CF_DEBUG') == '1':
                    log('ERR-noreqs root=%d branch=%s last=%s' % (r.root['id'], r.branch, str(tr.last)[:200]))
                continue
            if tr.depth > r.max_depth:
                r.done = True
                r.cut = True
                continue
            reqs_all.append((r, reqs))
        if not reqs_all:
            continue
        obs, masks, meta = [], [], []
        for r, reqs in reqs_all:
            for (a, k) in reqs:
                o, m = r.tr.states[a].encode_obs(4, False)
                obs.append(o)
                masks.append(np.asarray(m, dtype=bool))
                meta.append((r, a, k))
        qs = []
        for i in range(0, len(obs), 512):
            qq, _ = rt.graph.q_np(obs[i:i + 512], masks[i:i + 512])
            qs.append(qq)
        q = np.concatenate(qs, axis=0) if qs else np.zeros((0, 46))
        by_run = {}
        for i, (r, a, k) in enumerate(meta):
            mm = masks[i]
            act = int(np.argmax(np.where(mm, q[i], -1e30)))
            by_run.setdefault(id(r), []).append((a, k, act))
        for r, reqs in reqs_all:
            tr = r.tr
            lst = by_run.get(id(r), [])
            try:
                for (a, k, act) in lst:
                    if a == r.me and r.branch in ('B1', 'B2'):
                        r.had_next = True
                        if tr.info.riichi_decl[r.me] or tr.info.riichi_acc[r.me]:
                            pass
                        elif k == 'turn':
                            cnt = [int(x) for x in tr.states[r.me].tehai]
                            nm = len(tr.states[r.me].chis) + len(tr.states[r.me].pons) + len(tr.states[r.me].minkans) + len(tr.states[r.me].ankans)
                            sh = int(S.shanten(cnt, nm))
                            if sh > 0:
                                r.broke_tenpai = True
                            if act == 37:
                                r.later_riichi = True
                if len(lst) == 1 and lst[0][1] in ('turn', 'reach_discard'):
                    a, k, act = lst[0]
                    RB.apply_turn(tr, a, act)
                else:
                    decl = int(tr.last['actor'])
                    chosen = {}
                    if tr.last['type'] == 'kakan':
                        for a, k, act in lst:
                            ev = action_to_event(tr.states[a], act, a)
                            if ev.get('type') == 'hora':
                                chosen[a] = ev
                    else:
                        for a, k, act in lst:
                            chosen[a] = action_to_event(tr.states[a], act, a)
                    RB.resolve_call(tr, chosen, decl)
                if tr.terminal is None:
                    for (a, k, act) in lst:
                        if a == r.me and r.branch in ('B1', 'B2') and k == 'turn':
                            st = tr.states[r.me]
                            if sum(int(x) for x in st.tehai) % 3 == 1:
                                try:
                                    if int(st.shanten) == 0:
                                        ws = set(i for i in range(34) if st.waits[i])
                                        if ws and ws != set(r.root['meta']['root_waits']):
                                            r.wait_changed = True
                                except Exception:
                                    pass
                    if r.branch in ('B1', 'B2') and tr.info.riichi_decl[r.me] and not r.later_riichi and tr.last.get('type') == 'reach':
                        r.later_riichi = True
                if tr.terminal is not None:
                    on_terminal(r, grpnet, u_raw, mode)
            except Exception as _ex:
                r.done = True
                r.err = True
                if os.environ.get('CF_DEBUG') == '1':
                    import traceback
                    log('ERR root=%d branch=%s round=%d: %s' % (r.root['id'], r.branch, n_rounds, traceback.format_exc()[-800:]))
        if n_rounds % 20 == 0:
            done = sum(1 for r in runs if r.done)
            log('round %d done=%d/%d %.1fs' % (n_rounds, done, len(runs), time.time() - t0))
    log('sim done mode=%s runs=%d rounds=%d %.1fs' % (mode, len(runs), n_rounds, time.time() - t0))
    return runs


def paired_stats(diffs):
    n = len(diffs)
    if n == 0:
        return {'n': 0, 'mean': 0.0, 'sd': 0.0, 'se': 0.0, 'z': 0.0, 'p': 1.0, 'ci95': [0.0, 0.0]}
    m = sum(diffs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in diffs) / (n - 1)) if n > 1 else 0.0
    se = sd / math.sqrt(n) if n else 0.0
    z = m / se if se > 0 else 0.0
    p = 2.0 * (1.0 - 0.5 * (1.0 + math.erf(abs(z) / math.sqrt(2.0))))
    ci = [m - 1.96 * se, m + 1.96 * se] if se > 0 else [m, m]
    return {'n': n, 'mean': m, 'sd': sd, 'se': se, 'z': z, 'p': p, 'ci95': ci}


def cluster_stats(rows, key):
    by_game = {}
    for r in rows:
        by_game.setdefault(r['game'], []).append(r[key])
    diffs = [sum(v) / len(v) for v in by_game.values()]
    st = paired_stats(diffs)
    st['n_games'] = len(diffs)
    st['n_roots'] = len(rows)
    return st


def build_records(roots, runs, mode):
    by_root = {}
    for run in runs:
        d = by_root.setdefault(run.root['id'], {})
        d[run.branch] = run
    recs = []
    for root in roots:
        d = by_root.get(root['id'], {})
        rec = {'id': root['id'], 'game': root['game'], 'me': root['me'], 's42_riichi': root['s42_riichi'],
               'meta': root['meta'], 'phi_cur': root['phi_cur']}
        for b in ('A', 'B1', 'B2'):
            run = d.get(b)
            if run is None:
                continue
            rec[b] = {'U': run.U, 'err': run.err, 'cut': run.cut, 'ended': run.ended,
                      'P': list(run.P) if run.P is not None else None, 'Escore': run.Escore,
                      'me_win': run.me_win, 'me_dealin': run.me_dealin,
                      'later_riichi': run.later_riichi, 'broke_tenpai': run.broke_tenpai,
                      'wait_changed': run.wait_changed, 'had_next': run.had_next,
                      'rank': run.rank, 'final_score': run.final_score}
        ok1 = ('A' in rec and 'B1' in rec and rec['A']['U'] is not None and rec['B1']['U'] is not None
               and not rec['A']['err'] and not rec['B1']['err'])
        ok2 = ('A' in rec and 'B2' in rec and rec['A']['U'] is not None and rec['B2']['U'] is not None
               and not rec['A']['err'] and not rec['B2']['err'])
        rec['ok1'] = bool(ok1)
        rec['ok2'] = bool(ok2)
        if ok1:
            rec['dU1'] = rec['A']['U'] - rec['B1']['U']
        if ok2:
            rec['dU2'] = rec['A']['U'] - rec['B2']['U']
        if ok1 and rec['A']['P'] is not None and rec['B1']['P'] is not None:
            rec['dP4_1'] = rec['A']['P'][3] - rec['B1']['P'][3]
            rec['dP1_1'] = rec['A']['P'][0] - rec['B1']['P'][0]
            rec['dE_1'] = rec['A']['Escore'] - rec['B1']['Escore']
        if ok2 and rec['A']['P'] is not None and rec['B2']['P'] is not None:
            rec['dP4_2'] = rec['A']['P'][3] - rec['B2']['P'][3]
            rec['dP1_2'] = rec['A']['P'][0] - rec['B2']['P'][0]
            rec['dE_2'] = rec['A']['Escore'] - rec['B2']['Escore']
        recs.append(rec)
    return recs


def summarize(recs, n_games, mode):
    out = {'mode': mode, 'n_games': n_games, 'n_roots': len(recs), 'rescue_n': RESCUE['n']}
    ok1 = [r for r in recs if r.get('ok1')]
    ok2 = [r for r in recs if r.get('ok2')]
    out['ok1'] = len(ok1)
    out['ok2'] = len(ok2)
    out['s42_riichi_rate'] = sum(1 for r in recs if r['s42_riichi']) / max(1, len(recs))
    out['dU1'] = cluster_stats(ok1, 'dU1')
    out['dU2'] = cluster_stats(ok2, 'dU2')
    for k in ('dP4_1', 'dP1_1', 'dE_1'):
        v = [r for r in ok1 if k in r]
        if v:
            out[k] = cluster_stats(v, k)
    for k in ('dP4_2', 'dP1_2', 'dE_2'):
        v = [r for r in ok2 if k in r]
        if v:
            out[k] = cluster_stats(v, k)
    slices = {}
    dims = {'yaku': 'yaku', 'mute_pts': 'mute_pts', 'wait_shape': 'wait_shape', 'turn': 'turn_bucket',
            'stage': 'stage_bucket', 'score_state': 'state_bucket', 'opp_riichi': 'opp_riichi'}
    for dname, mkey in dims.items():
        buckets = sorted(set(r['meta'][mkey] for r in recs))
        for b in buckets:
            sub1 = [r for r in ok1 if r['meta'][mkey] == b]
            sub2 = [r for r in ok2 if r['meta'][mkey] == b]
            allb = [r for r in recs if r['meta'][mkey] == b]
            entry = {'n': len(allb), 's42_riichi_rate': sum(1 for r in allb if r['s42_riichi']) / max(1, len(allb))}
            if sub1:
                entry['dU1'] = cluster_stats(sub1, 'dU1')
                v = [r for r in sub1 if 'dP4_1' in r]
                if v:
                    entry['dP4_1'] = cluster_stats(v, 'dP4_1')
            if sub2:
                entry['dU2'] = cluster_stats(sub2, 'dU2')
            slices['%s:%s' % (dname, b)] = entry
    out['slices'] = slices
    bflags = {}
    for b in ('B1', 'B2'):
        sub = [r for r in recs if b in r and r[b].get('had_next')]
        n = max(1, len(sub))
        bflags[b] = {'n_with_next_decision': len(sub),
                     'later_riichi_rate': sum(1 for r in sub if r[b]['later_riichi']) / n,
                     'broke_tenpai_rate': sum(1 for r in sub if r[b]['broke_tenpai']) / n,
                     'wait_changed_rate': sum(1 for r in sub if r[b]['wait_changed']) / n}
    out['branch_b_flags'] = bflags
    rate = {}
    for b in ('A', 'B1', 'B2'):
        sub = [r for r in recs if b in r and r[b]['U'] is not None]
        rate[b] = {'n': len(sub), 'win_rate': sum(1 for r in sub if r[b]['me_win']) / max(1, len(sub)),
                   'dealin_rate': sum(1 for r in sub if r[b]['me_dealin']) / max(1, len(sub)),
                   'err_rate': sum(1 for r in recs if b in r and r[b]['err']) / max(1, len(recs)),
                   'cut_rate': sum(1 for r in recs if b in r and r[b]['cut']) / max(1, len(recs))}
    out['branch_outcomes'] = rate
    if mode == 'kyoku':
        f = len(recs) / max(1, n_games)
        ub = {}
        for key in ('dU1', 'dU2'):
            vals = [r[key] for r in recs if key in r]
            if vals:
                ub[key] = {'f_per_hanchan': f,
                           'future_info_bound_per_hanchan': f * (sum(max(-v, 0.0) for v in vals) / len(vals)),
                           'future_info_bound_per_hanchan_alt': f * (sum(max(v, 0.0) for v in vals) / len(vals))}
        out['upper_bounds'] = ub
        sig = {}
        for dname, mkey in dims.items():
            buckets = sorted(set(r['meta'][mkey] for r in recs))
            tot1 = 0.0
            tot2 = 0.0
            det = {}
            for b in buckets:
                sub1 = [r for r in ok1 if r['meta'][mkey] == b]
                sub2 = [r for r in ok2 if r['meta'][mkey] == b]
                if not sub1:
                    continue
                st1 = cluster_stats(sub1, 'dU1')
                st2 = cluster_stats(sub2, 'dU2') if sub2 else None
                nb = len(sub1)
                d = {'n': nb, 'mean_dU1': st1['mean'], 'ci1': st1['ci95'], 'mean_dU2': st2['mean'] if st2 else None,
                     'ci2': st2['ci95'] if st2 else None}
                det[b] = d
                if st1['ci95'][1] < 0.0:
                    tot1 += (nb / max(1, n_games)) * (-st1['mean'])
                if st2 and st2['ci95'][1] < 0.0:
                    tot2 += (nb / max(1, n_games)) * (-st2['mean'])
            sig[dname] = {'bound_B1_per_hanchan': tot1, 'bound_B2_per_hanchan': tot2, 'buckets': det}
        out['significant_slice_bounds'] = sig
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--n-seeds', type=int, default=220)
    ap.add_argument('--seed-start', type=int, default=150000)
    ap.add_argument('--max-roots', type=int, default=0)
    ap.add_argument('--hanchan-roots', type=int, default=400)
    ap.add_argument('--out', default=os.path.join(HERE, 'cf_riichi_result.json'))
    ap.add_argument('--log-dir', default=os.path.join(HERE, 'cf_riichi_logs'))
    ap.add_argument('--grp', default=os.path.join(MORTAL, 'checkpoints', 'grp_south_ms', 'grp_south_net.pth'))
    ap.add_argument('--roots-cache', default=os.path.join(HERE, 'cf_riichi_roots.json'))
    ap.add_argument('--skip-collect', action='store_true')
    args = ap.parse_args()
    import torch
    import base as B
    import grp_pot as G
    MS.set_below_normal()
    rt = B.Runtime(torch.device('cuda'))
    grpnet = GN.load_grp_south(args.grp, 'cpu')
    u_raw = np.asarray(GN.U_H3, dtype=np.float64)
    t0 = time.time()
    if args.skip_collect and os.path.isfile(args.roots_cache):
        raw_roots = json.load(open(args.roots_cache, encoding='utf-8'))
        n_games = len(set(r['fi'] for r in raw_roots)) if raw_roots else 0
    else:
        raw_roots = collect_roots(args)
        with open(args.roots_cache, 'w', encoding='utf-8') as f:
            json.dump(raw_roots, f, ensure_ascii=False)
        n_games = len(set(r['fi'] for r in raw_roots))
    log('raw roots=%d games=%d' % (len(raw_roots), n_games))
    roots = prepare_roots(args, raw_roots, rt, grpnet, u_raw)
    if args.max_roots and len(roots) > args.max_roots:
        roots = roots[:args.max_roots]
    log('prepared=%d elapsed=%.1fs' % (len(roots), time.time() - t0))
    runs = simulate(rt, grpnet, u_raw, roots, ('A', 'B1', 'B2'), 'kyoku', 1234567)
    recs = build_records(roots, runs, 'kyoku')
    sumk = summarize(recs, n_games, 'kyoku')
    log('kyoku mode done elapsed=%.1fs' % (time.time() - t0))
    south_roots = [r for r in roots if r['meta']['stage'] >= 4]
    rng = random.Random(424242)
    if len(south_roots) > args.hanchan_roots:
        pick = set(r['id'] for r in rng.sample(south_roots, args.hanchan_roots))
    else:
        pick = set(r['id'] for r in south_roots)
    hroots = [r for r in roots if r['id'] in pick]
    log('hanchan subset roots=%d' % len(hroots))
    hruns = simulate(rt, grpnet, u_raw, hroots, ('A', 'B1', 'B2'), 'hanchan', 7654321)
    hrecs = build_records(hroots, hruns, 'hanchan')
    sumh = summarize(hrecs, n_games, 'hanchan')
    by_k = {r['id']: r for r in recs}
    cross = []
    for r in hrecs:
        k = by_k.get(r['id'])
        if k is None:
            continue
        row = {'id': r['id'], 'game': r['game']}
        for key in ('dU1', 'dU2'):
            if key in r and key in k:
                row['h_' + key] = r[key]
                row['phi_' + key] = k[key]
        for b in ('A', 'B1', 'B2'):
            if b in r and r[b]['rank'] is not None:
                row[b + '_rank'] = r[b]['rank']
                row[b + '_fin'] = r[b]['final_score']
        cross.append(row)
    csum = {'n': len(cross)}
    for key in ('dU1', 'dU2'):
        xs = [c['phi_' + key] for c in cross if ('phi_' + key) in c and ('h_' + key) in c]
        ys = [c['h_' + key] for c in cross if ('phi_' + key) in c and ('h_' + key) in c]
        if len(xs) > 2:
            csum[key] = {'n': len(xs), 'mean_phi': sum(xs) / len(xs), 'mean_hanchan': sum(ys) / len(ys),
                         'corr': float(np.corrcoef(xs, ys)[0, 1]),
                         'mae': sum(abs(a - b) for a, b in zip(xs, ys)) / len(xs),
                         'hanchan_mean_se': paired_stats(ys)['se'], 'hanchan_p': paired_stats(ys)['p']}
    for b, tag in (('A', 'B1'), ('A', 'B2')):
        rows = [c for c in cross if (b + '_rank') in c and (tag + '_rank') in c]
        if rows:
            p4 = [(1 if c[b + '_rank'] == 3 else 0) - (1 if c[tag + '_rank'] == 3 else 0) for c in rows]
            p1 = [(1 if c[b + '_rank'] == 0 else 0) - (1 if c[tag + '_rank'] == 0 else 0) for c in rows]
            bust = [(1 if c[b + '_fin'] < 0 else 0) - (1 if c[tag + '_fin'] < 0 else 0) for c in rows]
            csum['P4_%s_vs_%s' % (b, tag)] = paired_stats(p4)
            csum['P1_%s_vs_%s' % (b, tag)] = paired_stats(p1)
            csum['bust_%s_vs_%s' % (b, tag)] = paired_stats(bust)
    out = {'config': vars(args), 'kyoku_mode': sumk, 'hanchan_mode': sumh, 'cross_calibration': csum,
           'records_kyoku': recs, 'records_hanchan': hrecs, 'cross_rows': cross,
           'elapsed_s': round(time.time() - t0, 1)}
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    log('saved %s elapsed=%.1fs' % (args.out, time.time() - t0))
    for k in ('dU1', 'dU2', 'dP4_1', 'dP1_1', 'dE_1'):
        if k in sumk:
            st = sumk[k]
            log('KYOKU %-6s mean=%+.4f ci=[%+.4f,%+.4f] p=%.4f n_roots=%d n_games=%d' % (
                k, st['mean'], st['ci95'][0], st['ci95'][1], st['p'], st['n_roots'], st['n_games']))
    log('KYOKU s42_riichi_rate=%.3f ok1=%d ok2=%d upper=%s' % (
        sumk['s42_riichi_rate'], sumk['ok1'], sumk['ok2'], json.dumps(sumk.get('upper_bounds'))[:300]))
    log('HANCHAN ' + json.dumps({k: (round(v, 4) if isinstance(v, float) else v)
                                 for k, v in (sumh.get('dU1') or {}).items()})[:300])


if __name__ == '__main__':
    main()
