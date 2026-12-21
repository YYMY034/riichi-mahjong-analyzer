import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
import torch
from torch import nn

import base as B
from scoring import KyokuInfo

STAGE_DIM = 12
IN_DIM = STAGE_DIM + 2 + 4 + 4


def stage_of(ev):
    s = B.BAVAZE_IDX[ev.get('bakaze', 'E')] + int(ev.get('kyoku', 1)) - 1
    return max(0, min(STAGE_DIM - 1, s))


def features(stage, honba, kyotaku, scores, p):
    x = np.zeros(IN_DIM, dtype=np.float32)
    x[stage] = 1.0
    x[STAGE_DIM] = min(8, max(0, int(honba))) / 4.0
    x[STAGE_DIM + 1] = min(8, max(0, int(kyotaku))) / 4.0
    for r in range(4):
        q = (p + r) % 4
        x[STAGE_DIM + 2 + r] = (scores[q] - scores[p]) / 10000.0
    return x


class GrpNet(nn.Module):
    def __init__(self, hidden=128, blocks=3):
        super().__init__()
        self.inp = nn.Sequential(nn.Linear(IN_DIM, hidden), nn.LayerNorm(hidden), nn.SiLU())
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


def rank_of(scores):
    order = sorted(range(4), key=lambda i: (-scores[i], i))
    out = [0] * 4
    for pos, s in enumerate(order):
        out[s] = pos
    return out


def final_scores(path):
    evs = B.read_lines(path)
    last = max(i for i, e in enumerate(evs) if e.get('type') == 'start_kyoku')
    seg = evs[last:]
    sk = seg[0]
    scores = [int(x) for x in sk.get('scores') or []]
    if len(scores) != 4:
        return None
    states = [B.PlayerState(p) for p in range(4)]
    info = KyokuInfo()
    for i, ev in enumerate(seg):
        t = ev.get('type')
        if t == 'hora':
            a = int(ev['actor'])
            pt = info.score_hora(states[a], a, int(ev['target']), ev.get('pai'), [])
            if pt is not None and 'deltas' in pt:
                scores = [x + y for x, y in zip(scores, pt['deltas'])]
            info.kyotaku = 0
            info.honba = 0
        elif t == 'ryukyoku':
            ten = [int(states[p].shanten) == 0 for p in range(4)]
            nt = sum(ten)
            if 0 < nt < 4:
                plus, minus = {1: (3000, -1000), 2: (1500, -1500), 3: (1000, -3000)}[nt]
                scores = [x + (plus if ten[p] else minus) for p, x in enumerate(scores)]
        js = json.dumps(ev, ensure_ascii=False)
        for st in states:
            st.update(js)
        info.update(ev, i)
    return scores


def game_rows(path):
    evs = B.read_lines(path)
    rows = []
    for ev in evs:
        if ev.get('type') == 'start_kyoku':
            sc = [int(x) for x in ev.get('scores') or []]
            if len(sc) == 4:
                rows.append((stage_of(ev), int(ev.get('honba', 0)), int(ev.get('kyotaku', 0)),
                             sc, int(ev.get('oya', 0))))
    if not rows:
        return []
    fin = final_scores(path)
    if fin is None:
        return []
    rk = rank_of(fin)
    out = []
    for st, hb, kt, sc, oya in rows:
        if len(sc) != 4:
            continue
        for p in range(4):
            x = features(st, hb, kt, sc, p)
            o = ((oya - p) % 4)
            x[STAGE_DIM + 6 + o] = 1.0
            out.append((x, rk[p]))
    return out


def build_xy(paths):
    X, y = [], []
    bad = 0
    t0 = time.time()
    for gi, p in enumerate(paths):
        try:
            rows = game_rows(p)
        except BaseException:
            rows = []
            bad += 1
        if not rows:
            bad += 1
        for x, r in rows:
            X.append(x)
            y.append(r)
        if (gi + 1) % 500 == 0:
            print('games', gi + 1, 'bad', bad, 'rows', len(X), 'sec', round(time.time() - t0, 1), flush=True)
    return np.stack(X, axis=0), np.asarray(y, dtype=np.int64)


