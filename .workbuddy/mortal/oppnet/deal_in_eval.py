import argparse
import glob
import json
import os
import sys

import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import common as C
import labeler as L
from model_oppnet import OppNet

DORA_IND = L.DORA_NEXT


def scan_events(events):
    from libriichi.state import PlayerState
    states = [PlayerState(p) for p in range(4)]
    oya = 0
    bakaze = 'E'
    honba = 0
    riichi = [False] * 4
    dora = []
    hits = []
    for i, ev in enumerate(events):
        t = ev.get('type')
        if t == 'start_kyoku':
            oya = int(ev.get('oya', 0))
            bakaze = ev.get('bakaze', 'E')
            honba = int(ev.get('honba', 0))
            riichi = [False] * 4
            dora = []
            dm = ev.get('dora_marker')
            if dm in C.TID and C.TID[dm] < 37:
                dora.append(C.base_of_tile(C.TID[dm]))
        elif t == 'dora':
            dm = ev.get('dora_marker')
            if dm in C.TID and C.TID[dm] < 37:
                dora.append(C.base_of_tile(C.TID[dm]))
        elif t == 'reach':
            riichi[int(ev.get('actor', -1))] = True
        elif t == 'hora':
            actor = int(ev.get('actor', -1))
            target = int(ev.get('target', -1))
            pai = ev.get('pai')
            if 0 <= actor < 4 and 0 <= target < 4 and actor != target and \
                    not riichi[actor] and pai in C.TID and C.TID[pai] < 37:
                tb = C.base_of_tile(C.TID[pai])
                w = np.zeros(34, dtype=bool)
                w[tb] = True
                m = np.ones(34, dtype=bool)
                deltas = ev.get('deltas')
                if deltas and int(deltas[target]) < 0:
                    score = float(-int(deltas[target]))
                    legal = w
                else:
                    try:
                        legal, score, lv = L.opponent_value_and_legal(
                            states[actor], actor, oya, bakaze, riichi[actor],
                            dora, honba, w, m)
                    except BaseException:
                        legal = np.zeros(34, dtype=bool)
                        score = 0.0
                if score >= 5200.0 and bool(legal.any()):
                    didx = None
                    for j in range(i - 1, -1, -1):
                        evj = events[j]
                        if evj.get('type') == 'start_kyoku':
                            break
                        if evj.get('type') == 'dahai' and \
                                int(evj.get('actor', -1)) == target and \
                                evj.get('pai') == pai:
                            didx = j
                            break
                    if didx is not None:
                        rel = (actor - target) % 4
                        hits.append({'event_idx': int(didx), 'winner_rel': int(rel),
                                     'tile': int(tb), 'score': float(score),
                                     'actor': actor, 'target': target, 'pai': pai})
        js = json.dumps(ev, ensure_ascii=False)
        for st in states:
            st.update(js)
    return hits


def obs_at_events(events, event_idxs):
    from libriichi.state import PlayerState
    states = [PlayerState(p) for p in range(4)]
    want = set(int(x) for x in event_idxs)
    out = {}
    for i, ev in enumerate(events):
        if i in want and ev.get('type') == 'dahai':
            actor = int(ev.get('actor', -1))
            if 0 <= actor < 4 and states[actor].last_cans.can_discard:
                o, _ = states[actor].encode_obs(4, False)
                out[i] = o
        js = json.dumps(ev, ensure_ascii=False)
        for st in states:
            st.update(js)
    return out


