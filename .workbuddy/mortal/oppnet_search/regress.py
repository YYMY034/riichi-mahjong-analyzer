import glob
import json
import random
import sys
import time
import os

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np

import base as B
import shanten as S
import route_a as RA
import rollout_b as RB
import search_core as SCc
import grp_pot as GP
from scoring import KyokuInfo, hand_points

RESULTS = {}
FLAG_KEYS = ('riichi', 'double_riichi', 'ippatsu', 'haitei', 'houtei', 'rinshan', 'chankan', 'tenhou', 'chiihou')


def rec(name, ok, **info):
    RESULTS[name] = dict(info)
    RESULTS[name]['pass'] = bool(ok)
    print(('PASS ' if ok else 'FAIL ') + name + ' ' + json.dumps(info, ensure_ascii=False, default=str)[:700], flush=True)


def counts(tiles):
    c = [0] * 34
    for t in tiles:
        c[t] += 1
    return c


def test_kyoku_end():
    grp = GP.load()
    cases = [
        ('E1_dealer_loses', 'E', 1, 0, 0, 0, [25000] * 4, False, False, False, False, (1, 1, 1)),
        ('E1_nondealer_hora', 'E', 1, 0, 0, 0, [25000] * 4, True, False, False, False, (1, 0, 1)),
        ('E1_dealer_renchan', 'E', 1, 0, 0, 0, [25000] * 4, True, True, False, False, (0, 1, 0)),
        ('E1_abortive', 'E', 1, 0, 0, 0, [25000] * 4, False, False, True, False, (0, 1, 0)),
        ('S1_renchan_oya_top', 'S', 1, 0, 0, 1, [32000, 23000, 23000, 22000], True, True, False, False, (4, 1, 1)),
        ('S4_no_renchan_any_ge30k', 'S', 4, 0, 0, 1, [31000, 20000, 20000, 19000], False, False, False, True, None),
        ('S4_no_renchan_all_lt30k', 'S', 4, 0, 0, 1, [29500, 20500, 20000, 20000], False, False, False, False, (8, 1, 2)),
        ('S4_no_renchan_hora_all_lt30k', 'S', 4, 0, 0, 1, [29500, 20500, 20000, 20000], True, False, False, False, (8, 0, 2)),
        ('S4_renchan_oya_lt30k', 'S', 4, 0, 0, 1, [29000, 25000, 23000, 23000], True, True, False, False, (7, 1, 1)),
        ('S4_renchan_oya_top_ge30k', 'S', 4, 0, 0, 1, [24000, 30000, 23000, 23000], True, True, False, True, None),
        ('S4_renchan_honba3', 'S', 4, 3, 0, 1, [29000, 25000, 23000, 23000], True, True, False, False, (7, 4, 1)),
        ('S4_renchan_oya_tied_top_first_seat', 'S', 4, 0, 0, 0, [30000, 25000, 30000, 15000], True, True, False, True, None),
        ('S4_renchan_oya_tied_top_second_seat', 'S', 4, 0, 0, 2, [30000, 25000, 30000, 15000], True, True, False, False, (7, 1, 2)),
        ('E1_abortive_then_check', 'E', 1, 0, 0, 2, [25000] * 4, False, False, True, False, (0, 1, 2)),
        ('W5_renchan_stage_ge_length4', 'W', 5, 1, 0, 0, [25000] * 4, True, True, False, True, None),
        ('W4_renchan_stage_length3', 'W', 4, 1, 0, 0, [25000] * 4, True, True, False, False, (11, 2, 0)),
        ('W1_renchan_oya_top_ge30k', 'W', 1, 0, 0, 0, [32000, 23000, 20000, 15000], True, True, False, True, None),
        ('W1_renchan_oya_ge30k_not_top', 'W', 1, 0, 0, 0, [30000, 33000, 20000, 17000], True, True, False, False, (8, 1, 0)),
        ('W1_renchan_oya_lt30k', 'W', 1, 0, 0, 0, [29000, 34000, 20000, 17000], True, True, False, False, (8, 1, 0)),
        ('W1_no_renchan_any_ge30k', 'W', 1, 0, 0, 0, [31000, 22000, 20000, 17000], False, False, False, True, None),
        ('W1_no_renchan_all_lt30k', 'W', 1, 0, 0, 0, [29500, 23500, 20000, 17000], False, False, False, False, (9, 1, 1)),
        ('W4_no_renchan', 'W', 4, 2, 0, 3, [25000] * 4, False, False, False, True, None),
        ('W4_renchan_oya_top_ge30k', 'W', 4, 2, 0, 3, [23000, 23000, 23000, 31000], True, True, False, True, None),
        ('W4_renchan_oya_lt30k', 'W', 4, 2, 0, 3, [30000, 31000, 20000, 19000], True, True, False, False, (11, 3, 3)),
        ('tobi', 'E', 2, 0, 0, 1, [-1200, 35000, 33100, 33100], True, False, False, True, None),
        ('abortive_W1_after_renchain_any_ge30k', 'W', 1, 3, 0, 0, [31000, 23000, 23000, 23000], False, False, True, True, None),
        ('abortive_E3', 'E', 3, 1, 0, 2, [25000] * 4, False, False, True, False, (2, 2, 2)),
    ]
    calls = []
    orig = GP.e_pt

    def spy(net, stage, honba, kyotaku, scores, p, oya):
        calls.append((stage, honba, kyotaku, oya))
        return orig(net, stage, honba, kyotaku, scores, p, oya)

    GP.e_pt = spy
    bad = []
    vals = {}
    try:
        for name, bz, ky, hb, kt, oya, scores, has_hora, can_ren, abortive, exp_end, exp_next in cases:
            info = KyokuInfo()
            info.bakaze = bz
            info.kyoku = ky
            info.honba = hb
            info.kyotaku = kt
            info.oya = oya
            calls.clear()
            val, ended = RB.kyoku_end(info, scores, has_hora, can_ren, abortive, grp, 0, 0.0)
            got_next = (calls[-1][0], calls[-1][1], calls[-1][3]) if calls else None
            vals[name] = round(float(val), 4)
            if ended != exp_end or (exp_next is not None and got_next != exp_next):
                bad.append({'case': name, 'ended': bool(ended), 'exp_end': exp_end, 'next': got_next, 'exp_next': exp_next})
    finally:
        GP.e_pt = orig
    fin = KyokuInfo()
    fin.bakaze, fin.kyoku, fin.honba, fin.kyotaku, fin.oya = 'S', 4, 0, 3, 1
    v, ended = RB.kyoku_end(fin, [31000, 20000, 20000, 19000], False, False, False, grp, 0, 0.0)
    top_drop = RB.kyoku_end(fin, [20000, 31000, 20000, 19000], False, False, False, grp, 0, 0.0)
    rec('T6_kyoku_end_table', not bad and ended and abs(v - 6.0) < 1e-9 and abs(top_drop[0] - 4.0) < 1e-9,
        cases=len(cases), bad=bad, kyotaku_to_top=[round(float(v), 3), round(float(top_drop[0]), 3)])


