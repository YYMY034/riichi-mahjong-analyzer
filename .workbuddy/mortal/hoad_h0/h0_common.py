import ctypes
import gzip
import hashlib
import io
import json
import os
import sys
import tarfile

import numpy as np
import torch
import zstandard

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(MORTAL))
for _p in (os.path.join(MORTAL, 'oppnet_search'), os.path.join(MORTAL, 'majsoul_south'),
           os.path.join(MORTAL, 'vendored'), os.path.join(MORTAL, 'lab', 'arena'),
           os.path.join(MORTAL, 'oppnet'), os.path.join(MORTAL, 'search_mvp'), MORTAL, ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import common as C
import grp_south_net as GN
import base as B
import infer_oppnet as IO
from libriichi.state import PlayerState

TAR_JADE = os.path.join(MORTAL, 'data', 'majsoul-jade-2026.tar')
TAR_THRONE = os.path.join(MORTAL, 'data', 'majsoul-throne-2026.tar')
MANIFEST = os.path.join(MORTAL, 'oppnet', 'cache', 'manifest.json')
GRP_SOUTH = os.path.join(MORTAL, 'checkpoints', 'grp_south_ms', 'grp_south_net.pth')
SUF = '.mjai.json.zst'
BAVAZE_IDX = {'E': 0, 'S': 4}
TILES = C.TILES
TID = C.TID
AR = np.arange(46)
TERM_IDX = (0, 8, 9, 17, 18, 26)
U_RAW = np.asarray(GN.U_H3, dtype=np.float64)
canonicalize_events = C.canonicalize_events
ROOMS = {'jade': 0, 'throne': 1, 's42_ctrl': 2}


def set_below_normal():
    try:
        h = ctypes.windll.kernel32.GetCurrentProcess()
        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(h), 0x4000)
    except BaseException:
        pass


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def load_exclude():
    d = json.load(open(MANIFEST, encoding='utf-8'))
    return set(e['uuid'] for e in d['entries'])


def hash_unit(s):
    return int(hashlib.md5(s.encode('utf-8')).hexdigest()[:8], 16) % 100


def split_of(cluster):
    return 'train' if hash_unit(cluster) < 60 else 'test'


def list_tar(tar_path):
    tf = tarfile.open(tar_path, 'r:')
    out = []
    for m in tf.getmembers():
        if m.name.endswith(SUF):
            out.append((os.path.basename(m.name)[:-len(SUF)], m))
    return tf, out


def read_tar_events(tf, member):
    raw = tf.extractfile(member).read()
    txt = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(raw)).read().decode('utf-8')
    evs = []
    for line in txt.splitlines():
        line = line.strip()
        if line:
            evs.append(json.loads(line))
    return evs


def read_gz_events(path):
    evs = []
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                evs.append(json.loads(line))
    return evs


def select_members(members, exclude, n, seed):
    cand = sorted([u for u, m in members if u not in exclude])
    rng = np.random.RandomState(seed)
    idx = rng.choice(len(cand), size=min(n, len(cand)), replace=False)
    idx = sorted(idx.tolist())
    by_u = {u: m for u, m in members}
    return [cand[i] for i in idx], [by_u[cand[i]] for i in idx], len(cand)


def build_graph(device):
    runner = IO.ParasiticOppNet(os.path.join(MORTAL, 'checkpoints', 'oppnet', 'oppnet_best.pth'), device)
    return B.S42Graph(runner)


def load_grp():
    return GN.load_grp_south(GRP_SOUTH, 'cpu')


def base_id(t):
    return C.BASE_OF[int(t)]


def suit_v(base):
    if base >= 27:
        return -1, -1
    return base // 9, base % 9


