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
from model import Brain, DQN, AuxNet


def build():
    st = torch.load(os.path.join(MORTAL, 'checkpoints', 'east4_rl_overnight', 'latest.pth'),
                    map_location='cpu', weights_only=True)
    cfg = st.get('config') or {}
    ver = int((cfg.get('control') or {}).get('version', 4))
    blocks = int((cfg.get('resnet') or {}).get('num_blocks', 40))
    ch = int((cfg.get('resnet') or {}).get('conv_channels', 192))
    brain = Brain(version=ver, num_blocks=blocks, conv_channels=ch)
    dqn = DQN(version=ver)
    brain.load_state_dict(st['mortal'])
    dqn.load_state_dict(st['current_dqn'])
    ref_brain = Brain(version=ver, num_blocks=blocks, conv_channels=ch)
    ref_dqn = DQN(version=ver)
    ref_brain.load_state_dict(st['mortal'])
    ref_dqn.load_state_dict(st['current_dqn'])
    return brain, dqn, ref_brain, ref_dqn


def run(compile_mode, steps=20):
    device = torch.device('cuda')
    brain, dqn, ref_brain, ref_dqn = build()
    brain.to(device); dqn.to(device); ref_brain.to(device).eval(); ref_dqn.to(device).eval()
    brain.freeze_bn(True); ref_brain.freeze_bn(True)
    aux = AuxNet((4,)).to(device)
    if compile_mode:
        brain = torch.compile(brain, mode=compile_mode)
        dqn = torch.compile(dqn, mode=compile_mode)
        ref_brain = torch.compile(ref_brain, mode=compile_mode)
        ref_dqn = torch.compile(ref_dqn, mode=compile_mode)
    opt = optim.AdamW(list(brain.parameters()) + list(dqn.parameters()) + list(aux.parameters()), lr=1e-5)
    mse = nn.MSELoss(); ce = nn.CrossEntropyLoss()
    bs = 256
    obs = torch.rand(bs, 1012, 34, device=device)
    act = torch.randint(0, 46, (bs,), device=device)
    mask = torch.ones(bs, 46, dtype=torch.bool, device=device)
    target = torch.randn(bs, device=device)
    rank = torch.randint(0, 4, (bs,), device=device)
    times = []
    for i in range(steps):
        torch.cuda.synchronize()
        t0 = time.perf_counter()
        with torch.autocast('cuda', enabled=True, dtype=torch.bfloat16):
            phi = brain(obs)
            q_out = dqn(phi, mask)
            q = q_out.gather(1, act[:, None]).squeeze(1)
            dqn_loss = 0.5 * mse(q.float(), target)
            neg = q_out.masked_fill(~mask, -1e4)
            cql_loss = neg.logsumexp(-1).mean() - q.mean()
            next_rank_logits, = aux(phi.float())
            rank_loss = ce(next_rank_logits, rank)
            nk = 64
            idx = torch.randperm(bs, device=device)[:nk]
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
        torch.cuda.synchronize()
        times.append(time.perf_counter() - t0)
    warm = times[3:] if compile_mode else times[2:]
    print('mode=%s steps=%d first=%.2fs steady=%.1fms/step' % (
        compile_mode or 'eager', steps, times[0], 1000 * sum(warm) / len(warm)), flush=True)


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    steps = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    run(mode if mode != 'eager' else '', steps)
