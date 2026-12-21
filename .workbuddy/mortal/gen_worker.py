import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'lab', 'arena'))
sys.path.insert(0, os.path.join(HERE, 'vendored'))

import torch
from model import Brain, DQN
from engine import MortalEngine
from libriichi.arena import OneVsThree


def load_engine(path, device, name, eps, temp):
    st = torch.load(path, map_location='cpu', weights_only=True)
    cfg = st.get('config') or {}
    ctl = cfg.get('control') or {}
    rs = cfg.get('resnet') or {}
    ver = int(ctl.get('version', 4))
    blocks = int(rs.get('num_blocks', 40))
    ch = int(rs.get('conv_channels', 192))
    brain = Brain(version=ver, num_blocks=blocks, conv_channels=ch)
    dqn = DQN(version=ver)
    brain.load_state_dict(st['mortal'])
    dqn.load_state_dict(st['current_dqn'])
    return MortalEngine(brain, dqn, is_oracle=False, version=ver, device=device,
                        enable_amp=True, enable_quick_eval=True,
                        enable_rule_based_agari_guard=True, name=name,
                        boltzmann_epsilon=eps, boltzmann_temp=temp, top_p=1.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tasks', required=True)
    ap.add_argument('--length', type=int, default=4)
    ap.add_argument('--torch-threads', type=int, default=1)
    args = ap.parse_args()
    torch.set_num_threads(max(1, args.torch_threads))
    with open(args.tasks, encoding='utf-8') as f:
        tasks = json.load(f)
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    for t in tasks:
        chal = load_engine(t['learner'], device, 'trainee', t.get('eps', 0.0), t.get('temp', 0.05))
        champ = load_engine(t['champion'], device, t.get('name', 'champ'), 0.0, 0.05)
        os.makedirs(t['out'], exist_ok=True)
        env = OneVsThree(disable_progress_bar=True, log_dir=t['out'], length=args.length)
        t0 = time.time()
        rankings = env.py_vs_py(challenger=chal, champion=champ,
                                seed_start=(int(t['seed_start']), int(t['seed_key'])),
                                seed_count=int(t['seeds']))
        print(json.dumps({'name': t.get('name'), 'seeds': int(t['seeds']),
                          'rankings': list(rankings),
                          'secs': round(time.time() - t0, 1)}), flush=True)
        del chal, champ
        torch.cuda.empty_cache()


if __name__ == '__main__':
    main()