def phi_all(starts, net):
    if not starts:
        return np.zeros((0, 4), dtype=np.float64)
    stage = np.array([max(0, min(7, BAVAZE_IDX.get(s['bakaze'], 0) + int(s['kyoku']) - 1)) for s in starts], dtype=np.int64)
    n = len(starts)
    honba = np.array([int(s['honba']) for s in starts], dtype=np.float64)
    kyotaku = np.array([int(s['kyotaku']) for s in starts], dtype=np.float64)
    scores = np.array([[float(x) for x in s['scores']] for s in starts], dtype=np.float64)
    oya = np.array([int(s['oya']) for s in starts], dtype=np.int64)
    st2 = np.repeat(stage, 4)
    hb2 = np.repeat(honba, 4)
    kt2 = np.repeat(kyotaku, 4)
    sc2 = np.repeat(scores, 4, axis=0)
    oy2 = np.repeat(oya, 4)
    p2 = np.tile(np.arange(4), n)
    X = GN.build_features_batch(st2, hb2, kt2, sc2, oy2, p2)
    phi, prob, pred = GN.phi_raw(net, X, U_RAW, 'cpu')
    return phi.reshape(n, 4)


def track_public(ev, public, rivers, riichi_decl):
    t = ev.get('type')
    if t == 'dahai':
        p = ev.get('pai')
        if p in TID and TID[p] < 37:
            b = base_id(TID[p])
            public[b] += 1
            a = int(ev.get('actor', -1))
            if 0 <= a < 4:
                rivers[a] |= (1 << b)
    elif t in ('chi', 'pon', 'daiminkan', 'ankan', 'kakan'):
        for p in ev.get('consumed') or []:
            if p in TID and TID[p] < 37:
                public[base_id(TID[p])] += 1
        p = ev.get('pai')
        if t in ('daiminkan', 'kakan') and p in TID and TID[p] < 37:
            public[base_id(TID[p])] += 1
    elif t == 'dora':
        p = ev.get('dora_marker')
        if p in TID and TID[p] < 37:
            public[base_id(TID[p])] += 1


def suji_ok(base, river_mask):
    s, v = suit_v(base)
    if s < 0:
        return False
    if v <= 2:
        return bool(river_mask & (1 << (base + 3)))
    if v >= 6:
        return bool(river_mask & (1 << (base - 3)))
    return bool((river_mask & (1 << (base - 3))) and (river_mask & (1 << (base + 3))))


def action_feats(is_top2, q_gap, a, public, riichi_rivers, drawn):
    base = base_id(a)
    s, v = suit_v(base)
    term = 1.0 if (base < 27 and v in (0, 8)) else 0.0
    simp = 1.0 if (base < 27 and 1 <= v <= 7) else 0.0
    hon = 1.0 if base >= 27 else 0.0
    aka = 1.0 if a >= 34 else 0.0
    genb = 1.0 if any((rm >> base) & 1 for rm in riichi_rivers) else 0.0
    suji = 1.0 if any(suji_ok(base, rm) for rm in riichi_rivers) else 0.0
    unseen = 1.0 if int(public[base]) == 0 else 0.0
    tsumo = 1.0 if (drawn is not None and drawn >= 0 and int(drawn) == int(a)) else 0.0
    it = float(is_top2)
    f = [it, float(q_gap), term, simp, hon, aka, genb, suji, unseen, tsumo,
         it * float(q_gap), it * term, it * simp, it * hon, it * aka, it * genb, it * suji,
         it * unseen, it * tsumo]
    return f


def replay_prefix(ce, j0, actor):
    sts = [PlayerState(q) for q in range(4)]
    for e in ce[:j0]:
        js = json.dumps(e, ensure_ascii=False)
        for st in sts:
            st.update(js)
    return sts[actor].encode_obs(4, False)


