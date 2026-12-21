import argparse
import json
import os
import sys
import time

import numpy as np
import torch
import torch.nn.functional as F

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import common as C
from model_oppnet import OppNet, build_s42_brain, load_s42_weights, nparams
from model import DQN


def apply_calibration(out, temps):
    wt = float(temps.get('wait_temp', 1.0))
    tt = float(temps.get('tenpai_temp', 1.0))
    wait = torch.sigmoid(out['wait'].float() / max(1e-3, wt))
    tenpai = torch.sigmoid(out['tenpai'].float() / max(1e-3, tt))
    hand = F.softmax(out['hand'].float(), dim=2)
    hand_exp = hand[:, :, 1] + 2.0 * hand[:, :, 2] + 3.0 * hand[:, :, 3]
    val = out['val'].float()
    return {'wait_prob': wait, 'tenpai_prob': tenpai,
            'hand_prob': hand, 'hand_exp': hand_exp, 'val': val}


class ParasiticOppNet:
    def __init__(self, ckpt_path, device=None):
        self.device = device or torch.device('cuda')
        self.brain = build_s42_brain(self.device)
        self.brain.eval()
        w = load_s42_weights()
        self.dqn = DQN(version=4).to(self.device)
        self.dqn.load_state_dict(w['current_dqn'])
        self.dqn.eval()
        self.enc = self.brain.encoder.net
        self.prefix = self.enc[:37]
        self.s42_tail = self.enc[37:]
        st = torch.load(ckpt_path, map_location='cpu', weights_only=True)
        self.ckpt = st
        self.opp = OppNet(brain=self.brain).to(self.device)
        self.opp.load_trainable_state_dict(st['state_dict'])
        self.opp.eval()
        self.temps = st.get('calibration') or {'wait_temp': 1.0, 'tenpai_temp': 1.0}
        self.graphs = {}
        self.static = {}

    def s42_prefix(self, obs):
        with torch.inference_mode(), torch.autocast('cuda', dtype=torch.bfloat16):
            return self.prefix(obs)

    def s42_tail_from_prefix(self, h, masks):
        with torch.inference_mode(), torch.autocast('cuda', dtype=torch.bfloat16):
            phi = self.brain.actv(self.s42_tail(h))
            return self.dqn(phi, masks)

    def opp_prefix(self, h):
        with torch.inference_mode(), torch.autocast('cuda', dtype=torch.bfloat16):
            f = self.opp.feature_from_prefix(h)
            out = self.opp.heads_from_feature(f)
        return apply_calibration(out, self.temps)

    def build_graph(self, n):
        if n in self.graphs:
            return
        self.opp.eval()
        h0 = torch.zeros(n, 192, 34, device=self.device, dtype=torch.bfloat16)
        s = torch.cuda.Stream()
        s.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(s), torch.inference_mode(), torch.autocast('cuda', dtype=torch.bfloat16):
            for _ in range(3):
                f = self.opp.feature_from_prefix(h0)
                out = self.opp.heads_from_feature(f)
                _ = apply_calibration(out, self.temps)
        torch.cuda.current_stream().wait_stream(s)
        torch.cuda.synchronize()
        g = torch.cuda.CUDAGraph()
        with torch.cuda.graph(g), torch.inference_mode(), torch.autocast('cuda', dtype=torch.bfloat16):
            f = self.opp.feature_from_prefix(h0)
            out = self.opp.heads_from_feature(f)
            cal = apply_calibration(out, self.temps)
        self.graphs[n] = g
        self.static[n] = (h0, cal)

    def opp_graph(self, h):
        n = int(h.shape[0])
        self.build_graph(n)
        h0, cal = self.static[n]
        h0.copy_(h)
        self.graphs[n].replay()
        return cal