def test_hand_points():
    flags0 = {k: False for k in FLAG_KEYS}
    aka = [False, False, False]
    a = counts([0, 1, 2, 2, 3, 10, 11, 12, 15, 16, 17, 22, 22])
    ptA = hand_points(a, aka, [], [], [], [], 0, 4, False, True, flags0, [], [], 1, 2, False)
    ptB = hand_points(a, aka, [], [], [], [], 0, 4, False, False, flags0, [], [], 1, 2, False)
    c = counts([1, 2, 3, 13, 14, 15, 19, 20, 23, 23])
    ptC = hand_points(c, aka, [], [31], [], [], 0, 21, False, True, flags0, [], [], 1, 1, True)
    ptD = hand_points(c, aka, [], [31], [], [], 0, 21, False, False, flags0, [20], [], 1, 1, True)
    ok = ptA is not None and ptA['han'] == 1 and ptA['fu'] == 30 and ptA['ron'] == 1000
    ok = ok and ptB is not None and ptB['han'] == 2 and ptB['fu'] == 20 and ptB['tsumo_dealer'] == 700 and ptB['tsumo_non'] == 400
    ok = ok and ptC is not None and ptC['han'] == 1 and ptC['fu'] == 30 and ptC['ron'] == 1500
    ok = ok and ptD is not None and ptD['han'] == 2 and ptD['fu'] == 30 and ptD['tsumo_dealer'] == 1000
    rec('T7_hand_points_table', ok, menzen_pinfu_ron=ptA, menzen_pinfu_tsumo=ptB, open_haku_dealer_ron=ptC,
        open_haku_dora_dealer_tsumo=ptD)