def opp_swap_prefix(ce, j0, actor, seed):
    sts = [PlayerState(q) for q in range(4)]
    prefix = list(ce[:j0])
    ks = -1
    for idx in range(len(prefix) - 1, -1, -1):
        if prefix[idx].get('type') == 'start_kyoku':
            ks = idx
            break
    if ks < 0:
        return None, None
    needed = [set() for _ in range(4)]
    for e in prefix[ks + 1:]:
        t = e.get('type')
        a = int(e.get('actor', -1))
        if not (0 <= a < 4):
            continue
        if t == 'dahai' and e.get('pai'):
            needed[a].add(e['pai'])
        elif t in ('chi', 'pon', 'daiminkan', 'ankan', 'kakan'):
            for x in (e.get('consumed') or []):
                needed[a].add(x)
            if e.get('pai'):
                needed[a].add(e['pai'])
    evk = dict(prefix[ks])
    th = [list(x) for x in evk['tehais']]
    others = [q for q in range(4) if q != actor]
    rng = np.random.RandomState((seed * 131 + j0 * 7 + actor) % 2147483647)
    pairs = [(q, r) for q in others for r in others if q != r]
    rng.shuffle(pairs)
    swapped = False
    for q, r in pairs:
        cq = [x for x in th[q] if x not in needed[q]]
        cr = [x for x in th[r] if x not in needed[r]]
        if not cq or not cr:
            continue
        for _ in range(10):
            X = cq[rng.randint(len(cq))]
            Y = cr[rng.randint(len(cr))]
            if X == Y:
                continue
            th[q][th[q].index(X)] = Y
            th[r][th[r].index(Y)] = X
            swapped = True
            break
        if swapped:
            break
    if not swapped:
        return None, None
    evk['tehais'] = th
    prefix[ks] = evk
    for e in prefix:
        js = json.dumps(e, ensure_ascii=False)
        for st in sts:
            st.update(js)
    return sts[actor].encode_obs(4, False)