def parity_check():
    from dataset import OppDataset
    dev = torch.device('cuda')
    man = json.load(open(os.path.join(C.CACHE, 'manifest.json'), encoding='utf-8'))
    e = [x for x in man['entries'] if x['split'] == 'val'][0]
    it = next(iter(OppDataset('val', [e], 0, False)))
    obs = torch.from_numpy(it['obs'][None]).to(dev)
    brain = build_s42_brain(dev)
    brain.eval()
    w = load_s42_weights()
    dqn = DQN(version=4).to(dev)
    dqn.load_state_dict(w['current_dqn'])
    dqn.eval()
    masks = torch.zeros(1, 46, dtype=torch.bool, device=dev)
    masks[:, :6] = True
    with torch.inference_mode(), torch.autocast('cuda', dtype=torch.bfloat16):
        phi = brain(obs)
        q0 = dqn(phi, masks).float()
        enc = brain.encoder.net
        h = enc[:37](obs)
        phi2 = brain.actv(enc[37:](h))
        q1 = dqn(phi2, masks).float()
    diff_valid = float((q0[masks] - q1[masks]).abs().max())
    diff_all = float((q0 - q1).abs().max())
    return diff_valid, diff_all


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ckpt', default=os.path.join(C.ROOT, '.workbuddy', 'mortal',
                                                   'checkpoints', 'oppnet', 'oppnet_best.pth'))
    ap.add_argument('--out', default=os.path.join(HERE, 'latency_result.json'))
    args = ap.parse_args()
    dev = torch.device('cuda')
    diff_valid, diff_all = parity_check()
    print('s42_Q_parity_valid_max_abs', diff_valid, 'all', diff_all, flush=True)
    if os.path.isfile(args.ckpt):
        runner = ParasiticOppNet(args.ckpt, dev)
    else:
        brain = build_s42_brain(dev)
        runner = object.__new__(ParasiticOppNet)
        runner.device = dev
        runner.brain = brain
        runner.opp = OppNet(brain=brain).to(dev).eval()
        runner.enc = brain.encoder.net
        runner.prefix = runner.enc[:37]
        runner.s42_tail = runner.enc[37:]
        w = load_s42_weights()
        runner.dqn = DQN(version=4).to(dev)
        runner.dqn.load_state_dict(w['current_dqn'])
        runner.dqn.eval()
        runner.temps = {'wait_temp': 1.0, 'tenpai_temp': 1.0}
        runner.graphs = {}
        runner.static = {}
        runner.ckpt = {}
    res = {'s42_q_max_abs_diff_valid': diff_valid,
           's42_q_max_abs_diff_all': diff_all, 'batch': {}}
    torch.cuda.reset_peak_memory_stats()
    base_mem = torch.cuda.memory_allocated() / 1e6
    for bs in (1, 32):
        obs = (torch.rand(bs, 1012, 34, device=dev) < 0.05).float()
        h = runner.s42_prefix(obs)
        for _ in range(10):
            _ = runner.opp_prefix(h)
            _ = runner.opp_graph(h)
        torch.cuda.synchronize()
        eager_ts = []
        graph_ts = []
        for _ in range(100):
            torch.cuda.synchronize()
            t = time.perf_counter()
            _ = runner.opp_prefix(h)
            torch.cuda.synchronize()
            eager_ts.append((time.perf_counter() - t) * 1000.0)
            t = time.perf_counter()
            _ = runner.opp_graph(h)
            torch.cuda.synchronize()
            graph_ts.append((time.perf_counter() - t) * 1000.0)

        def pct(xs, q):
            return float(np.percentile(xs, q))
        res['batch'][str(bs)] = {
            'branch_eager_ms_p50': pct(eager_ts, 50),
            'branch_eager_ms_p90': pct(eager_ts, 90),
            'branch_graph_ms_p50': pct(graph_ts, 50),
            'branch_graph_ms_p90': pct(graph_ts, 90),
            'branch_graph_ms_mean': float(np.mean(graph_ts)),
        }
        print('bs', bs, res['batch'][str(bs)], flush=True)
    max_mem = torch.cuda.max_memory_allocated() / 1e6
    res['memory_mb'] = {'base_after_load': base_mem, 'peak': max_mem, 'delta': max_mem - base_mem}
    res['params_total'] = nparams(runner.opp)
    res['params_trainable'] = sum(p.numel() for p in runner.opp.parameters() if p.requires_grad)
    res['gate_batch1_graph_ms_p50_le_2'] = res['batch']['1']['branch_graph_ms_p50'] <= 2.0
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
