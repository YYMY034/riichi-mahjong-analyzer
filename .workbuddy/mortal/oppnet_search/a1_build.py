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
from scoring import KyokuInfo, hand_points, RW

OUT = os.path.join(B.CACHE, 'a1')


def ron_table(st, oya, bakaze, riichi_flag, doras, meld_red, honba, ippatsu, houtei):
    out = {}
    out_r = {}
    if st.at_furiten:
        return out, out_r
    sw = ((int(st.player_id) - int(oya)) % 4) + 1
    for t in range(34):
        if not st.waits[t]:
            continue
        for red in (False, True):
            pt = hand_points(list(st.tehai), st.akas_in_hand, st.chis, st.pons, st.minkans,
                             st.ankans, meld_red, t, red, True,
                             {'riichi': bool(riichi_flag), 'ippatsu': bool(ippatsu),
                              'houtei': bool(houtei)}, doras, [], RW[bakaze], sw,
                             int(st.player_id) == int(oya))
            if pt is None:
                continue
            v = pt['ron'] + 300 * int(honba)
            if red:
                out_r[t] = v
            else:
                out[t] = v
    return out, out_r


def build_game(path, uuid, rt):
    evs = B.read_lines(path)
    states = [B.PlayerState(p) for p in range(4)]
    info = KyokuInfo()
    kyoku = []
    decs = []
    for i, ev in enumerate(evs):
        t = ev.get('type')
        if t == 'start_kyoku':
            kyoku = []
        a = None
        kind = -1
        reach_tile = -1
        if t == 'dahai':
            a = int(ev['actor'])
            kind = 0
        elif t == 'reach':
            a = int(ev['actor'])
            kind = 1
            for j in range(i + 1, min(i + 4, len(evs))):
                if evs[j].get('type') == 'dahai' and int(evs[j]['actor']) == a:
                    reach_tile = B.base_of(B.TID[evs[j]['pai']])
                    break
        if a is not None and states[a].last_cans.can_discard:
            st = states[a]
            o, m = st.encode_obs(4, False)
            my_count = np.array([int(x) for x in st.tehai], dtype=np.int16)
            nm = len(st.chis) + len(st.pons) + len(st.minkans) + len(st.ankans)
            loss = np.zeros(34, dtype=np.int32)
            loss_r = np.zeros(34, dtype=np.int32)
            loss_ri = np.zeros(34, dtype=np.int8)
            opp_riichi = [0, 0, 0]
            opp_tenpai = [0, 0, 0]
            opp_furi = [0, 0, 0]
            opp_sh = [0, 0, 0]
            true_wait = np.zeros((3, 34), dtype=np.uint8)
            ri_flags = list(info.riichi_decl)
            for rel in range(1, 4):
                seat = (a + rel) % 4
                so = states[seat]
                opp_riichi[rel - 1] = 1 if info.riichi_decl[seat] else 0
                if int(so.shanten) == 0:
                    opp_tenpai[rel - 1] = 1
                    tbl, tbl_r = ron_table(so, info.oya, info.bakaze, ri_flags[seat], info.doras,
                                           info.meld_red[seat], info.honba, info.ippatsu[seat],
                                           info.tiles_left == 0)
                    for tt, v in tbl.items():
                        if loss[tt] == 0:
                            loss[tt] = v
                            loss_ri[tt] = 1 if ri_flags[seat] else 0
                    for tt, v in tbl_r.items():
                        if loss_r[tt] == 0:
                            loss_r[tt] = v
                opp_furi[rel - 1] = 1 if so.at_furiten else 0
                opp_sh[rel - 1] = int(so.shanten)
                true_wait[rel - 1] = np.asarray([1 if x else 0 for x in so.waits], dtype=np.uint8)
            decs.append({
                'idx': i, 'actor': a, 'kind': kind, 'reach_tile': reach_tile,
                'obs': o, 'mask': m, 'my_count': my_count, 'nm': nm,
                'loss': loss, 'loss_r': loss_r, 'loss_ri': loss_ri, 'opp_riichi': opp_riichi,
                'opp_tenpai': opp_tenpai, 'opp_furi': opp_furi, 'opp_sh': opp_sh,
                'true_wait': true_wait,
                'public': np.array(info.public, dtype=np.int16),
                'riichi_all': np.array(info.riichi_decl, dtype=np.int8),
                'safe': np.array([[1 if b in s else 0 for b in range(34)]
                                  for s in info.safe_sets()], dtype=np.int8),
                'cats': B.opponent_cats(kyoku, a),
                'tiles_left': info.tiles_left, 'stage': info.stage(),
                'honba': info.honba,
                'actual_tile': B.base_of(B.TID[ev['pai']]) if t == 'dahai' else reach_tile,
            })
        kyoku.append(ev)
        js = json.dumps(ev, ensure_ascii=False)
        for s2 in states:
            s2.update(js)
        info.update(ev, i)
    if not decs:
        return None
    n = len(decs)
    obs = np.stack([d['obs'] for d in decs], axis=0)
    mask = np.stack([d['mask'] for d in decs], axis=0).astype(bool)
    cats = np.asarray([d['cats'] for d in decs], dtype=np.int64)
    qs = []
    wait = []
    ten = []
    score = []
    hand_exp = []
    for c0 in range(0, n, 256):
        q, h = rt.graph.q_np(obs[c0:c0 + 256], mask[c0:c0 + 256], want_h=True)
        cal = rt.opp(h)
        pr = rt.opp.probs(cal, cats[c0:c0 + 256])
        qs.append(q)
        wait.append(pr['wait'])
        ten.append(pr['tenpai'])
        score.append(pr['score'])
        hand_exp.append(pr['hand_exp'])
    out = {
        'uuid': uuid, 'n': n,
        'idx': np.asarray([d['idx'] for d in decs], dtype=np.int32),
        'actor': np.asarray([d['actor'] for d in decs], dtype=np.int8),
        'kind': np.asarray([d['kind'] for d in decs], dtype=np.int8),
        'reach_tile': np.asarray([d['reach_tile'] for d in decs], dtype=np.int8),
        'actual_tile': np.asarray([d['actual_tile'] for d in decs], dtype=np.int8),
        'q': np.concatenate(qs, axis=0), 'mask': mask,
        'wait': np.concatenate(wait, axis=0), 'ten': np.concatenate(ten, axis=0),
        'score': np.concatenate(score, axis=0), 'hand_exp': np.concatenate(hand_exp, axis=0),
        'cats': cats,
        'my_count': np.stack([d['my_count'] for d in decs], axis=0),
        'nm': np.asarray([d['nm'] for d in decs], dtype=np.int8),
        'loss': np.stack([d['loss'] for d in decs], axis=0),
        'loss_r': np.stack([d['loss_r'] for d in decs], axis=0),
        'loss_ri': np.stack([d['loss_ri'] for d in decs], axis=0),
        'opp_riichi': np.asarray([d['opp_riichi'] for d in decs], dtype=np.int8),
        'opp_tenpai': np.asarray([d['opp_tenpai'] for d in decs], dtype=np.int8),
        'opp_furi': np.asarray([d['opp_furi'] for d in decs], dtype=np.int8),
        'opp_sh': np.asarray([d['opp_sh'] for d in decs], dtype=np.int8),
        'true_wait': np.stack([d['true_wait'] for d in decs], axis=0),
        'public': np.stack([d['public'] for d in decs], axis=0),
        'riichi_all': np.stack([d['riichi_all'] for d in decs], axis=0),
        'safe': np.stack([d['safe'] for d in decs], axis=0),
        'tiles_left': np.asarray([d['tiles_left'] for d in decs], dtype=np.int16),
        'stage': np.asarray([d['stage'] for d in decs], dtype=np.int8),
        'honba': np.asarray([d['honba'] for d in decs], dtype=np.int8),
    }
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    man = json.load(open(os.path.join(B.IO.C.CACHE, 'manifest.json'), encoding='utf-8'))
    vals = [e for e in man['entries'] if e['split'] == 'val']
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else len(vals)
    rt = B.Runtime(torch.device('cuda'))
    t0 = time.time()
    n = 0
    for k, e in enumerate(vals[:limit]):
        p = os.path.join(OUT, e['uuid'] + '.npz')
        if os.path.isfile(p):
            continue
        try:
            out = build_game(os.path.join(B.IO.C.VAL_DIR, e['uuid'] + '.jsonl'), e['uuid'], rt)
        except BaseException as ex:
            print('fail', e['uuid'], repr(ex)[:120], flush=True)
            continue
        if out is None:
            continue
        np.savez_compressed(p, **out)
        n += out['n']
        if (k + 1) % 10 == 0:
            print('games', k + 1, 'decisions', n, 'sec', round(time.time() - t0, 1), flush=True)
    print('done', n, 'sec', round(time.time() - t0, 1), flush=True)


if __name__ == '__main__':
    main()
