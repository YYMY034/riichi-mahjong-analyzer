import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'arena'))
sys.path.insert(0, os.path.join(HERE, '..', 'vendored'))

import torch
from model import Brain, DQN, AuxNet
from libriichi.consts import obs_shape


def main():
    torch.manual_seed(0)
    dev = torch.device('cuda')
    ver = 4
    obs_shape_ = obs_shape(ver)
    brain = Brain(version=ver, num_blocks=40, conv_channels=192).to(dev)
    dqn = DQN(version=ver).to(dev)
    aux = AuxNet((4,)).to(dev)
    brain.freeze_bn(True)
    print('params brain %.1fM dqn %d aux %d' % (
        sum(p.numel() for p in brain.parameters()) / 1e6,
        sum(p.numel() for p in dqn.parameters()),
        sum(p.numel() for p in aux.parameters())))
    opt = torch.optim.AdamW(list(brain.parameters()) + list(dqn.parameters())
                            + list(aux.parameters()), lr=1e-5)
    torch.cuda.reset_peak_memory_stats()
    for bs in (32, 64, 96, 128, 192, 256, 320, 384):
        try:
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
            obs = torch.rand(bs, obs_shape_[0], obs_shape_[1], device=dev)
            masks = torch.rand(bs, 46, device=dev) > 0.7
            masks[:, 0] = True
            actions = torch.zeros(bs, dtype=torch.long, device=dev)
            target = torch.rand(bs, device=dev)
            ts = []
            for _ in range(3):
                t0 = time.time()
                with torch.autocast('cuda', dtype=torch.bfloat16):
                    phi = brain(obs)
                    q = dqn(phi, masks)
                    qa = q.gather(1, actions[:, None]).squeeze(1)
                    loss = 0.5 * ((qa - target) ** 2).mean()
                    loss = loss + 0.2 * aux(phi)[0].float().logsumexp(-1).mean() * 0
                loss.backward()
                opt.step()
                opt.zero_grad(set_to_none=True)
                torch.cuda.synchronize()
                ts.append(time.time() - t0)
            peak = torch.cuda.max_memory_allocated() / 1e9
            print('bs %3d peak %.2fGB step %.0fms best %.0fms' % (
                bs, peak, 1e3 * sum(ts) / len(ts), 1e3 * min(ts)))
        except torch.OutOfMemoryError:
            print('bs %3d OOM' % bs)
            break


if __name__ == '__main__':
    main()
