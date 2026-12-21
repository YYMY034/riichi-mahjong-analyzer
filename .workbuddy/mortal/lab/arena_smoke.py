import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'arena'))
sys.path.insert(0, os.path.join(HERE, '..', 'vendored'))

import torch
from model import Brain, DQN
from engine import MortalEngine
from libriichi.arena import OneVsThree


def load_engine(path, device, eps=0.0, temp=0.05, amp=True):
    st = torch.load(path, map_location='cpu', weights_only=True)
    cfg = st.get('config') or {}
    ver = (cfg.get('control') or {}).get('version', 4)
    rs = cfg.get('resnet') or {}
    blocks = int(rs.get('num_blocks', 40))
    ch = int(rs.get('conv_channels', 192))
    mortal = Brain(version=ver, num_blocks=blocks, conv_channels=ch)
    dqn = DQN(version=ver)
    mortal.load_state_dict(st['mortal'])
    dqn.load_state_dict(st['current_dqn'])
    return MortalEngine(
        mortal, dqn, is_oracle=False, version=ver, device=device,
        enable_amp=amp, enable_quick_eval=True,
        enable_rule_based_agari_guard=True,
        name=os.path.basename(path),
        boltzmann_epsilon=eps, boltzmann_temp=temp, top_p=1.0)


def main():
    seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    length = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    root = os.path.abspath(os.path.join(HERE, '..'))
    s42 = os.path.join(root, 'weights', 's42-inference.pth')
    logs = os.path.join(HERE, 'arena_logs_smoke')
    os.makedirs(logs, exist_ok=True)
    for f in os.listdir(logs):
        os.remove(os.path.join(logs, f))
    chal = load_engine(s42, device, eps=0.005)
    champ = load_engine(s42, device, eps=0.0)
    env = OneVsThree(disable_progress_bar=True, log_dir=logs, length=length)
    t0 = time.time()
    rankings = env.py_vs_py(challenger=chal, champion=champ,
                            seed_start=(1, 0x5A17), seed_count=seeds)
    dt = time.time() - t0
    games = seeds * 4
    print('rankings', rankings, 'games', games, 'secs %.1f' % dt,
          'games/s %.2f' % (games / dt), 's/game %.2f' % (dt / games))
    files = sorted(os.path.join(logs, f) for f in os.listdir(logs))
    print('log files', len(files))
    import gzip
    import json
    for p in files[:2]:
        evs = [json.loads(x) for x in gzip.open(p, 'rt', encoding='utf-8')]
        types = [e['type'] for e in evs]
        kyoku = [e for e in evs if e['type'] == 'start_kyoku']
        bakaze = sorted(set(e['bakaze'] for e in kyoku))
        kg = [e['kyoku'] for e in kyoku]
        print(os.path.basename(p), 'events', len(evs),
              'start_kyoku', len(kyoku), 'bakaze', bakaze, 'kyoku', kg,
              'has_end_game', 'end_game' in types)
        print('  last event', evs[-1].get('type'), 'scores', evs[-1].get('scores'))
    from libriichi.dataset import GameplayLoader
    loader = GameplayLoader(4, oracle=False)
    t1 = time.time()
    data = loader.load_gz_log_files(files)
    print('load %.1fs' % (time.time() - t1))
    total = 0
    for fi, file in enumerate(data):
        for game in file:
            obs = game.take_obs()
            actions = game.take_actions()
            masks = game.take_masks()
            at_kyoku = game.take_at_kyoku()
            dones = game.take_dones()
            apply_gamma = game.take_apply_gamma()
            grp = game.take_grp()
            pid = game.take_player_id()
            feat = grp.take_feature()
            ranks = grp.take_rank_by_player()
            final = grp.take_final_scores()
            total += len(obs)
            if fi == 0:
                print('game0 pid', pid, 'obs', len(obs), 'obs_shape', obs[0].shape,
                      'at_kyoku', sorted(set(at_kyoku)), 'dones', sum(dones),
                      'apply_gamma', sum(apply_gamma))
                print('  grp feature', feat.shape, 'ranks', ranks, 'final', final)
                print('  actions head', actions[:8], 'masks[0].sum', int(sum(masks[0])))
    print('total samples', total)


if __name__ == '__main__':
    main()
