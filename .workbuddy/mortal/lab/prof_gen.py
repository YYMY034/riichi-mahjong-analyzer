import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(MORTAL, 'lab', 'arena'))
sys.path.insert(0, os.path.join(MORTAL, 'vendored'))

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


def wrap(eng):
    orig = eng.react_batch
    st = {'n': 0, 'samples': 0, 'sec': 0.0, 'maxb': 0}

    def f(obs, masks, invisible_obs):
        t0 = time.perf_counter()
        r = orig(obs, masks, invisible_obs)
        st['sec'] += time.perf_counter() - t0
        st['n'] += 1
        st['samples'] += len(obs)
        st['maxb'] = max(st['maxb'], len(obs))
        return r

    eng.react_batch = f
    return st


def main():
    seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    learner = os.path.join(MORTAL, 'checkpoints', 'east4_rl_overnight', 'latest.pth')
    champ = os.path.join(MORTAL, 'weights', 's42-inference.pth')
    device = torch.device('cuda')
    torch.set_num_threads(1)
    chal = load_engine(learner, device, 'trainee', 0.005, 0.05)
    ch = load_engine(champ, device, 's42', 0.0, 0.05)
    st = wrap(chal)
    st2 = wrap(ch)
    env = OneVsThree(disable_progress_bar=True, log_dir=None, length=4)
    t0 = time.time()
    rk = env.py_vs_py(challenger=chal, champion=ch, seed_start=(55000, 23063), seed_count=seeds)
    wall = time.time() - t0
    print(json.dumps({'seeds': seeds, 'games': seeds * 4, 'wall': round(wall, 1),
                      'rankings': list(rk), 'calls': st['n'], 'samples': st['samples'],
                      'react_sec': round(st['sec'], 1),
                      'react_ms_per_call': round(1000 * st['sec'] / max(1, st['n']), 1),
                      'avg_batch': round(st['samples'] / max(1, st['n']), 1),
                      'max_batch': st['maxb'],
                      'rust_sec': round(wall - st['sec'] - st2['sec'], 1),
                      'champ_calls': st2['n'], 'champ_samples': st2['samples'],
                      'champ_sec': round(st2['sec'], 1),
                      'champ_ms_per_call': round(1000 * st2['sec'] / max(1, st2['n']), 1),
                      'champ_avg_batch': round(st2['samples'] / max(1, st2['n']), 1),
                      'champ_max_batch': st2['maxb']}))


if __name__ == '__main__':
    main()