def test_risk_unit():
    wait = np.zeros((3, 34))
    ten = np.array([1.0, 0.5, 0.02])
    wait[0, 5] = 0.5
    wait[1, 7] = 0.4
    wait[2, 7] = 0.02
    score = np.array([8000.0, 4000.0, 5200.0])
    riichi = np.array([1, 0, 0])
    safe = np.zeros((3, 34))
    safe[0, 5] = 1.0
    r = RA.risk_vector(wait, ten, score, riichi, safe)
    exp5 = 0.0
    exp7 = 0.5 * (0.4 / 0.5) * 4000.0 + 0.02 * (0.02 / 0.05) * 5200.0
    m = np.zeros(46, dtype=bool)
    m[0] = m[1] = m[2] = True
    a = RA.apply_rule(np.array([1.0, 0.9, -5.0] + [-9.0] * 43), m, r, -1, 0.35, 1e-4)
    m2 = np.zeros(46, dtype=bool)
    m2[0] = m2[43] = True
    b = RA.apply_rule(np.array([1.0] + [-9.0] * 42 + [0.95] + [-9.0, -9.0]), m2, r, -1, 0.35, 1e-4)
    m3 = np.zeros(46, dtype=bool)
    m3[0] = m3[1] = True
    c = RA.apply_rule(np.array([1.0, 0.9] + [-9.0] * 44), m3, r, -1, 0.5, 1e-4)
    m4 = np.zeros(46, dtype=bool)
    m4[37] = m4[1] = True
    d = RA.apply_rule(np.array([1.0, 0.95] + [-9.0] * 35 + [0.99] + [-9.0] * 8), m4, r, None, 0.35, 1e-4)
    e = RA.apply_rule(np.array([1.0, 0.95] + [-9.0] * 35 + [0.99] + [-9.0] * 8), m4, r, 1, 0.35, 1e-4)
    m5 = np.zeros(46, dtype=bool)
    m5[5] = m5[7] = True
    big = np.zeros(34)
    big[5] = 8000.0
    g = RA.apply_rule(np.array([-9.0] * 5 + [1.0, -9.0, 0.97] + [-9.0] * 38), m5, big, -1, 0.35, 1e-4)
    h = RA.pre_check(np.array([1.0, 0.9] + [-9.0] * 44), m3, 0.5)
    i = RA.pre_check(np.array([1.0, 0.9] + [-9.0] * 44), m3, 0.05)
    j = RA.pre_check(np.array([1.0, 0.5] + [-9.0] * 44), m3, 0.5)
    k = RA.pre_check(np.array([1.0, 0.9, 0.89] + [-9.0] * 43), m, 0.35)
    l = RA.pre_check(np.array([-9.0] * 38 + [1.0] + [-9.0] * 5 + [0.95] + [-9.0]),
                     np.asarray([False] * 38 + [True] + [False] * 5 + [True] + [False]), 0.35)
    ok = abs(r[5] - exp5) < 1e-9 and abs(r[7] - exp7) < 1e-9 and r.sum() > 0
    ok = ok and a is not None and not a['changed'] and a['top1'] == 0 and a['top2'] == 1 and abs(a['gap'] - 0.1) < 1e-9
    ok = ok and b is None and c is not None and not c['changed'] and d is None
    ok = ok and e is not None and e['top1'] == 37 and e['top2'] == 1 and not e['changed']
    ok = ok and g is not None and g['changed'] and g['chosen'] == 7 and g['risk1'] == 8000.0 and g['risk2'] == 0.0
    ok = ok and h is True and i is False and j is False and k is True and l is False
    rec('T9_risk_rule_unit', ok, risk5=float(r[5]), risk7=float(r[7]), reach_case=e, swap=g)


def nm_of(st):
    return len(st.chis) + len(st.pons) + len(st.minkans) + len(st.ankans)


def lib13(sub):
    filler = next(B.TILES[i] for i in range(34) if sub[i] == 0)
    ps = B.PlayerState(0)
    ps.update(json.dumps({'type': 'start_kyoku', 'bakaze': 'E', 'dora_marker': '1p', 'kyoku': 1, 'honba': 0,
                          'kyotaku': 0, 'oya': 0, 'scores': [25000] * 4,
                          'tehais': [[B.TILES[i] for i in range(34) for _ in range(sub[i])],
                                     [filler] * 13, [filler] * 13, [filler] * 13]}))
    return int(ps.shanten)


