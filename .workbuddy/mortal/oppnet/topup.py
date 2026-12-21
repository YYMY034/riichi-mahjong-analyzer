import io
import json
import os
import random
import sys
import tarfile
import time
import zstandard

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import common as C
import labeler as L


def main():
    mp = os.path.join(C.CACHE, 'manifest.json')
    man = json.load(open(mp, encoding='utf-8'))
    have = {e['uuid'] for e in man['entries']}
    tar_path = os.path.join(C.MORTAL, 'data', 'majsoul-jade-2026.tar')
    names = []
    tf = tarfile.open(tar_path, 'r:*')
    for m in tf.getmembers():
        if not m.isfile():
            continue
        bn = os.path.basename(m.name)
        if not bn.endswith('.mjai.json.zst'):
            continue
        uuid = bn[:-len('.mjai.json.zst')]
        if uuid not in have:
            names.append((uuid, m.name))
    rng = random.Random(777)
    rng.shuffle(names)
    need = {'val': 3, 'train': 22}
    by_name = dict(names)
    added = {'val': 0, 'train': 0}
    t0 = time.time()
    tf = tarfile.open(tar_path, 'r:*')
    idx = 0
    while any(by_name.get(n) for n in []):
        break
    for uuid, member in names:
        if added['val'] >= need['val'] and added['train'] >= need['train']:
            break
        split = 'val' if added['val'] < need['val'] else 'train'
        m = tf.getmember(member)
        raw = tf.extractfile(m).read()
        d = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(raw)).read().decode('utf-8')
        evs = [json.loads(x) for x in d.splitlines() if x.strip()]
        can = C.canonicalize_events(evs)
        try:
            lab = L.game_labels(can)
        except BaseException as ex:
            print('skip bad', uuid, str(ex)[:80], flush=True)
            continue
        if lab['n'] == 0:
            continue
        out_dir = C.VAL_DIR if split == 'val' else C.TRAIN_DIR
        with open(os.path.join(out_dir, uuid + '.jsonl'), 'w', encoding='utf-8') as f:
            for ev in can:
                f.write(json.dumps(ev, ensure_ascii=False) + '\n')
        lab_dir = os.path.join(C.CACHE, 'labels_val' if split == 'val' else 'labels_train')
        os.makedirs(lab_dir, exist_ok=True)
        np = __import__('numpy')
        np.savez(os.path.join(lab_dir, uuid + '.npz'), **{k: v for k, v in lab.items() if k != 'n'})
        man['entries'].append({'uuid': uuid, 'member': member, 'source': 'jade', 'split': split})
        added[split] += 1
        print('added', split, uuid, 'n', lab['n'], 'counts', added, flush=True)
    tf.close()
    json.dump(man, open(mp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('done', added, 'sec', round(time.time() - t0, 1))


if __name__ == '__main__':
    main()
