import json
import math
import os
import sys
import time

import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MORTAL = os.path.join(ROOT, '.workbuddy', 'mortal')
OPPNET = os.path.join(MORTAL, 'oppnet')
SEARCH_MVP = os.path.join(MORTAL, 'search_mvp')
CACHE = os.path.join(HERE, 'cache')
EVAL = os.path.join(MORTAL, 'eval')
CKPT_OPPNET = os.path.join(MORTAL, 'checkpoints', 'oppnet', 'oppnet_best.pth')
CKPT_GRP = os.path.join(HERE, 'grp_hanchan.pth')
for _p in (os.path.join(MORTAL, 'lab', 'arena'), os.path.join(MORTAL, 'vendored'),
           MORTAL, SEARCH_MVP, OPPNET, ROOT, HERE):
    if _p not in sys.path:
        sys.path.append(_p)

import infer_oppnet as IO
from libriichi.state import PlayerState

PTS = [6.0, 4.0, 2.0, 0.0]
BAVAZE_IDX = {'E': 0, 'S': 4, 'W': 8, 'N': 12}
TILES = IO.C.TILES
TID = IO.C.TID
AKA_OF = {4: 34, 13: 35, 22: 36}
BASE_OF_AKA = {34: 4, 35: 13, 36: 22}
BUCKETS = (1, 2, 4, 8, 16, 32, 48, 64, 96, 128, 192, 256, 384, 512)
OPP_BUCKETS = (1, 2, 4, 8, 16, 32, 64, 128, 256)


def bucket_of(n, buckets):
    for b in buckets:
        if n <= b:
            return b
    return None


def base_of(t):
    t = int(t)
    return BASE_OF_AKA.get(t, t)


class S42Graph:
    def __init__(self, runner, buckets=BUCKETS, dtype=torch.float32):
        self.device = runner.device
        self.prefix = runner.prefix
        self.tail = runner.s42_tail
        self.actv = runner.brain.actv
        self.dqn = runner.dqn
        self.buckets = tuple(buckets)
        self.amp = dtype
        self.graphs = {}
        self.n_forward = 0

    def _ctx(self):
        return torch.autocast('cuda', dtype=self.amp)

    def _run(self, obs, mask):
        h = self.prefix(obs)
        phi = self.actv(self.tail(h))
        with torch.autocast('cuda', enabled=False):
            q = self.dqn(phi.float(), mask)
        return q, h

    def _capture(self, b):
        so = torch.zeros(b, 1012, 34, device=self.device)
        sm = torch.zeros(b, 46, dtype=torch.bool, device=self.device)
        sm[:, 0] = True
        side = torch.cuda.Stream()
        side.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(side), torch.inference_mode(), self._ctx():
            for _ in range(2):
                self._run(so, sm)
        torch.cuda.current_stream().wait_stream(side)
        torch.cuda.synchronize()
        g = torch.cuda.CUDAGraph()
        with torch.cuda.graph(g), torch.inference_mode(), self._ctx():
            q, h = self._run(so, sm)
            hb = h.to(torch.bfloat16)
        self.graphs[b] = (g, so, sm, q, hb)

    def forward(self, obs, mask, want_h=False):
        n = int(obs.shape[0])
        b = bucket_of(n, self.buckets)
        if b is None:
            with torch.inference_mode(), self._ctx():
                q, h = self._run(obs, mask)
            q = q.float()
            hb = h.to(torch.bfloat16)
        else:
            if b not in self.graphs:
                self._capture(b)
            g, so, sm, q, hb = self.graphs[b]
            so[:n].copy_(obs)
            if n < b:
                so[n:].zero_()
            sm.zero_()
            sm[:n].copy_(mask)
            if n < b:
                sm[n:, 0] = True
            g.replay()
            q = q[:n]
            hb = hb[:n]
        self.n_forward += 1
        if want_h:
            return q, hb
        return q, None

    def q_np(self, obs_list, mask_list, want_h=False):
        obs = torch.as_tensor(np.stack(obs_list, axis=0), device=self.device)
        mask = torch.as_tensor(np.stack(mask_list, axis=0), device=self.device).bool()
        q, h = self.forward(obs, mask, want_h=want_h)
        qn = q.float().cpu().numpy()
        qn[~np.isfinite(qn)] = -1e30
        if want_h:
            return qn, h
        return qn, None


class S42GraphEngine:
    engine_type = 'mortal'

    def __init__(self, graph, name='s42_graph'):
        self.graph = graph
        self.name = name
        self.engine_type = 'mortal'
        self.player_ids = None
        self.is_oracle = False
        self.version = 4
        self.enable_quick_eval = False
        self.enable_rule_based_agari_guard = False

    def set_player_ids(self, player_ids):
        self.player_ids = list(player_ids)

    def start_game(self, game_idx):
        pass

    def end_kyoku(self, game_idx):
        pass

    def end_game(self, game_idx, scores):
        pass

    def react_batch(self, obs, masks, invisible_obs):
        qn, _ = self.graph.q_np(obs, masks)
        acts = [int(np.argmax(r)) for r in qn]
        return acts, qn.tolist(), [np.asarray(m, dtype=bool).tolist() for m in masks], \
            [True] * len(obs)


