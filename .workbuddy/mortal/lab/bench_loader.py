import argparse
import glob
import os
import sys
import time
from functools import partial

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, MORTAL)

import torch
from torch.utils.data import DataLoader
from train_east4_rl import GzSampleStream, _dl_worker_init


def bench(files, workers, rayon, batch_size=256, file_batch=8):
    stream = GzSampleStream(files, 4, 'score', [45.0, 15.0, -15.0, -75.0], 1.0,
                            1.0, 'delta', None, file_batch, reward_scale=1.0 / 15.0)
    kw = {}
    if workers > 0:
        kw['prefetch_factor'] = 2
        if rayon > 0:
            kw['worker_init_fn'] = partial(_dl_worker_init, rayon_threads=rayon)
    loader = DataLoader(stream, batch_size=batch_size, drop_last=True,
                        num_workers=workers, pin_memory=False,
                        persistent_workers=False, **kw)
    t0 = time.time()
    n = 0
    for _ in loader:
        n += 1
    dt = time.time() - t0
    print('files=%d workers=%d rayon=%s fb=%d batches=%d %.1fs %.1f samples/s' % (
        len(files), workers, rayon, file_batch, n, dt,
        n * batch_size / max(1e-6, dt)), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--nfiles', type=int, default=48)
    ap.add_argument('--configs', default='8:0:8,8:0:16,8:0:32,4:0:8,12:0:8')
    args = ap.parse_args()
    allf = sorted(glob.glob(os.path.join(args.src, '*', '*.json.gz')))
    files = allf[:args.nfiles]
    print('files', len(files), flush=True)
    for cfg in args.configs.split(','):
        parts = cfg.split(':')
        w, r = int(parts[0]), int(parts[1])
        fb = int(parts[2]) if len(parts) > 2 else 8
        bench(files, w, r, file_batch=fb)


if __name__ == '__main__':
    main()
