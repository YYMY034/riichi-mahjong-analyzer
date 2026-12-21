import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MORTAL = os.path.join(ROOT, '.workbuddy', 'mortal')
for p in (os.path.join(MORTAL, 'lab', 'arena'), os.path.join(MORTAL, 'vendored'), MORTAL, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import torch
import torch.nn as nn
import torch.nn.functional as F
from model import Brain, DQN


def load_s42_weights():
    wp = os.path.join(MORTAL, 'weights', 's42-inference.pth')
    return torch.load(wp, map_location='cpu', weights_only=True)


def build_s42_brain(device=None):
    st = load_s42_weights()
    brain = Brain(version=4, num_blocks=40, conv_channels=192)
    brain.load_state_dict(st['mortal'])
    if device is not None:
        brain = brain.to(device)
    return brain


class OppNet(nn.Module):
    def __init__(self, brain=None, pool=True):
        super().__init__()
        if brain is None:
            brain = build_s42_brain()
        enc = brain.encoder.net
        self.stem = nn.Sequential(*[copy.deepcopy(enc[i]) for i in range(37)])
        self.blocks = nn.Sequential(*[copy.deepcopy(enc[i]) for i in range(37, 41)])
        self.tail_norm = copy.deepcopy(enc[41])
        self.tail_actv = copy.deepcopy(enc[42])
        for p in self.stem.parameters():
            p.requires_grad_(False)
        for p in self.tail_norm.parameters():
            p.requires_grad_(False)
        self.head_wait = nn.Conv1d(192, 3, kernel_size=1)
        self.head_hand = nn.Conv1d(192, 12, kernel_size=1)
        pool_dim = 384 if pool else 192
        self.head_tenpai = nn.Sequential(
            nn.Linear(pool_dim, 256), nn.Mish(inplace=True), nn.Linear(256, 3)
        )
        self.head_val = nn.Sequential(
            nn.Linear(pool_dim, 256), nn.Mish(inplace=True), nn.Linear(256, 3)
        )
        self.use_pool = pool
        self._freeze_frozen()

    def _freeze_frozen(self):
        self.stem.eval()
        self.tail_norm.eval()
        for p in self.stem.parameters():
            p.requires_grad_(False)
        for p in self.tail_norm.parameters():
            p.requires_grad_(False)

    def train(self, mode=True):
        super().train(mode)
        self._freeze_frozen()
        return self

    def feature_from_prefix(self, h):
        x = self.blocks(h)
        f = self.tail_actv(self.tail_norm(x))
        return f

    def heads_from_feature(self, f):
        wait = self.head_wait(f)
        hand = self.head_hand(f).reshape(f.shape[0], 3, 4, 34)
        if self.use_pool:
            pool = torch.cat((f.mean(-1), f.amax(-1)), dim=1)
        else:
            pool = f.mean(-1)
        tenpai = self.head_tenpai(pool)
        val = self.head_val(pool)
        return {'wait': wait, 'tenpai': tenpai, 'hand': hand, 'val': val}

    def forward(self, x):
        with torch.no_grad():
            h = self.stem(x)
        f = self.feature_from_prefix(h)
        return self.heads_from_feature(f)

    def trainable_state_dict(self):
        keys = []
        for k in self.state_dict().keys():
            if k.startswith('blocks.') or k.startswith('head_'):
                keys.append(k)
        full = self.state_dict()
        return {k: full[k].detach().cpu() for k in keys}

    def load_trainable_state_dict(self, sd):
        cur = self.state_dict()
        missing = [k for k in cur if (k.startswith('blocks.') or k.startswith('head_')) and k not in sd]
        if missing:
            raise KeyError('missing oppnet keys: %s' % missing[:5])
        cur.update(sd)
        self.load_state_dict(cur, strict=True)
        self._freeze_frozen()


def nparams(module):
    return sum(p.numel() for p in module.parameters())


def trainable_nparams(model):
    return sum(p.numel() for p in model.parameters() if p.requires_grad)