def test_shanten_parity(n_games=12):
    man = json.load(open(os.path.join(B.IO.C.CACHE, 'manifest.json'), encoding='utf-8'))
    vals = [e for e in man['entries'] if e['split'] == 'val'][:n_games]
    bad = 0
    n = 0
    bad14 = 0
    n14 = 0
    cands = []
    for e in vals:
        evs = B.IO.C.read_canonical_game(os.path.join(B.IO.C.VAL_DIR, e['uuid'] + '.jsonl'))
        states = [B.PlayerState(p) for p in range(4)]
        for ev in evs:
            t = ev.get('type')
            hand = None
            if t == 'dahai':
                st = states[int(ev['actor'])]
                c = [int(x) for x in st.tehai]
                if sum(c) % 3 == 2:
                    hand = (c, nm_of(st), B.base_of(B.TID[ev['pai']]))
                    if hand[1] == 0:
                        cands.append(hand)
            js = json.dumps(ev, ensure_ascii=False)
            for st in states:
                st.update(js)
            if hand is not None:
                n14 += 1
                if S.after_discard(hand[0], hand[2], hand[1]) != int(states[int(ev['actor'])].shanten):
                    bad14 += 1
            for p in range(4):
                st = states[p]
                c = [int(x) for x in st.tehai]
                if sum(c) % 3 != 1 or sum(c) == 0:
                    continue
                n += 1
                if S.shanten(c, nm_of(st)) != int(st.shanten):
                    bad += 1
    rng = random.Random(7)
    rng.shuffle(cands)
    bad_min = 0
    for c, nm, pai in cands[:200]:
        lib_min = 99
        for i in range(34):
            if c[i]:
                l = list(c)
                l[i] -= 1
                lib_min = min(lib_min, lib13(l))
        if lib_min != S.shanten(c, 0):
            bad_min += 1
    rec('T8_shanten_vs_libriichi', bad == 0 and bad14 == 0 and bad_min == 0,
        states_3n1=n, mismatch_3n1=bad, states_3n2_cut=n14, mismatch_3n2_cut=bad14,
        states_3n2_min=min(200, len(cands)), mismatch_3n2_min=bad_min)


def test_sampler_conservation(n_states=60):
    from b1_check import reconstruct
    from neural_sampler import NeuralSampler
    s1 = json.load(open(os.path.join(B.SEARCH_MVP, 'stage1_sampler_result.json'), encoding='utf-8'))
    rng = random.Random(99)
    bad = 0
    n = 0
    infeas = 0
    for rec0 in s1['records'][:n_states]:
        try:
            states, hist, actor, seg = reconstruct(rec0)
        except Exception:
            continue
        our = SCc.state_hand_ids(states[actor])
        uc = SCc.unseen_counts(hist, our)
        exp = np.asarray([uc[b] + (uc[B.AKA_OF[b]] if b in B.AKA_OF else 0) for b in range(34)], dtype=np.int64)
        ns = NeuralSampler(hist, our, {'wait': np.full((3, 34), 0.05), 'tenpai': np.array([0.9, 0.5, 0.1]),
                                      'hand_exp': np.full((3, 34), 0.1)}, actor, sharp=1.0)
        for _ in range(6):
            w = ns(hist, our, rng)
            cnt = np.zeros(34, dtype=np.int64)
            for p, hand in w['hands'].items():
                if p == actor:
                    continue
                for t in hand:
                    cnt[B.base_of(int(t))] += 1
            for t in w['wall']:
                cnt[B.base_of(int(t))] += 1
            n += 1
            if not np.array_equal(cnt, exp):
                bad += 1
            try:
                SCc.build_replayed_states(hist, w['hands'], B.PlayerState)
            except Exception:
                infeas += 1
    rec('T10_sampler_conservation', bad == 0, worlds=n, count_mismatch=bad, infeasible=infeas)


def test_scorer(n_files=240):
    from probe_scoring import check_game
    files = sorted(glob.glob(os.path.join(B.ROOT, 'logs', 'paipu', 'mjai', '*.mjson')))[:n_files]
    tot = {'hora': 0, 'exact': 0, 'ura': 0, 'mismatch': 0}
    for f in files:
        try:
            rows = check_game(f)
        except BaseException:
            continue
        for ev, mine, ri, hb, grp, meta in rows:
            if grp > 1:
                continue
            tot['hora'] += 1
            log = [int(x) for x in ev.get('deltas') or []]
            if mine is not None and mine == log:
                tot['exact'] += 1
                continue
            a = int(ev['actor'])
            if mine is not None and ri and mine[a] <= log[a] and all(mine[q] >= log[q] for q in range(4) if q != a):
                tot['ura'] += 1
                continue
            tot['mismatch'] += 1
    rate = (tot['exact'] + tot['ura']) / max(1, tot['hora'])
    rec('T12_scorer_vs_majsoul', rate >= 0.99, **tot, rate=round(rate, 4))