class OppBranch:
    def __init__(self, runner, buckets=OPP_BUCKETS):
        self.r = runner
        self.buckets = tuple(buckets)
        self.wait_temp = float(runner.temps.get('wait_temp', 1.0))
        self.ten_temp = float(runner.temps.get('tenpai_temp', 1.0))
        by_cat = (runner.ckpt.get('calibration') or {}).get('tenpai_by_cat') or {}
        self.cat_ab = {}
        for c in range(4):
            p = by_cat.get(str(c)) or [[1.0 / max(1e-3, self.ten_temp), 0.0]] * 2
            a = float(np.mean([x[0] for x in p]))
            b = float(np.mean([x[1] for x in p]))
            self.cat_ab[c] = (a, b)

    def __call__(self, h):
        n = int(h.shape[0])
        b = bucket_of(n, self.buckets)
        self.r.build_graph(b)
        h0, cal = self.r.static[b]
        h0[:n].copy_(h)
        if n < b:
            h0[n:].zero_()
        self.r.graphs[b].replay()
        return {k: v[:n].clone() for k, v in cal.items()}

    def probs(self, cal, cat):
        wait = cal['wait_prob'].float().cpu().numpy()
        ten_g = cal['tenpai_prob'].float().cpu().numpy()
        val = np.maximum(cal['val'].float().cpu().numpy(), 0.0)
        hand = cal['hand_prob'].float().cpu().numpy()
        lg = np.log(np.clip(ten_g, 1e-7, 1.0 - 1e-7) / np.clip(1.0 - ten_g, 1e-7, 1.0))
        lg = lg * self.ten_temp
        cat = np.asarray(cat, dtype=np.int64).reshape(-1, 3)
        ab = np.asarray([self.cat_ab[c] for c in range(4)], dtype=np.float64)
        a = ab[cat, 0]
        b = ab[cat, 1]
        z = a * lg + b
        ten = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
        hand_exp = hand[:, :, 1] + 2.0 * hand[:, :, 2] + 3.0 * hand[:, :, 3]
        return {'wait': wait, 'tenpai': ten, 'score': np.expm1(val) * 1000.0,
                'val': val, 'hand_prob': hand, 'hand_exp': hand_exp}


class Runtime:
    def __init__(self, device=None):
        self.device = device or torch.device('cuda')
        self.runner = IO.ParasiticOppNet(CKPT_OPPNET, self.device)
        self.graph = S42Graph(self.runner)
        self.opp = OppBranch(self.runner)

    def s42(self, obs_list, mask_list):
        qn, _ = self.graph.q_np(obs_list, mask_list)
        return qn

    def s42_opp(self, obs_list, mask_list, cats):
        qn, h = self.graph.q_np(obs_list, mask_list, want_h=True)
        cal = self.opp(h)
        return qn, self.opp.probs(cal, cats)


def legal_order(q_row, mask_row):
    q = np.asarray(q_row, dtype=np.float64)
    m = np.asarray(mask_row, dtype=bool)
    order = sorted((j for j in range(46) if m[j]), key=lambda j: -q[j])
    return order, q


def opponent_cats(hist_events, me):
    riichi = [False] * 4
    melds = [0] * 4
    for e in hist_events:
        t = e.get('type')
        if t == 'reach':
            riichi[int(e['actor'])] = True
        elif t in ('chi', 'pon', 'daiminkan'):
            melds[int(e['actor'])] += 1
    out = []
    for rel in range(1, 4):
        p = (me + rel) % 4
        if riichi[p]:
            out.append(0)
        elif melds[p] >= 2:
            out.append(1)
        elif melds[p] == 0:
            out.append(2)
        else:
            out.append(3)
    return out


def dump_json(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def mean(xs):
    return float(sum(xs) / len(xs)) if xs else 0.0


def stdev(xs):
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return float(math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1)))


def normal_p(z):
    return float(2.0 * (1.0 - 0.5 * (1.0 + math.erf(abs(z) / math.sqrt(2.0)))))


def paired_stats(diffs):
    n = len(diffs)
    md = mean(diffs)
    sd = stdev(diffs)
    se = sd / math.sqrt(n) if n else 0.0
    z = md / se if se > 0 else 0.0
    ci = [md - 1.96 * se, md + 1.96 * se] if se > 0 else [md, md]
    return {'n': n, 'mean': md, 'sd': sd, 'ci95': ci, 'z': z, 'p': normal_p(z)}


def read_lines(path):
    out = []
    with open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out
