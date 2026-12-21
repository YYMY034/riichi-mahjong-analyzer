import concurrent.futures
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import common as C
import labeler as L


def process_one(e):
    src = C.TRAIN_DIR if e['split'] == 'train' else C.VAL_DIR
    gp = os.path.join(src, e['uuid'] + '.jsonl')
    if not os.path.isfile(gp):
        return {'ok': False, 'uuid': e['uuid'], 'split': e['split'], 'err': 'missing game'}
    try:
        evs = C.read_canonical_game(gp)
        d = L.game_labels(evs)
    except BaseException as ex:
        return {'ok': False, 'uuid': e['uuid'], 'split': e['split'], 'err': str(ex)[:240]}
    if d['n'] == 0:
        return {'ok': False, 'uuid': e['uuid'], 'split': e['split'], 'err': 'zero samples'}
    out_dir = os.path.join(C.CACHE, 'labels_train' if e['split'] == 'train' else 'labels_val')
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, e['uuid'] + '.npz')
    np.savez(out, **{k: v for k, v in d.items() if k != 'n'})
    ten = d['y_tenpai'] == 1
    return {
        'ok': True, 'uuid': e['uuid'], 'split': e['split'], 'n': int(d['n']),
        'tenpai_obs': int(d['y_tenpai'].sum()), 'wait_pos': int(d['y_wait'].sum()),
        'ron_pos': int(d['y_ron'].sum()),
        's_all': int(d['n'] * 3), 's_riichi': int(d['opp_riichi'].sum()),
        's_open2': int((d['opp_open'] >= 2).sum()),
        's_damen': int(((d['y_tenpai'] == 1) & (d['opp_menzen'] == 1) &
                        (d['opp_riichi'] == 0)).sum()),
        'val_sum': float(d['y_val'][ten].sum()) if ten.any() else 0.0,
        'val_n': int(ten.sum()),
        'val_pos': int((d['y_val'][ten] > 0).sum()) if ten.any() else 0,
    }


def main():
    manifest = json.load(open(os.path.join(C.CACHE, 'manifest.json'), encoding='utf-8'))
    entries = manifest['entries']
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    stats = {
        'train_games': 0, 'val_games': 0, 'train_samples': 0, 'val_samples': 0,
        'bad': [], 'tenpai_obs': 0, 'wait_pos': 0, 'ron_pos': 0,
        'val_pos': 0, 'slices': {'all': 0, 'riichi': 0, 'open2': 0, 'damen': 0},
        'val_mean': 0.0, 'val_n': 0, 'workers': workers,
    }
    t0 = time.time()
    done = 0
    with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(process_one, e) for e in entries]
        for fut in concurrent.futures.as_completed(futs):
            r = fut.result()
            done += 1
            if not r['ok']:
                stats['bad'].append({'uuid': r['uuid'], 'split': r['split'], 'err': r['err']})
            else:
                sp = r['split']
                stats[sp + '_games'] += 1
                stats[sp + '_samples'] += r['n']
                stats['tenpai_obs'] += r['tenpai_obs']
                stats['wait_pos'] += r['wait_pos']
                stats['ron_pos'] += r['ron_pos']
                stats['slices']['all'] += r['s_all']
                stats['slices']['riichi'] += r['s_riichi']
                stats['slices']['open2'] += r['s_open2']
                stats['slices']['damen'] += r['s_damen']
                if sp == 'val':
                    stats['val_pos'] += r['val_pos']
                    stats['val_mean'] += r['val_sum']
                    stats['val_n'] += r['val_n']
            if done % 250 == 0:
                print('labels', done, '/', len(entries), 'sec', round(time.time() - t0, 1),
                      'train_samples', stats['train_samples'], 'val_samples', stats['val_samples'])
    if stats['val_n']:
        stats['val_mean'] = stats['val_mean'] / stats['val_n']
    stats['elapsed_s'] = round(time.time() - t0, 1)
    with open(os.path.join(C.HERE, 'label_summary.json'), 'w', encoding='utf-8') as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)
    print(json.dumps(stats, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
