import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, 'arena'))
sys.path.insert(0, os.path.join(HERE, '..', 'vendored'))

import torch
from train_east4_rl import build_model, load_state, make_engine
from libriichi.arena import OneVsThree


def main():
    seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    weights = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        HERE, '..', 'weights', 's42-inference.pth')
    device = torch.device('cuda')
    st, ver, blocks, ch = load_state(weights, device)
    b1, d1 = build_model(ver, blocks, ch)
    b1.load_state_dict(st['mortal'])
    d1.load_state_dict(st['current_dqn'])
    b2, d2 = build_model(ver, blocks, ch)
    b2.load_state_dict(st['mortal'])
    d2.load_state_dict(st['current_dqn'])
    chal = make_engine(b1, d1, ver, device, 'trainee', eps=0.005, temp=0.05)
    champ = make_engine(b2, d2, ver, device, 'champion')
    out = os.path.join(HERE, 'bench_logs')
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):
        os.remove(os.path.join(out, f))
    env = OneVsThree(disable_progress_bar=True, log_dir=out, length=4)
    t0 = time.time()
    r = env.py_vs_py(challenger=chal, champion=champ,
                     seed_start=(90000 + seeds, 0x1234), seed_count=seeds)
    dt = time.time() - t0
    print('seeds=%d games=%d %.1fs %.2f games/s %s' % (
        seeds, seeds * 4, dt, seeds * 4 / dt, list(r)))


if __name__ == '__main__':
    main()