def collect_from_events(events, uuid, source):
    try:
        hits = scan_events(events)
    except BaseException:
        return []
    if not hits:
        return []
    obs_map = {}
    try:
        obs_map = obs_at_events(events, [h['event_idx'] for h in hits])
    except BaseException:
        return []
    out = []
    for h in hits:
        o = obs_map.get(h['event_idx'])
        if o is None:
            continue
        h2 = dict(h)
        h2['obs'] = o
        h2['uuid'] = uuid
        h2['source'] = source
        out.append(h2)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ckpt', default=os.path.join(C.ROOT, '.workbuddy', 'mortal',
                                                   'checkpoints', 'oppnet', 'oppnet_best.pth'))
    ap.add_argument('--out', default=os.path.join(HERE, 'deal_in_result.json'))
    ap.add_argument('--max-paipu', type=int, default=2000)
    args = ap.parse_args()
    man = json.load(open(os.path.join(C.CACHE, 'manifest.json'), encoding='utf-8'))
    val_entries = [e for e in man['entries'] if e['split'] == 'val' and
                   os.path.isfile(os.path.join(C.CACHE, 'labels_val', e['uuid'] + '.npz'))]
    items = []
    seen_uuid = set()
    for e in val_entries:
        u = e['uuid']
        seen_uuid.add(u)
        evs = C.read_canonical_game(os.path.join(C.VAL_DIR, u + '.jsonl'))
        items.extend(collect_from_events(evs, u, 'val'))
    pp = sorted(glob.glob(os.path.join(C.ROOT, 'logs', 'paipu', 'mjai', '*.mjson')))
    pp = pp[:args.max_paipu]
    for p in pp:
        u = os.path.basename(p)[:-len('.mjson')]
        if u in seen_uuid:
            continue
        try:
            evs = []
            with open(p, 'rt', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        evs.append(json.loads(line))
            evs = C.canonicalize_events(evs)
        except BaseException:
            continue
        items.extend(collect_from_events(evs, u, 'paipu'))
    print('deal-in items', len(items), 'val', sum(1 for x in items if x['source'] == 'val'),
          'paipu', sum(1 for x in items if x['source'] == 'paipu'), flush=True)
    if not items:
        return
    dev = torch.device('cuda')
    model = OppNet().to(dev)
    ck = torch.load(args.ckpt, map_location='cpu', weights_only=True)
    model.load_trainable_state_dict(ck['state_dict'])
    model.eval()
    temps = ck.get('calibration') or {}
    wt = float(temps.get('wait_temp', 1.0))
    tt = float(temps.get('tenpai_temp', 1.0))
    obs_all = torch.from_numpy(np.stack([x['obs'] for x in items])).to(dev)
    wait_list = []
    ten_list = []
    with torch.inference_mode():
        for i in range(0, len(items), 64):
            x = obs_all[i:i + 64]
            with torch.autocast('cuda', dtype=torch.bfloat16):
                out = model(x)
            wp = torch.sigmoid(out['wait'].float() / max(1e-3, wt)).cpu().numpy()
            tp = torch.sigmoid(out['tenpai'].float() / max(1e-3, tt)).cpu().numpy()
            wait_list.append(wp)
            ten_list.append(tp)
    wait_prob = np.concatenate(wait_list, axis=0)
    ten_prob = np.concatenate(ten_list, axis=0)
    ranks = []
    hits = {1: 0, 3: 0, 5: 0, 8: 0}
    win_wait = []
    win_ten = []
    max_ten = []
    vals = []
    for i, it in enumerate(items):
        risk = wait_prob[i].max(axis=0)
        t = int(it['tile'])
        order = np.argsort(-risk)
        rank = int(np.where(order == t)[0][0]) + 1
        ranks.append(rank)
        for k in hits:
            if rank <= k:
                hits[k] += 1
        wr = int(it['winner_rel']) - 1
        win_wait.append(float(wait_prob[i, wr, t]))
        win_ten.append(float(ten_prob[i, wr]))
        max_ten.append(float(ten_prob[i].max()))
        vals.append(float(it['score']))
    n = len(items)
    res = {
        'n': n,
        'source_counts': {s: int(sum(1 for x in items if x['source'] == s))
                          for s in ('val', 'paipu')},
        'rank_stats': {'default': None},
        'topk_hit_rate': {str(k): hits[k] / n for k in hits},
        'mean_rank': float(np.mean(ranks)),
        'median_rank': float(np.median(ranks)),
        'mean_win_wait_prob': float(np.mean(win_wait)),
        'mean_win_tenpai_prob': float(np.mean(win_ten)),
        'mean_max_tenpai_prob': float(np.mean(max_ten)),
        'mean_score': float(np.mean(vals)),
        'tile_true_rank_hist': {str(k): int(sum(1 for r in ranks if r == k))
                                for k in range(1, 35)},
        'items': [{k: it[k] for k in ('uuid', 'source', 'event_idx',
                                      'winner_rel', 'tile', 'score')} for it in items],
    }
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k not in ('items', 'tile_true_rank_hist')},
                     ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
