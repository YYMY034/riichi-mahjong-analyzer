import argparse
import glob
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.dirname(HERE)
for _p in (os.path.join(MORTAL, 'majsoul_south'), os.path.join(MORTAL, 'vendored'),
           os.path.join(MORTAL, 'lab', 'arena'), MORTAL):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ms_scoring as MS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', type=int, default=100)
    ap.add_argument('--seed-start', type=int, default=600000)
    ap.add_argument('--seed-key', type=int, default=0x5A17)
    ap.add_argument('--out-dir', default=os.path.join(HERE, 'ctrl_logs'))
    ap.add_argument('--out', default=os.path.join(HERE, 'ctrl_gen.json'))
    args = ap.parse_args()
    MS.set_below_normal()
    import torch
    from libriichi.arena import OneVsThree
    device = torch.device('cuda')
    if os.path.isdir(args.out_dir):
        shutil.rmtree(args.out_dir)
    os.makedirs(args.out_dir, exist_ok=True)
    w = os.path.join(MORTAL, 'weights', 's42-inference.pth')
    chal = MS.load_s42(w, device, 'challenger')
    champ = MS.load_s42(w, device, 'champion')
    env = OneVsThree(disable_progress_bar=True, log_dir=args.out_dir, length=8)
    t0 = time.time()
    ranks = env.py_vs_py(challenger=chal, champion=champ,
                         seed_start=(args.seed_start, args.seed_key), seed_count=args.seeds)
    el = time.time() - t0
    files = sorted(glob.glob(os.path.join(args.out_dir, '*.json.gz')))
    out = {'seeds': args.seeds, 'seed_start': args.seed_start, 'seed_key': args.seed_key,
           'games': len(files), 'elapsed_s': round(el, 1), 'games_per_s': round(len(files) / max(1e-9, el), 3)}
    json.dump(out, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    sys.stderr.write('[h0_gen_ctrl] games=%d elapsed=%.1fs %.2f g/s\n' % (len(files), el, out['games_per_s']))


if __name__ == '__main__':
    main()
