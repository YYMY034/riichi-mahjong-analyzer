import argparse
import json
import math
import os
import sys

import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import common as C
from model_oppnet import OppNet
from evaluate import safe_auc, safe_ap, ece_and_bins
from sklearn.metrics import roc_auc_score, average_precision_score


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ckpt', default=os.path.join(C.ROOT, '.workbuddy', 'mortal',
                                                   'checkpoints', 'oppnet', 'oppnet_best.pth'))
    ap.add_argument('--out', default=os.path.join(HERE, 'stage1_oppnet_metrics.json'))
    args = ap.parse_args()
    from libriichi.state import PlayerState
    dev = torch.device('cuda')
    model = OppNet().to(dev)
    ck = torch.load(args.ckpt, map_location='cpu', weights_only=True)
    model.load_trainable_state_dict(ck['state_dict'])
    model.eval()
    s1path = os.path.join(C.MORTAL, 'search_mvp', 'stage1_sampler_result.json')
    s1 = json.load(open(s1path, encoding='utf-8'))
    recs = s1['records']
    obs_list, actor_rows, yw_rows, yt_rows, yh_rows, yron_rows, mask_rows = [], [], [], [], [], [], []
    errors = 0
    n_states = 0
    for rec in recs:
        try:
            raw = []
            with open(rec['path'], 'rt', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        raw.append(json.loads(line))
            seg = raw[rec['start']:rec['start'] + rec['local_j']]
            evs = C.canonicalize_events(seg)
            actor = int(rec['actor'])
            states = [PlayerState(p) for p in range(4)]
            riichi = [False] * 4
            for ev in evs:
                js = json.dumps(ev, ensure_ascii=False)
                for st in states:
                    st.update(js)
                if ev.get('type') == 'reach':
                    riichi[int(ev.get('actor', 0))] = True
            o, _ = states[actor].encode_obs(4, False)
            obs_list.append(o)
            ar = []
            for rel in range(1, 4):
                seat = (actor + rel) % 4
                st = states[seat]
                ar.append([int(riichi[seat]),
                           int(len(st.chis) + len(st.pons) + len(st.minkans)),
                           int(len(st.chis) == 0 and len(st.pons) == 0 and len(st.minkans) == 0)])
            actor_rows.append(ar)
            ywr = []
            ytr = []
            yhr = []
            yrn = []
            mkr = []
            for rel in range(1, 4):
                seat = (actor + rel) % 4
                st = states[seat]
                w = np.array(st.waits, dtype=bool)
                ywr.append(w)
                ytr.append(int(st.shanten) == 0)
                yhr.append(np.clip(np.array(list(st.tehai), dtype=np.int16), 0, 3).astype(np.uint8))
                yrn.append(w & (not bool(st.at_furiten)))
                mkr.append(np.ones(34, dtype=bool))
            yw_rows.append(np.stack(ywr))
            yt_rows.append(np.array(ytr, dtype=bool))
            yh_rows.append(np.stack(yhr))
            yron_rows.append(np.stack(yrn))
            mask_rows.append(np.stack(mkr))
            n_states += 1
        except BaseException:
            errors += 1
            continue
    if not obs_list:
        print('no records')
        return
    obs = torch.from_numpy(np.stack(obs_list, axis=0)).to(dev)
    outs = {'wait': [], 'tenpai': [], 'hand': [], 'val': []}
    with torch.inference_mode():
        for i in range(0, obs.shape[0], 64):
            x = obs[i:i + 64]
            with torch.autocast('cuda', dtype=torch.bfloat16):
                out = model(x)
            for k in outs:
                outs[k].append(out[k].float().cpu().numpy())
    wait_logit = np.concatenate(outs['wait'], axis=0).astype(np.float32)
    tenpai_logit = np.concatenate(outs['tenpai'], axis=0).astype(np.float32)
    hand_logit = np.concatenate(outs['hand'], axis=0).astype(np.float32)
    val_pred = np.concatenate(outs['val'], axis=0).astype(np.float32)
    y_wait = np.asarray(yw_rows, dtype=bool)
    y_tenpai = np.asarray(yt_rows, dtype=bool)
    y_ron = np.asarray(yron_rows, dtype=bool)
    y_hand = np.asarray(yh_rows, dtype=np.float32)
    ar = np.asarray(actor_rows, dtype=np.int64)
    riichi = ar[:, :, 0].astype(bool)
    openm = ar[:, :, 1]
    menzen = ar[:, :, 2].astype(bool)
    wait_prob = 1.0 / (1.0 + np.exp(-np.clip(wait_logit, -30, 30)))
    ten_prob = 1.0 / (1.0 + np.exp(-np.clip(tenpai_logit, -30, 30)))
    hand_prob = torch.softmax(torch.from_numpy(hand_logit), dim=2).numpy()
    hand_exp = hand_prob[:, :, 1, :] + 2.0 * hand_prob[:, :, 2, :] + 3.0 * hand_prob[:, :, 3, :]
    slices = {
        'all': np.ones((n_states, 3), dtype=bool),
        'riichi': riichi,
        'open2': openm >= 2,
        'damen': menzen & (~riichi),
    }
    res = {'n_states': n_states, 'errors': errors, 'slices': {}}
    for sname, sm in slices.items():
        tile_mask = sm[:, :, None] & np.ones((n_states, 3, 34), dtype=bool)
        yy = y_wait[tile_mask]
        pr = wait_prob[tile_mask]
        o = {'n_opp': int(sm.sum()), 'n_tenpai': int((sm & y_tenpai).sum()),
             'wait_tile_auc': safe_auc(yy, pr),
             'wait_tile_ap': safe_ap(yy, pr),
             'ron_tile_auc': safe_auc(y_ron[tile_mask], pr),
             'ron_tile_ap': safe_ap(y_ron[tile_mask], pr)}
        true_rows = sm & y_tenpai & y_wait.any(axis=2)
        nt = int(true_rows.sum())
        o['topk_den'] = nt
        topk = {}
        if nt:
            wl = wait_logit[true_rows].copy()
            order = np.argsort(-wl, axis=1)
            yt = y_wait[true_rows]
            for k in (1, 3, 5, 8):
                hit = 0
                for i in range(nt):
                    if yt[i, order[i, :k]].any():
                        hit += 1
                topk[str(k)] = float(hit / nt)
        o['topk'] = topk
        t_true = y_tenpai[sm].astype(np.uint8)
        tp = ten_prob[sm]
        o['tenpai_auc'] = safe_auc(t_true, tp)
        o['tenpai_ap'] = safe_ap(t_true, tp)
        o['tenpai_ece'], bins = ece_and_bins(t_true, tp)
        o['tenpai_bins'] = bins
        o['wait_tile_ece'], wbins = ece_and_bins(yy.astype(np.float64), pr)
        o['wait_bins'] = wbins
        if sm.any():
            q = hand_exp[sm]
            q = q / np.maximum(q.sum(axis=1, keepdims=True), 1e-9)
            c = y_hand[sm]
            ll = kl = 0.0
            for i in range(q.shape[0]):
                ci = c[i]
                nz = ci > 0
                if not nz.any():
                    continue
                nhand = max(1.0, float(ci.sum()))
                qi = q[i]
                ll += float(np.sum(ci[nz] * np.log(np.maximum(qi[nz], 1e-12))))
                pi = ci / nhand
                kl += float(np.sum(pi[nz] * np.log(np.maximum(pi[nz], 1e-12) / np.maximum(qi[nz], 1e-12))))
            o['hand_ll'] = ll / q.shape[0]
            o['hand_kl'] = kl / q.shape[0]
        res['slices'][sname] = o
    res['stage1_baseline'] = s1.get('summary')
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(res['slices'], ensure_ascii=False, indent=1)[:3000])


if __name__ == '__main__':
    main()
