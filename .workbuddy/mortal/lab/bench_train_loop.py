import glob
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(MORTAL, 'lab', 'arena'))
sys.path.insert(0, os.path.join(MORTAL, 'vendored'))
sys.path.insert(0, MORTAL)

import torch
from torch import nn, optim
from torch.nn.utils import clip_grad_norm_
from torch.utils.data import DataLoader
from model import Brain, DQN, AuxNet
from train_east4_rl import GzSampleStream


def main():
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    file_batch = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    steps = int(sys.argv[3]) if len(sys.argv) > 3 else 60
    noema = len(sys.argv) > 4 and sys.argv[4] == 'noema'
    pin = not (len(sys.argv) > 5 and sys.argv[5] == 'nopin')
    pref = int(sys.argv[6]) if len(sys.argv) > 6 else 2
    device = torch.device('cuda')
    st = torch.load(os.path.join(MORTAL, 'checkpoints', 'east4_rl_overnight', 'latest.pth'),
                    map_location='cpu', weights_only=True)
    cfg = st.get('config') or {}
    ver = int((cfg.get('control') or {}).get('version', 4))
    blocks = int((cfg.get('resnet') or {}).get('num_blocks', 40))
    ch = int((cfg.get('resnet') or {}).get('conv_channels', 192))
    brain = Brain(version=ver, num_blocks=blocks, conv_channels=ch).to(device)
    dqn = DQN(version=ver).to(device)
    brain.load_state_dict(st['mortal']); dqn.load_state_dict(st['current_dqn'])
    brain.freeze_bn(True)
    ref_brain = Brain(version=ver, num_blocks=blocks, conv_channels=ch).to(device).eval()
    ref_dqn = DQN(version=ver).to(device).eval()
    ref_brain.load_state_dict(st['mortal']); ref_dqn.load_state_dict(st['current_dqn'])
    ref_brain.freeze_bn(True)
    aux = AuxNet((4,)).to(device)
    opt = optim.AdamW(list(brain.parameters()) + list(dqn.parameters()) + list(aux.parameters()),
                      lr=1e-5, weight_decay=0.01)
    mse = nn.MSELoss(); ce = nn.CrossEntropyLoss()
    files = sorted(glob.glob(os.path.join(MORTAL, 'checkpoints', 'east4_rl_overnight',
                                          'iter_20261216_075630', 'gen', 'it0018', '*', '*.json.gz')))
    stream = GzSampleStream(files, ver, 'score', [45.0, 15.0, -15.0, -75.0], 1.0, 1.0,
                            'delta', None, file_batch, reward_scale=1.0 / 15.0)
    loader = DataLoader(stream, batch_size=256, drop_last=True, num_workers=workers,
                        pin_memory=pin, persistent_workers=False, prefetch_factor=pref)
    brain.train(); dqn.train(); aux.train()
    t_start = time.time()
    prev_end = time.time()
    t_first = None
    waits = []
    step_times = []
    n = 0
    for obs, act, mask, target, rank in loader:
        t_b = time.time()
        if t_first is None:
            t_first = t_b
        waits.append(t_b - prev_end)
        obs = obs.to(device, non_blocking=True)
        act = act.to(device, non_blocking=True).long()
        mask = mask.to(device, non_blocking=True).bool()
        target = target.to(device, non_blocking=True).float()
        rank = rank.to(device, non_blocking=True).long()
        with torch.autocast('cuda', enabled=True, dtype=torch.bfloat16):
            phi = brain(obs)
            q_out = dqn(phi, mask)
            q = q_out.gather(1, act[:, None]).squeeze(1)
            dqn_loss = 0.5 * mse(q.float(), target)
            neg = q_out.masked_fill(~mask, -1e4)
            cql_loss = neg.logsumexp(-1).mean() - q.mean()
            next_rank_logits, = aux(phi.float())
            rank_loss = ce(next_rank_logits, rank)
            idx = torch.randperm(obs.shape[0], device=device)[:64]
            with torch.no_grad():
                rphi = ref_brain(obs[idx])
                rq = ref_dqn(rphi, mask[idx])
            lq = q_out[idx].float().masked_fill(~mask[idx], -1e4)
            lqr = rq.float().masked_fill(~mask[idx], -1e4)
            logp = torch.log_softmax(lq, -1)
            logpr = torch.log_softmax(lqr, -1)
            pr = logpr.exp()
            kl_loss = (pr * (logpr - logp)).sum(-1).mean()
            loss = dqn_loss + 3.0 * cql_loss + 0.2 * rank_loss + 0.1 * kl_loss
        loss.backward()
        clip_grad_norm_(list(brain.parameters()) + list(dqn.parameters()) + list(aux.parameters()), 0.5)
        opt.step()
        opt.zero_grad(set_to_none=True)
        if not noema:
            for v in (dqn_loss, cql_loss, rank_loss, kl_loss):
                float(v.detach())
        else:
            ema = [v.detach().float() for v in (dqn_loss, cql_loss, rank_loss, kl_loss)]
            ema = [0.98 * a + 0.02 * b for a, b in zip(ema, ema)]
        step_times.append(time.time() - t_b)
        prev_end = time.time()
        n += 1
        if n >= steps:
            break
    dt = time.time() - t_start
    w = waits[3:]
    s = step_times[3:]
    steady = (time.time() - t_first) / max(1, n - 1)
    print('workers=%d fb=%d steps=%d pin=%s pref=%d total=%.1fs startup=%.1fs steady=%.0fms/step compute=%.0fms wait=%.0fms' % (
        workers, file_batch, n, pin, pref, dt, t_first - t_start, 1000 * steady, 1000 * sum(s) / len(s), 1000 * sum(w) / len(w)))


if __name__ == '__main__':
    main()
