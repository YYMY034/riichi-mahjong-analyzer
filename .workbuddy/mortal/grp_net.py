import numpy as np
import torch
from torch import nn

INPUT_DIM = 18
STAGE_DIM = 8


def build_features(feat, player_id):
    f = np.asarray(feat, dtype=np.float64)
    k = f.shape[0]
    X = np.zeros((k, INPUT_DIM), dtype=np.float32)
    g = np.clip(f[:, 0].astype(np.int64), 0, STAGE_DIM - 1)
    X[np.arange(k), g] = 1.0
    X[:, 8] = np.clip(f[:, 1], 0, 8) / 4.0
    X[:, 9] = np.clip(f[:, 2], 0, 8) / 4.0
    scores = f[:, 3:7].astype(np.float32)
    for i in range(4):
        X[:, 10 + i] = scores[:, (player_id + i) % 4] - scores[:, player_id]
    oya_rel = ((g % 4) - player_id) % 4
    for i in range(4):
        X[oya_rel == i, 14 + i] = 1.0
    return X


class GRPNet(nn.Module):
    def __init__(self, input_dim=INPUT_DIM, hidden=192, blocks=3):
        super().__init__()
        self.inp = nn.Sequential(nn.Linear(input_dim, hidden), nn.LayerNorm(hidden), nn.SiLU())
        self.blocks = nn.ModuleList([
            nn.Sequential(nn.Linear(hidden, hidden), nn.LayerNorm(hidden), nn.SiLU(),
                          nn.Linear(hidden, hidden))
            for _ in range(blocks)
        ])
        self.norm = nn.LayerNorm(hidden)
        self.head = nn.Linear(hidden, 4)

    def forward(self, x):
        h = self.inp(x)
        for b in self.blocks:
            h = h + b(h)
        return self.head(torch.nn.functional.silu(self.norm(h)))


def load_grp(path, device='cpu'):
    ck = torch.load(path, map_location='cpu', weights_only=True)
    cfg = ck.get('config') or {}
    net = GRPNet(input_dim=int(cfg.get('input_dim', INPUT_DIM)),
                 hidden=int(cfg.get('hidden', 192)),
                 blocks=int(cfg.get('blocks', 3)))
    net.load_state_dict(ck['model'])
    net.eval()
    return net.to(device)