def process_game(ce, uuid, room, graph, net, leak_budget=None):
    starts = []
    decisions = []
    k = -1
    oya = 0
    scores_start = [25000, 25000, 25000, 25000]
    riichi_acc = [0, 0, 0, 0]
    riichi_decl = [False] * 4
    rivers = [0, 0, 0, 0]
    public = [0] * 34
    own_discards = [0, 0, 0, 0]
    sts = [PlayerState(q) for q in range(4)]
    for i, ev in enumerate(ce):
        t = ev.get('type')
        if t == 'start_kyoku':
            k = len(starts)
            oya = int(ev.get('oya', 0))
            scores_start = [int(x) for x in (ev.get('scores') or [25000] * 4)]
            riichi_acc = [0, 0, 0, 0]
            riichi_decl = [False] * 4
            rivers = [0, 0, 0, 0]
            public = [0] * 34
            own_discards = [0, 0, 0, 0]
            stages = '{}{}'.format(ev.get('bakaze'), ev.get('kyoku'))
            starts.append({'bakaze': ev.get('bakaze'), 'kyoku': int(ev.get('kyoku') or 1),
                           'honba': int(ev.get('honba') or 0), 'kyotaku': int(ev.get('kyotaku') or 0),
                           'oya': oya, 'scores': list(scores_start), 'stage_s': stages})
            dm = ev.get('dora_marker')
            if dm in TID and TID[dm] < 37:
                public[base_id(TID[dm])] += 1
        elif t == 'reach_accepted':
            a = int(ev.get('actor', -1))
            if 0 <= a < 4:
                riichi_acc[a] += 1
        elif t in ('dahai', 'reach'):
            a = int(ev.get('actor', -1))
            st = sts[a]
            if 0 <= a < 4 and st.last_cans.can_discard:
                o, m = st.encode_obs(4, False)
                now = [scores_start[q] - 1000 * riichi_acc[q] for q in range(4)]
                rmasks = [rivers[q] for q in range(4) if (riichi_decl[q] or riichi_acc[q] > 0)]
                drawn = None
                try:
                    d = st.last_self_tsumo()
                    if d is not None:
                        drawn = int(d)
                except BaseException:
                    drawn = None
                act = 37 if t == 'reach' else TID.get(ev.get('pai'), 99)
                decisions.append({
                    'j0': i, 'k': k, 'actor': a, 'kind': 0 if t == 'dahai' else 1,
                    'action': act, 'tsumogiri': bool(ev.get('tsumogiri')) if t == 'dahai' else False,
                    'turn_no': own_discards[a] + 1, 'shanten': int(st.shanten),
                    'n_riichi': sum(1 for q in range(4) if riichi_decl[q]),
                    'my_score': now[a], 'max_other': max(now[q] for q in range(4) if q != a),
                    'rank': sum(1 for q in range(4) if now[q] > now[a]),
                    'meld_count': len(st.chis) + len(st.pons) + len(st.minkans) + len(st.ankans),
                    'is_oya': 1 if a == oya else 0,
                    'drawn': drawn, 'public': np.array(public, dtype=np.uint8),
                    'riichi_rivers': rmasks, 'obs': o, 'mask': np.asarray(m, dtype=bool)})
        js = json.dumps(ev, ensure_ascii=False)
        for st in sts:
            st.update(js)
        if t == 'reach':
            a = int(ev.get('actor', -1))
            if 0 <= a < 4:
                riichi_decl[a] = True
        elif t == 'dahai':
            a = int(ev.get('actor', -1))
            if 0 <= a < 4:
                own_discards[a] += 1
        track_public(ev, public, rivers, riichi_decl)
    nK = len(starts)
    phi = phi_all(starts, net)
    out = {'uuid': uuid, 'room': room, 'rows': [], 'stats': {'ord': 0, 'top1': 0, 'top2': 0, 'top3': 0,
           'crit': 0, 'crit_top1': 0, 'crit_top2': 0, 'crit_top3': 0, 'decisions': len(decisions), 'kyokus': nK},
           'leak': []}
    if not decisions:
        return out
    obs = np.stack([d['obs'] for d in decisions], axis=0)
    masks = np.stack([d['mask'] for d in decisions], axis=0)
    qrows = []
    hpools = []
    for s0 in range(0, len(decisions), 512):
        qq, hh = graph.q_np(list(obs[s0:s0 + 512]), list(masks[s0:s0 + 512]), want_h=True)
        qrows.append(np.asarray(qq, dtype=np.float32))
        hp = hh.float().mean(dim=2).to(torch.float16).cpu().numpy()
        hpools.append(hp)
    qrows = np.concatenate(qrows, axis=0)
    hpools = np.concatenate(hpools, axis=0)
    v42 = np.where(masks, qrows, -1e30).max(axis=1).astype(np.float32)
    chains = {}
    nxt = [-1] * len(decisions)
    for j, d in enumerate(decisions):
        key = (d['k'], d['actor'])
        lst = chains.get(key)
        if lst is None:
            chains[key] = [j]
        else:
            nxt[lst[-1]] = j
            lst.append(j)
    for j, d in enumerate(decisions):
        st = out['stats']
        a = d['action']
        if d['kind'] != 0 or not (0 <= a <= 36):
            continue
        st['ord'] += 1
        if d['k'] is None or d['k'] < 0 or d['k'] >= nK - 1:
            continue
        dm = masks[j] & (AR <= 36)
        nd = int(dm.sum())
        if nd < 1:
            continue
        qd = np.where(dm, qrows[j], -1e30)
        order = np.argsort(-qd)
        a1 = int(order[0])
        if a == a1:
            st['top1'] += 1
        elif nd >= 2 and a == int(order[1]):
            st['top2'] += 1
        else:
            st['top3'] += 1
        if nd < 2:
            continue
        a2 = int(order[1])
        q1 = float(qd[a1])
        q2 = float(qd[a2])
        q_gap = q1 - q2
        if q_gap < 0.35:
            st['crit'] += 1
            if a == a1:
                st['crit_top1'] += 1
            elif a == a2:
                st['crit_top2'] += 1
            else:
                st['crit_top3'] += 1
        if a != a1 and a != a2:
            continue
        is_top2 = 0 if a == a1 else 1
        nj = nxt[j]
        next_v = float(v42[nj]) if nj >= 0 else float('nan')
        dphi = float(phi[d['k'] + 1, d['actor']] - phi[d['k'], d['actor']])
        low = [1.0 if starts[d['k']]['bakaze'] == 'S' else 0.0, min(d['turn_no'], 30) / 20.0,
               d['shanten'] / 8.0, d['n_riichi'] / 4.0, (d['my_score'] - 25000.0) / 10000.0,
               1.0 if d['my_score'] < 15000 else 0.0, d['meld_count'] / 4.0, float(d['is_oya']),
               d['rank'] / 3.0, (d['my_score'] - d['max_other']) / 10000.0]
        af1 = action_feats(0, q_gap, a1, d['public'], d['riichi_rivers'], d['drawn'])
        af2 = action_feats(1, q_gap, a2, d['public'], d['riichi_rivers'], d['drawn'])
        out['rows'].append((d['k'], d['actor'], is_top2, q_gap, float(qrows[j][a]), dphi, next_v,
                            hpools[j], np.array(low, dtype=np.float32),
                            np.array(af1, dtype=np.float16), np.array(af2, dtype=np.float16),
                            d['j0'], obs[j], qrows[j], masks[j]))
    if leak_budget is not None and leak_budget[0] > 0:
        for row in out['rows']:
            if leak_budget[0] <= 0:
                break
            kk, actor, is_top2, q_gap, q_act, dphi, next_v, hp, low, af1, af2, j0, obs_o, q_o, m_o = row
            try:
                oA, mA = replay_prefix(ce, j0, actor)
                eqA = bool(np.array_equal(oA, obs_o))
                eqM = bool(np.array_equal(mA, m_o))
                oB, mB = opp_swap_prefix(ce, j0, actor, hash_unit(uuid) + 1)
                if oB is None:
                    eqB = True
                    b_skip = True
                    qd_max = 0.0
                    hd_max = 0.0
                else:
                    b_skip = False
                    eqB = bool(np.array_equal(oB, obs_o)) and bool(np.array_equal(mB, m_o))
                    qb, hb = graph.q_np([oB], [mB], want_h=True)
                    hpb = hb.float().mean(dim=2).to(torch.float16).cpu().numpy()[0]
                    qd_max = float(np.max(np.abs(qb[0] - q_o)))
                    hd_max = float(np.max(np.abs(hpb.astype(np.float32) - hp.astype(np.float32))))
                out['leak'].append({'uuid': uuid, 'j0': int(j0), 'actor': int(actor),
                                    'obs_eq_trunc': eqA, 'obs_eq_swap': eqB, 'mask_eq': eqM,
                                    'swap_skipped': b_skip, 'q_maxdiff': qd_max, 'h_maxdiff': hd_max,
                                    'pass': bool(eqA and eqB and eqM and qd_max < 5e-2 and hd_max < 5e-2)})
            except BaseException as ex:
                out['leak'].append({'uuid': uuid, 'j0': int(j0), 'error': str(ex)[:120], 'pass': False})
            leak_budget[0] -= 1
    out['rows'] = [r[:12] for r in out['rows']]
    return out


