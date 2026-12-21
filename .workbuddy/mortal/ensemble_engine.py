import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'lab', 'arena'))
sys.path.insert(0, os.path.join(HERE, 'vendored'))

import numpy as np
import torch
from torch.distributions import Categorical

from model import Brain, DQN

NAME_TO_PATH = {
    's42': os.path.join(HERE, 'weights', 's42-inference.pth'),
    '582500': os.path.join(HERE, 'weights', 'mortal_582500.pth'),
    '298k': os.path.join(HERE, 'mortal_298k.pth'),
}
GRAPH_BUCKETS = (1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024)


def resolve_spec(spec):
    out = []
    for part in str(spec or '').split(','):
        part = part.strip()
        if not part:
            continue
        if '=' in part:
            name, coef = part.split('=', 1)
            name = name.strip()
            coef = float(coef)
        else:
            name, coef = part, 1.0
        path = NAME_TO_PATH.get(name, name)
        if not os.path.isfile(path):
            raise FileNotFoundError('missing weight: %s' % path)
        out.append((path, coef))
    if not out:
        raise ValueError('empty ensemble spec')
    tot = sum(c for _, c in out)
    return [(p, c / tot) for p, c in out]


def _load_single(path, device):
    st = torch.load(path, map_location='cpu', weights_only=True)
    cfg = st.get('config') or {}
    ctl = cfg.get('control') or {}
    rs = cfg.get('resnet') or {}
    ver = int(ctl.get('version', 4))
    blocks = int(rs.get('num_blocks', 40))
    ch = int(rs.get('conv_channels', 192))
    brain = Brain(version=ver, num_blocks=blocks, conv_channels=ch)
    dqn = DQN(version=ver)
    brain.load_state_dict(st['mortal'])
    dqn.load_state_dict(st['current_dqn'])
    brain.to(device).eval()
    dqn.to(device).eval()
    return brain, dqn, ver


def _sample_top_p(logits, p):
    if p >= 1:
        return Categorical(logits=logits).sample()
    if p <= 0:
        return logits.argmax(-1)
    probs = logits.softmax(-1)
    probs_sort, probs_idx = probs.sort(-1, descending=True)
    probs_sum = probs_sort.cumsum(-1)
    mask = probs_sum - probs_sort > p
    probs_sort[mask] = 0.
    sampled = probs_idx.gather(-1, probs_sort.multinomial(1)).squeeze(-1)
    return sampled