def test_a1_repro():
    import subprocess
    p = os.path.join(B.CACHE, 'a1_eval_slope.json')
    if not os.path.isfile(p):
        rec('T13_a1_audit_reproducible', False, reason='missing')
        return
    prev = open(p, 'rb').read()
    subprocess.run([sys.executable, '-I', os.path.join(HERE, 'a1_eval.py'), 'slope'], capture_output=True, text=True)
    now = open(p, 'rb').read()
    same = prev == now
    if not same:
        open(p, 'wb').write(prev)
    rec('T13_a1_audit_reproducible', same, bytes=len(prev))


class GS:
    def __init__(self, state, events_json):
        self.state = state
        self.events_json = events_json


def audit_rows(d):
    n = d['q'].shape[0]
    q = d['q'].astype(np.float64)
    mask = d['mask'].astype(bool)
    ar = np.arange(n)
    qm = np.where(mask, q, -1e30)
    a1 = qm.argmax(1)
    qm2 = qm.copy()
    qm2[ar, a1] = -1e30
    a2 = qm2.argmax(1)
    gap = qm[ar, a1] - qm2[ar, a2]
    rt = d['reach_tile'].astype(np.int64)
    k1 = np.asarray([B.BASE_OF_AKA.get(int(x), -1) for x in a1])
    k2 = np.asarray([B.BASE_OF_AKA.get(int(x), -1) for x in a2])
    t1 = np.where(a1 <= 33, a1, np.where(a1 <= 36, k1, rt))
    t2 = np.where(a2 <= 33, a2, np.where(a2 <= 36, k2, rt))
    cand = mask[ar, a1] & mask[ar, a2] & (a1 <= 36) & (a2 <= 36)
    ten = d['ten'].astype(np.float64)
    cond = d['wait'].astype(np.float64) / np.clip(ten, 0.05, 1.0)[:, :, None]
    pe = np.where(d['opp_riichi'] > 0, 1.0, ten)
    act = d['actor'].astype(np.int64)
    safe_all = d['safe'].astype(np.float64)
    safe = np.stack([safe_all[ar, (act + k + 1) % 4] for k in range(3)], axis=1)
    risk = (pe[:, :, None] * cond * d['score'][:, :, None] * (1.0 - safe)).sum(1)
    trig = cand & (gap < 0.35)
    s1 = qm[ar, a1] - 7.717353167618446e-05 * risk[ar, np.maximum(t1, 0)]
    s2 = qm2[ar, a2] - 7.717353167618446e-05 * risk[ar, np.maximum(t2, 0)]
    ch = trig & (s2 > s1)
    return {'a1': a1, 'a2': a2, 'trig': trig, 'ch': ch, 'risk': risk, 'margin': np.abs(s1 - s2), 'gap': gap}


def engine_risk(kyoku_json, actor, pr_k):
    evs, info = RA.public_info(kyoku_json)
    ss = info.safe_sets()
    seats = [(actor + r) % 4 for r in (1, 2, 3)]
    safe = np.asarray([[1.0 if b in ss[p] else 0.0 for b in range(34)] for p in seats])
    return RA.risk_vector(pr_k['wait'], pr_k['tenpai'], pr_k['score'],
                          [1 if info.riichi_decl[p] else 0 for p in seats], safe)