def pack_rows(games):
    uu = []
    room = []
    split = []
    ky = []
    actor = []
    top2 = []
    qgap = []
    qact = []
    dphi = []
    nextv = []
    hp = []
    low = []
    af1 = []
    af2 = []
    for g in games:
        cid = g['uuid'] if g['room'] != 2 else g['uuid'].rsplit('_', 1)[0]
        sp = split_of(cid)
        for r in g['rows']:
            uu.append(cid)
            room.append(g['room'])
            split.append(sp)
            ky.append(r[0])
            actor.append(r[1])
            top2.append(r[2])
            qgap.append(r[3])
            qact.append(r[4])
            dphi.append(r[5])
            nextv.append(r[6])
            hp.append(r[7])
            low.append(r[8])
            af1.append(r[9])
            af2.append(r[10])
    return {'uuid': uu, 'room': np.array(room, dtype=np.uint8),
            'split': np.array([0 if s == 'train' else 1 for s in split], dtype=np.uint8),
            'kyoku': np.array(ky, dtype=np.int16), 'actor': np.array(actor, dtype=np.uint8),
            'is_top2': np.array(top2, dtype=np.uint8), 'q_gap': np.array(qgap, dtype=np.float32),
            'q_actual': np.array(qact, dtype=np.float32), 'delta_phi': np.array(dphi, dtype=np.float32),
            'next_v42': np.array(nextv, dtype=np.float32),
            'hpool': np.stack(hp, axis=0).astype(np.float16) if hp else np.zeros((0, 192), dtype=np.float16),
            'low': np.stack(low, axis=0).astype(np.float32) if low else np.zeros((0, 10), dtype=np.float32),
            'af1': np.stack(af1, axis=0).astype(np.float16) if af1 else np.zeros((0, 19), dtype=np.float16),
            'af2': np.stack(af2, axis=0).astype(np.float16) if af2 else np.zeros((0, 19), dtype=np.float16)}


def save_cache(path, packed, stats):
    np.savez(path, **packed, meta=json.dumps(stats, ensure_ascii=False))