class EnsembleMortalEngine:
    def __init__(self, models, mode='center', temp=1.0, device=None,
                 version=4, enable_amp=True, enable_quick_eval=True,
                 enable_rule_based_agari_guard=True, name='Ensemble',
                 boltzmann_epsilon=0.0, boltzmann_temp=1.0, top_p=1.0,
                 use_cuda_graph=True):
        self.engine_type = 'mortal'
        self.device = device or torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        self.mode = mode
        self.temp = float(temp)
        self.version = version
        self.is_oracle = False
        self.enable_amp = enable_amp
        self.enable_quick_eval = enable_quick_eval
        self.enable_rule_based_agari_guard = enable_rule_based_agari_guard
        self.name = name
        self.boltzmann_epsilon = boltzmann_epsilon
        self.boltzmann_temp = boltzmann_temp
        self.top_p = top_p
        self.model_paths = []
        self.weights = []
        self.models = []
        for path, coef in models:
            brain, dqn, ver = _load_single(path, self.device)
            self.models.append((brain, dqn))
            self.weights.append(float(coef))
            self.model_paths.append(path)
        self._w = torch.tensor(self.weights, device=self.device, dtype=torch.float32)
        self._graphs = {}
        self._obs_shape = (1012, 34)
        self._amp_dtype = torch.bfloat16
        if self.device.type == 'cuda':
            torch.backends.cudnn.benchmark = True
        if use_cuda_graph and self.device.type == 'cuda':
            self._capture(1)

    def _amp_ctx(self):
        return torch.autocast(self.device.type, enabled=self.enable_amp, dtype=self._amp_dtype)

    def _capture(self, bucket):
        dev = self.device
        so = torch.zeros(bucket, *self._obs_shape, device=dev)
        sm = torch.zeros(bucket, 46, dtype=torch.bool, device=dev)
        sm[:, 0] = True
        side = torch.cuda.Stream()
        side.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(side), self._amp_ctx(), torch.inference_mode():
            for _ in range(2):
                outs = [dqn(brain(so), sm) for brain, dqn in self.models]
        torch.cuda.current_stream().wait_stream(side)
        g = torch.cuda.CUDAGraph()
        with torch.cuda.graph(g), self._amp_ctx(), torch.inference_mode():
            outs = [dqn(brain(so), sm) for brain, dqn in self.models]
        self._graphs[bucket] = (g, so, sm, outs)

    def _pick_bucket(self, n):
        for b in GRAPH_BUCKETS:
            if n <= b:
                return b
        return None

    def _forward_graph(self, bucket, obs_t, masks_t):
        rec = self._graphs.get(bucket)
        if rec is None:
            self._capture(bucket)
            rec = self._graphs[bucket]
        g, so, sm, outs = rec
        n = obs_t.shape[0]
        so[:n].copy_(obs_t)
        if n < bucket:
            so[n:].zero_()
        sm.zero_()
        sm[:n].copy_(masks_t)
        sm[n:, 0] = True
        g.replay()
        return [o[:n] for o in outs]

    def _forward_eager(self, obs_t, masks_t):
        with self._amp_ctx(), torch.inference_mode():
            return [dqn(brain(obs_t), masks_t).float() for brain, dqn in self.models]

    def _fuse(self, qs, masks_t):
        qstack = torch.stack(qs, dim=0).float()
        m = masks_t.unsqueeze(0)
        cnt = masks_t.sum(-1, keepdim=True).float().clamp(min=1).unsqueeze(0)
        q_safe = qstack.masked_fill(~m, 0.0)
        if self.mode == 'center':
            mean = q_safe.sum(-1, keepdim=True) / cnt
            v = q_safe - mean
        elif self.mode == 'zscore':
            mean = q_safe.sum(-1, keepdim=True) / cnt
            var = (((q_safe - mean) ** 2)).sum(-1, keepdim=True) / cnt
            v = (q_safe - mean) / (torch.sqrt(var) + 1e-6)
        elif self.mode == 'logprob':
            logits = (q_safe / self.temp).masked_fill(~m, float('-inf'))
            v = torch.log_softmax(logits, dim=-1)
        else:
            raise ValueError('unknown mode %s' % self.mode)
        q_ens = (v * self._w[:, None, None]).sum(0)
        return q_ens.masked_fill(~masks_t, float('-inf'))

    def react_batch(self, obs, masks, invisible_obs):
        obs_t = torch.as_tensor(np.stack(obs, axis=0), device=self.device)
        masks_t = torch.as_tensor(np.stack(masks, axis=0), device=self.device).bool()
        n = obs_t.shape[0]
        bucket = self._pick_bucket(n) if self.device.type == 'cuda' else None
        if bucket is not None:
            if bucket > 1 and bucket not in self._graphs:
                self._capture(bucket)
            qs = self._forward_graph(bucket, obs_t, masks_t)
            q_ens = self._fuse(qs, masks_t)
        else:
            with torch.autocast(self.device.type, enabled=self.enable_amp, dtype=self._amp_dtype), \
                    torch.inference_mode():
                qs = []
                for brain, dqn in self.models:
                    qs.append(dqn(brain(obs_t), masks_t).float())
                q_ens = self._fuse(qs, masks_t)
        if self.boltzmann_epsilon > 0:
            is_greedy = torch.full((n,), 1 - self.boltzmann_epsilon,
                                   device=self.device).bernoulli().to(torch.bool)
            logits = (q_ens / self.boltzmann_temp).masked_fill(~masks_t, -torch.inf)
            sampled = _sample_top_p(logits, self.top_p)
            actions = torch.where(is_greedy, q_ens.argmax(-1), sampled)
        else:
            is_greedy = torch.ones(n, dtype=torch.bool, device=self.device)
            actions = q_ens.argmax(-1)
        return actions.tolist(), q_ens.tolist(), masks_t.tolist(), is_greedy.tolist()