def gpu_tests():
    import torch
    from engine import MortalEngine
    from actions import action_to_event, event_json
    man = json.load(open(os.path.join(B.IO.C.CACHE, 'manifest.json'), encoding='utf-8'))
    vals = [e for e in man['entries'] if e['split'] == 'val']
    dev = torch.device('cuda')
    rt = B.Runtime(dev)
    prod = MortalEngine(rt.runner.brain, rt.runner.dqn, is_oracle=False, version=4, device=dev,
                        enable_amp=False, enable_quick_eval=False, enable_rule_based_agari_guard=False, name='prod')
    sc = json.load(open(os.path.join(B.CACHE, 'a1_scale_kyoku.json'), encoding='utf-8'))
    kp = json.load(open(os.path.join(B.CACHE, 'grp_hanchan.json'), encoding='utf-8'))
    beta = 0.30 * float(kp['kappa_pt_per_1000']) / 1000.0 / float(sc['scale_with_intercept'])
    tau = 0.35
    decs = []
    n_audit = 0
    for gi, e in enumerate(vals[:40]):
        p = os.path.join(B.CACHE, 'a1', e['uuid'] + '.npz')
        if not os.path.isfile(p):
            continue
        d = np.load(p, allow_pickle=True)
        au = audit_rows(d)
        evs = B.IO.C.read_canonical_game(os.path.join(B.IO.C.VAL_DIR, e['uuid'] + '.jsonl'))
        states = [B.PlayerState(q) for q in range(4)]
        kyoku = []
        ri = 0
        for i, ev in enumerate(evs):
            t = ev.get('type')
            if t == 'start_kyoku':
                kyoku = []
            if t in ('dahai', 'reach') and states[int(ev['actor'])].last_cans.can_discard:
                a = int(ev['actor'])
                st = states[a]
                o, m = st.encode_obs(4, False)
                if ri < d['q'].shape[0] and int(d['idx'][ri]) == i:
                    tu = st.last_self_tsumo()
                    decs.append({'obs': o, 'mask': np.asarray(m, dtype=bool), 'actor': a, 'gi': gi,
                                 'kyoku': json.dumps(kyoku, ensure_ascii=False),
                                 'rtile': B.base_of(B.TID[tu]) if tu in B.TID else -1,
                                 'd': d, 'ri': ri, 'au': {k: v[ri] for k, v in au.items()}})
                    ri += 1
            kyoku.append(ev)
            js = json.dumps(ev, ensure_ascii=False)
            for s2 in states:
                s2.update(js)
        n_audit += ri
    obs = [x['obs'] for x in decs]
    masks = [x['mask'] for x in decs]
    mk = np.stack(masks).astype(bool)
    q = np.concatenate([rt.graph.q_np(obs[i:i + 256], masks[i:i + 256])[0] for i in range(0, len(obs), 256)], axis=0)
    q256, acts256 = [], []
    for i in range(0, len(obs), 256):
        a_, qv2, _, _ = prod.react_batch(list(obs[i:i + 256]), list(masks[i:i + 256]), None)
        acts256.extend(a_)
        q256.append(np.asarray(qv2, dtype=np.float64))
    q256 = np.concatenate(q256, axis=0)
    q256[~np.isfinite(q256)] = -1e30
    q4, acts4 = [], []
    for i in range(0, len(obs), 4):
        a_, qv4, _, _ = prod.react_batch(list(obs[i:i + 4]), list(masks[i:i + 4]), None)
        acts4.extend(a_)
        q4.append(np.asarray(qv4, dtype=np.float64))
    q4 = np.concatenate(q4, axis=0)
    q4[~np.isfinite(q4)] = -1e30
    a_g = np.where(mk, q, -1e30).argmax(1)
    a_256 = np.where(mk, q256, -1e30).argmax(1)
    a_4 = np.where(mk, q4, -1e30).argmax(1)
    rec('T1_s42_graph_vs_production_eager',
        float(np.abs(q - q256)[mk].max()) < 1e-3 and float((a_g == a_256).mean()) >= 0.9999
        and float((a_g == a_4).mean()) >= 0.999 and float((np.asarray(acts4) == a_g).mean()) >= 0.999,
        states=len(obs), batch256_max_abs_dq=float(np.abs(q - q256)[mk].max()),
        batch256_top1_agree=float((a_g == a_256).mean()), batch4_max_abs_dq=float(np.abs(q - q4)[mk].max()),
        batch4_top1_agree=float((a_g == a_4).mean()), batch4_action_agree=float((np.asarray(acts4) == a_g).mean()),
        batch256_action_agree=float((np.asarray(acts256) == a_g).mean()))
    h2 = rt.graph.q_np(obs[:64], masks[:64], want_h=True)[1]
    cg = rt.opp(h2)
    ce = rt.runner.opp_prefix(h2)
    dd = {k: float((cg[k].float() - ce[k].float()).abs().max()) for k in cg}
    hn = float(h2.float().abs().mean())
    var = float(cg['tenpai_prob'].float().std())
    rec('T2_oppnet_graph_vs_eager_and_live_features', max(dd.values()) == 0.0 and hn > 0.1 and var > 0.05,
        max_diff=dd, h_abs_mean=hn, tenpai_std=var)
    ex = {'rows': 0, 'risk': 0.0, 'dec_bad': 0, 'safe_bad': 0, 'cats_bad': 0, 'riichi_bad': 0, 'trig': 0, 'chg': 0}
    t0 = time.time()
    for x in decs:
        d = x['d']
        ri = x['ri']
        au = x['au']
        ex['rows'] += 1
        evs, info = RA.public_info(x['kyoku'])
        ss = info.safe_sets()
        seats = [(x['actor'] + r) % 4 for r in (1, 2, 3)]
        safe = np.asarray([[1.0 if b in ss[p] else 0.0 for b in range(34)] for p in seats])
        ex['safe_bad'] += int(not np.array_equal(safe, d['safe'][ri][seats].astype(np.float64)))
        rflag = [1 if info.riichi_decl[p] else 0 for p in seats]
        ex['riichi_bad'] += int(rflag != [int(v) for v in d['opp_riichi'][ri]])
        ex['cats_bad'] += int(B.opponent_cats(evs, x['actor']) != [int(v) for v in d['cats'][ri]])
        risk = RA.risk_vector(d['wait'][ri], d['ten'][ri], d['score'][ri], rflag, safe)
        ex['risk'] = max(ex['risk'], float(np.abs(risk - au['risk']).max()))
        plan = RA.apply_rule(d['q'][ri], x['mask'], risk, -1, tau, beta)
        if (plan is not None) != bool(au['trig']):
            ex['dec_bad'] += 1
        elif plan is not None:
            ex['trig'] += 1
            ex['chg'] += int(plan['changed'])
            if (plan['top1'], plan['top2'], plan['changed']) != (int(au['a1']), int(au['a2']), bool(au['ch'])):
                ex['dec_bad'] += 1
    ex['sec'] = round(time.time() - t0, 1)
    rec('T4_engine_logic_equals_audit', ex['dec_bad'] == 0 and ex['safe_bad'] == 0 and ex['cats_bad'] == 0
        and ex['riichi_bad'] == 0 and ex['risk'] < 1e-9 and ex['trig'] > 1000, **ex)

    def jitter(rows, single):
        o = {'rows': 0, 'q': 0.0, 'prob': 0.0, 'risk': 0.0, 'trig': 0, 'trig_bad': 0, 'dec_bad': 0,
             'max_gap_off': 0.0, 'max_margin_off': 0.0}

        def one(x, qq, prk):
            d = x['d']
            ri = x['ri']
            au = x['au']
            o['rows'] += 1
            o['q'] = max(o['q'], float(np.abs(qq[x['mask']] - d['q'][ri][x['mask']]).max()))
            o['prob'] = max(o['prob'], float(np.abs(prk['wait'] - d['wait'][ri]).max()),
                            float(np.abs(prk['tenpai'] - d['ten'][ri]).max()))
            risk = engine_risk(x['kyoku'], x['actor'], prk)
            o['risk'] = max(o['risk'], float(np.abs(risk - au['risk']).max()))
            plan = RA.apply_rule(qq, x['mask'], risk, -1, tau, beta)
            if (plan is not None) != bool(au['trig']):
                o['trig_bad'] += 1
                o['dec_bad'] += 1
                o['max_gap_off'] = max(o['max_gap_off'], abs(float(au['gap']) - tau))
                return
            if plan is not None:
                o['trig'] += 1
                if (plan['top1'], plan['top2'], plan['changed']) != (int(au['a1']), int(au['a2']), bool(au['ch'])):
                    o['dec_bad'] += 1
                    o['max_margin_off'] = max(o['max_margin_off'], float(au['margin']))

        if single:
            for x in rows:
                qq, h = rt.graph.q_np([x['obs']], [x['mask']], want_h=True)
                pr = rt.opp.probs(rt.opp(h), [B.opponent_cats(json.loads(x['kyoku']), x['actor'])])
                one(x, qq[0], {kk: pr[kk][0] for kk in ('wait', 'tenpai', 'score')})
        else:
            for c0 in range(0, len(rows) - 255, 256):
                chunk = rows[c0:c0 + 256]
                qq, h = rt.graph.q_np([x['obs'] for x in chunk], [x['mask'] for x in chunk], want_h=True)
                pr = rt.opp.probs(rt.opp(h), [B.opponent_cats(json.loads(x['kyoku']), x['actor']) for x in chunk])
                for k, x in enumerate(chunk):
                    one(x, qq[k], {kk: pr[kk][k] for kk in ('wait', 'tenpai', 'score')})
        return o

    j1 = jitter([x for x in decs if x['gi'] < 10], True)
    j256 = jitter(decs, False)
    for nm, o in (('T5_batch1_replay_vs_audit', j1), ('T5_batch256_replay_vs_audit', j256)):
        rec(nm, o['rows'] > 1000 and o['dec_bad'] <= 0.005 * o['rows'] and o['max_gap_off'] <= 0.01 and o['max_margin_off'] <= 0.01, **o)
    chal0 = RA.RouteAEngine(rt, tau, beta, enabled=False, stats_out=os.path.join(B.CACHE, 'regress_a0.json'))
    chal1 = RA.RouteAEngine(rt, tau, beta, stats_out=os.path.join(B.CACHE, 'regress_a1.json'))
    chal1b = RA.RouteAEngine(rt, tau, beta, stats_out=os.path.join(B.CACHE, 'regress_a1b.json'))
    chal2 = RA.RouteAEngine(rt, tau, 0.0, stats_out=os.path.join(B.CACHE, 'regress_a2.json'))
    outs = {0: [], 1: [], 'b': [], 2: []}
    base = []
    for e in vals[:4]:
        evs = B.IO.C.read_canonical_game(os.path.join(B.IO.C.VAL_DIR, e['uuid'] + '.jsonl'))
        states = [B.PlayerState(p) for p in range(4)]
        kyoku = []
        for ev in evs:
            if ev.get('type') == 'start_kyoku':
                kyoku = []
            if ev.get('type') in ('dahai', 'reach') and states[int(ev['actor'])].last_cans.can_discard:
                st = states[int(ev['actor'])]
                gs = GS(st, json.dumps(kyoku, ensure_ascii=False))
                o, m = st.encode_obs(4, False)
                qq, _ = rt.graph.q_np([o], [m])
                base.append(event_json(action_to_event(st, int(np.argmax(np.where(m, qq[0], -1e30))), int(ev['actor']))))
                outs[0].append(chal0.react_batch([gs])[0])
                outs[1].append(chal1.react_batch([gs])[0])
                outs['b'].append(chal1b.react_batch([gs])[0])
                outs[2].append(chal2.react_batch([gs])[0])
            kyoku.append(ev)
            js = json.dumps(ev, ensure_ascii=False)
            for s2 in states:
                s2.update(js)
    same0 = outs[0] == base
    same2 = outs[2] == base
    det = outs[1] == outs['b']
    ch1 = sum(1 for x, y in zip(outs[1], base) if x != y)
    rec('T3_rule_disabled_is_identity', same0 and same2 and det, states=len(base), disabled_equals_s42=same0,
        beta0_equals_s42=same2, deterministic=det, enabled_changed_states=ch1,
        stats_enabled_changed=chal1.stats['changed'], errors=chal1.stats['errors'] + chal2.stats['errors'],
        fallbacks=chal1.stats['fallbacks'])