def train(paths, out_path, epochs=30, seed=0):
    torch.manual_seed(seed)
    X, y = build_xy(paths)
    n = len(y)
    idx = np.random.RandomState(seed).permutation(n)
    cut = int(n * 0.9)
    tr, va = idx[:cut], idx[cut:]
    net = GrpNet()
    opt = torch.optim.AdamW(net.parameters(), lr=2e-3, weight_decay=1e-4)
    Xt = torch.from_numpy(X)
    yt = torch.from_numpy(y)
    bs = 1024
    for ep in range(epochs):
        net.train()
        lr = 2e-3 * (0.5 * (1 + np.cos(np.pi * ep / epochs))) + 1e-5
        for g in opt.param_groups:
            g['lr'] = lr
        perm = np.random.permutation(tr)
        tot = 0.0
        for i in range(0, len(perm), bs):
            b = perm[i:i + bs]
            loss = nn.functional.cross_entropy(net(Xt[b]), yt[b])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            tot += float(loss) * len(b)
        net.eval()
        with torch.inference_mode():
            lv = nn.functional.cross_entropy(net(Xt[va]), yt[va])
        print('epoch', ep, 'train_nll %.4f' % (tot / len(tr)), 'val_nll %.4f' % float(lv), flush=True)
    net.eval()
    with torch.inference_mode():
        pv = torch.softmax(net(Xt[va]), -1).numpy()
    acc = float((pv.argmax(1) == y[va]).mean())
    st = X[va].argmax(1)
    per_stage = {}
    for s in range(STAGE_DIM):
        m = st == s
        if m.sum() >= 30:
            per_stage[str(s)] = {'n': int(m.sum()), 'acc': float((pv[m].argmax(1) == y[va][m]).mean()),
                                 'nll': float(-np.mean(np.log(np.clip(pv[m][np.arange(int(m.sum())), y[va][m]], 1e-9, 1))))}
    torch.save({'model': net.state_dict(), 'in_dim': IN_DIM, 'hidden': 128, 'blocks': 3,
                'val_acc': acc, 'val_nll': float(lv), 'per_stage': per_stage, 'n': n}, out_path)
    return {'n': n, 'val_acc': acc, 'val_nll': float(lv), 'per_stage': per_stage}


def load(path=None):
    path = path or B.CKPT_GRP
    ck = torch.load(path, map_location='cpu', weights_only=True)
    net = GrpNet(hidden=int(ck.get('hidden', 128)), blocks=int(ck.get('blocks', 3)))
    net.load_state_dict(ck['model'])
    net.eval()
    return net


def e_pt(net, stage, honba, kyotaku, scores, p, oya):
    x = features(stage, honba, kyotaku, scores, p)
    x[STAGE_DIM + 6 + ((oya - p) % 4)] = 1.0
    with torch.inference_mode():
        pr = torch.softmax(net(torch.from_numpy(x)[None]), -1).numpy()[0]
    return float(pr @ np.asarray(B.PTS)), pr


def kappa(net, rows):
    ks = []
    for stage, hb, kt, sc, p, oya in rows:
        a, _ = e_pt(net, stage, hb, kt, sc, p, oya)
        s2 = list(sc)
        s2[p] += 1000
        b, _ = e_pt(net, stage, hb, kt, s2, p, oya)
        ks.append(b - a)
    return float(np.mean(ks)) if ks else 0.0


def main():
    t0 = time.time()
    man = json.load(open(os.path.join(B.IO.C.CACHE, 'manifest.json'), encoding='utf-8'))
    tr = [e['uuid'] for e in man['entries'] if e['split'] == 'train']
    paths = [os.path.join(B.IO.C.TRAIN_DIR, u + '.jsonl') for u in tr]
    res = train(paths, B.CKPT_GRP)
    va = [e['uuid'] for e in man['entries'] if e['split'] == 'val']
    net = load()
    rows = []
    for u in va:
        for ev in B.read_lines(os.path.join(B.IO.C.VAL_DIR, u + '.jsonl')):
            if ev.get('type') == 'start_kyoku' and len(ev.get('scores') or []) == 4:
                sc = [int(x) for x in ev['scores']]
                for p in range(4):
                    rows.append((stage_of(ev), int(ev.get('honba', 0)), int(ev.get('kyotaku', 0)), sc, p,
                                 int(ev.get('oya', 0))))
    k = kappa(net, rows)
    res['kappa_pt_per_1000'] = k
    res['val_kyoku_rows'] = len(rows)
    res['elapsed_s'] = round(time.time() - t0, 1)
    B.dump_json(res, os.path.join(B.CACHE, 'grp_hanchan.json'))
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
