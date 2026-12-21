import io
import json
import os
import random
import tarfile
import time
import sys
import zstandard

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import common as C


def list_members(tar_path, prefix):
    tf = tarfile.open(tar_path, 'r:*')
    names = []
    for m in tf.getmembers():
        if not m.isfile():
            continue
        bn = os.path.basename(m.name)
        if not bn.endswith('.mjai.json.zst'):
            continue
        uuid = bn[:-len('.mjai.json.zst')]
        names.append((uuid, m.name))
    tf.close()
    return names


def main():
    os.makedirs(C.TRAIN_DIR, exist_ok=True)
    os.makedirs(C.VAL_DIR, exist_ok=True)
    os.makedirs(C.META_DIR, exist_ok=True)
    rng = random.Random(20261218)
    t0 = time.time()
    jade_tar = os.path.join(C.MORTAL, 'data', 'majsoul-jade-2026.tar')
    throne_tar = os.path.join(C.MORTAL, 'data', 'majsoul-throne-2026.tar')
    jade = list_members(jade_tar, 'majsoul-jade-2026')
    throne = list_members(throne_tar, 'majsoul-throne-2026')
    print('tar members jade', len(jade), 'throne', len(throne), 'sec', round(time.time() - t0, 2))
    rng.shuffle(jade)
    rng.shuffle(throne)
    val_jade = jade[:200]
    val_throne = throne[:100]
    val_uuids = set(x[0] for x in val_jade + val_throne)
    train_jade = [x for x in jade[200:] if x[0] not in val_uuids][:2800]
    train_throne = [x for x in throne[100:] if x[0] not in val_uuids][:1200]
    entries = []
    for uuid, member in val_jade:
        entries.append({'uuid': uuid, 'member': member, 'source': 'jade', 'split': 'val'})
    for uuid, member in val_throne:
        entries.append({'uuid': uuid, 'member': member, 'source': 'throne', 'split': 'val'})
    for uuid, member in train_jade:
        entries.append({'uuid': uuid, 'member': member, 'source': 'jade', 'split': 'train'})
    for uuid, member in train_throne:
        entries.append({'uuid': uuid, 'member': member, 'source': 'throne', 'split': 'train'})
    manifest = {'seed': 20261218, 'entries': entries}
    mp = os.path.join(C.CACHE, 'manifest.json')
    with open(mp, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print('manifest', len(entries), 'val', len(val_jade) + len(val_throne),
          'train', len(train_jade) + len(train_throne))
    want = {e['member']: e for e in entries}
    got = 0
    t1 = time.time()
    for tar_path in (jade_tar, throne_tar):
        tf = tarfile.open(tar_path, 'r:*')
        for m in tf:
            if not m.isfile() or m.name not in want:
                continue
            e = want[m.name]
            raw = tf.extractfile(m).read()
            d = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(raw)).read().decode('utf-8')
            evs = [json.loads(x) for x in d.splitlines() if x.strip()]
            can = C.canonicalize_events(evs)
            out_dir = C.VAL_DIR if e['split'] == 'val' else C.TRAIN_DIR
            out_path = os.path.join(out_dir, e['uuid'] + '.jsonl')
            with open(out_path, 'w', encoding='utf-8') as f:
                for ev in can:
                    f.write(json.dumps(ev, ensure_ascii=False) + '\n')
            got += 1
            if got % 500 == 0:
                print('extract', got, '/', len(entries), 'sec', round(time.time() - t1, 1))
        tf.close()
    print('extracted', got, 'sec', round(time.time() - t1, 1))


if __name__ == '__main__':
    main()