PROTECTED = ('日麻记牌器增强版.py', '启动器.bat', os.path.join('.workbuddy', 'mortal', 'mortal_pipe.py'),
             os.path.join('.workbuddy', 'mortal', 'weights', 's42-inference.pth'),
             os.path.join('.workbuddy', 'mortal', 'checkpoints', 'oppnet', 'oppnet_best.pth'))


def protected_files():
    import hashlib
    floor = time.mktime((2026, 12, 19, 0, 0, 0, 0, 0, -1))
    rows = []
    ok = True
    for rel in PROTECTED:
        p = os.path.join(B.ROOT, rel)
        h = hashlib.sha256(open(p, 'rb').read()).hexdigest()
        mt = os.path.getmtime(p)
        fresh = mt > floor
        ok = ok and not fresh
        rows.append({'file': rel, 'sha256': h[:16], 'mtime': time.strftime('%Y-%m-%d %H:%M', time.localtime(mt)),
                     'modified_since_20261219': bool(fresh)})
    RESULTS['T0_protected_files_untouched'] = {'pass': ok, 'files': rows}
    print(('PASS ' if ok else 'FAIL ') + 'T0_protected_files_untouched ' + json.dumps(rows, ensure_ascii=False)[:600], flush=True)


def main():
    part = sys.argv[1] if len(sys.argv) > 1 else 'all'
    protected_files()
    if part in ('cpu', 'all'):
        test_risk_unit()
        test_hand_points()
        test_kyoku_end()
        test_shanten_parity()
        test_sampler_conservation()
        test_scorer()
        test_a1_repro()
    if part in ('gpu', 'all'):
        gpu_tests()
    ok = all(v['pass'] for v in RESULTS.values())
    RESULTS['_all_pass'] = ok
    outp = os.path.join(B.CACHE, 'regress_%s.json' % part)
    B.dump_json(RESULTS, outp)
    print('ALL_PASS' if ok else 'HAS_FAIL', outp, flush=True)
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
