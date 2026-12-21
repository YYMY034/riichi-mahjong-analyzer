import json
import os
import sys

import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import common as C
from dataset import OppDataset
from labeler import game_labels


def sanitized_events(events, actor, upto):
    out = []
    for ev in events[:upto]:
        e = dict(ev)
        t = e.get('type')
        if t == 'start_kyoku':
            th = [list(x) for x in e.get('tehais', [])]
            for s in range(len(th)):
                if s != actor:
                    th[s] = ['?'] * len(th[s])
            e['tehais'] = th
        elif t == 'tsumo':
            if int(e.get('actor', -1)) != actor:
                e['pai'] = '?'
        out.append(e)
    return out


def main():
    from libriichi.state import PlayerState
    man = json.load(open(os.path.join(C.CACHE, 'manifest.json'), encoding='utf-8'))
    entries = [e for e in man['entries'] if e['split'] == 'train' and
               os.path.isfile(os.path.join(C.CACHE, 'labels_train', e['uuid'] + '.npz'))]
    samples = []
    for e in entries:
        if len(samples) >= 100:
            break
        lp = os.path.join(C.CACHE, 'labels_train', e['uuid'] + '.npz')
        lab = np.load(lp)
        n = int(lab['event_idx'].shape[0])
        if n == 0:
            continue
        gp = os.path.join(C.TRAIN_DIR, e['uuid'] + '.jsonl')
        evs = C.read_canonical_game(gp)
        take = min(5, n)
        for k in range(take):
            samples.append((e, evs, lab, int(lab['event_idx'][k])))
        if len(samples) >= 100:
            break
    max_diff = 0.0
    checked = 0
    obs_equal = 0
    positive_masked = 0
    positive_seen4 = 0
    for e, evs, lab, eidx in samples[:100]:
        ev0 = evs[eidx]
        actor = int(ev0.get('actor', -1))
        if ev0.get('type') != 'dahai' or not (0 <= actor < 4):
            continue
        pre = evs[:eidx]
        full = PlayerState(actor)
        for ev in pre:
            full.update(json.dumps(ev, ensure_ascii=False))
        o_full, m_full = full.encode_obs(4, False)
        san = PlayerState(actor)
        for ev in sanitized_events(evs, actor, eidx):
            san.update(json.dumps(ev, ensure_ascii=False))
        o_san, m_san = san.encode_obs(4, False)
        d = float(np.max(np.abs(np.asarray(o_full) - np.asarray(o_san))))
        max_diff = max(max_diff, d)
        if d == 0.0 and np.array_equal(m_full, m_san):
            obs_equal += 1
        checked += 1
        j = int(np.where(lab['event_idx'] == eidx)[0][0])
        yw = lab['y_wait'][j]
        wm = lab['wait_mask'][j].astype(bool)
        if np.logical_and(yw.astype(bool), ~wm[None, :]).any():
            positive_masked += int(np.logical_and(yw.astype(bool), ~wm[None, :]).sum())
        positive_seen4 += int(np.logical_and(yw.astype(bool), ~wm[None, :]).sum())
    res = {
        'n_checked': checked,
        'obs_equal_full_vs_sanitized': obs_equal,
        'obs_max_abs_diff': max_diff,
        'positive_on_masked_or_seen4': int(positive_masked),
        'positive_seen4': int(positive_seen4),
        'pass': bool(checked >= 100 and obs_equal == checked and max_diff == 0.0 and
                     positive_masked == 0),
    }
    out = os.path.join(HERE, 'leak_check_result.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
