import os
import sys

import numpy as np
import torch
from torch import nn

INPUT_DIM = 24
STAGE_DIM = 8
U_H3 = [125.0, 60.0, -5.0, -210.0]
U_H2 = [125.0, 60.0, -5.0, -195.0]
U_S1 = [125.0, 60.0, -5.0, -225.0]


def build_features(stage, honba, kyotaku, scores, oya, p):
    stage = int(np.clip(int(stage), 0, STAGE_DIM - 1))
    sc = [float(x) for x in scores]
    x = np.zeros(INPUT_DIM, dtype=np.float32)
    x[stage] = 1.0
    x[8] = float(np.clip(honba, 0, 8)) / 4.0
    x[9] = float(np.clip(kyotaku, 0, 8)) / 4.0
    for r in range(4):
        q = (int(p) + r) % 4
        x[10 + r] = (sc[q] - 25000.0) / 10000.0
    for r in range(4):
        q = (int(p) + r) % 4
        x[14 + r] = (sc[q] - sc[int(p)]) / 10000.0
    orel = (int(oya) - int(p)) % 4
    x[18 + orel] = 1.0
    x[22] = min(sc[int(p)], 15000.0) / 15000.0
    x[23] = min(sc[q] for q in range(4) if q != int(p)) / 25000.0
    return x


def build_features_batch(stage, honba, kyotaku, scores, oya, p):
    stage = np.asarray(stage, dtype=np.int64)
    honba = np.asarray(honba, dtype=np.float64)
    kyotaku = np.asarray(kyotaku, dtype=np.float64)
    scores = np.asarray(scores, dtype=np.float64)
    oya = np.asarray(oya, dtype=np.int64)
    p = np.asarray(p, dtype=np.int64)
    n = stage.shape[0]
    X = np.zeros((n, INPUT_DIM), dtype=np.float32)
    st = np.clip(stage, 0, STAGE_DIM - 1)
    X[np.arange(n), st] = 1.0
    X[:, 8] = np.clip(honba, 0, 8) / 4.0
    X[:, 9] = np.clip(kyotaku, 0, 8) / 4.0
    ar = np.arange(n)
    for r in range(4):
        q = (p + r) % 4
        X[:, 10 + r] = (scores[ar, q] - 25000.0) / 10000.0
    for r in range(4):
        q = (p + r) % 4
        X[:, 14 + r] = (scores[ar, q] - scores[ar, p]) / 10000.0
    orel = (oya - p) % 4
    X[ar, 18 + orel] = 1.0
    X[:, 22] = np.minimum(scores[ar, p], 15000.0) / 15000.0
    other = np.full(n, 1e18)
    for r in range(1, 4):
        q = (p + r) % 4
        other = np.minimum(other, scores[ar, q])
    X[:, 23] = other / 25000.0
    return X


class GRPNetSouth(nn.Module):
    def __init__(self, input_dim=INPUT_DIM, hidden=192, blocks=3):
        super().__init__()
        self.inp = nn.Sequential(nn.Linear(input_dim, hidden), nn.LayerNorm(hidden), nn.SiLU())
        self.blocks = nn.ModuleList([
            nn.Sequential(nn.Linear(hidden, hidden), nn.LayerNorm(hidden), nn.SiLU(),
                          nn.Linear(hidden, hidden))
            for _ in range(blocks)
        ])
        self.norm = nn.LayerNorm(hidden)
        self.rank_head = nn.Linear(hidden, 4)
        self.score_head = nn.Linear(hidden, 1)

    def forward(self, x):
        h = self.inp(x)
        for b in self.blocks:
            h = h + b(h)
        z = torch.nn.functional.silu(self.norm(h))
        return self.rank_head(z), self.score_head(z).squeeze(-1)


def load_grp_south(path, device='cpu'):
    ck = torch.load(path, map_location='cpu', weights_only=True)
    cfg = ck.get('config') or {}
    net = GRPNetSouth(input_dim=int(cfg.get('input_dim', INPUT_DIM)),
                      hidden=int(cfg.get('hidden', 192)),
                      blocks=int(cfg.get('blocks', 3)))
    net.load_state_dict(ck['model'])
    net.eval()
    return net.to(device)


def phi_raw(net, x_np, u=None, device='cpu'):
    u = np.asarray(U_H3 if u is None else u, dtype=np.float64)
    x = torch.as_tensor(x_np, dtype=torch.float32, device=device)
    with torch.inference_mode():
        logits, sc = net(x)
        prob = logits.softmax(-1).float().cpu().numpy().astype(np.float64)
        pred = sc.float().cpu().numpy().astype(np.float64)
    return prob @ u + 10.0 * pred, prob, pred
