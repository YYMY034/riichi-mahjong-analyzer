import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
import torch

import base as B
from engine import MortalEngine


def sample_obs(n_games=3):
    from libriichi.state import PlayerState
    man = json.load(open(os.path.join(B.IO.C.CACHE, 'manifest.json'), encoding='utf-8'))
    vals = [e for e in man['entries'] if e['split'] == 'val'][:n_games]
    obs, masks = [], []
    for e in vals:
        evs = B.IO.C.read_canonical_game(os.path.join(B.IO.C.VAL_DIR, e['uuid'] + '.jsonl'))
        states = [PlayerState(p) for p in range(4)]
        for ev in evs:
            if ev.get('type') == 'dahai':
                a = int(ev['actor'])
                if states[a].last_cans.can_discard:
                    o, m = states[a].encode_obs(4, False)
                    obs.append(o)
                    masks.append(m)
            js = json.dumps(ev, ensure_ascii=False)
            for st in states:
                st.update(js)
    return np.stack(obs, axis=0), np.stack(masks, axis=0).astype(bool)


def main():
    dev = torch.device('cuda')
    obs, masks = sample_obs()
    n = min(obs.shape[0], 1024)
    obs, masks = obs[:n], masks[:n]
    print('samples', n)
    rt = B.Runtime(dev)
    e16 = MortalEngine(rt.runner.brain, rt.runner.dqn, is_oracle=False, version=4,
                       device=dev, enable_amp=True, name='e16')
    e32 = MortalEngine(rt.runner.brain, rt.runner.dqn, is_oracle=False, version=4,
                       device=dev, enable_amp=False, name='e32')
    _, q16, _, _ = e16.react_batch(list(obs), list(masks), None)
    _, q32, _, _ = e32.react_batch(list(obs), list(masks), None)
    q16 = np.asarray(q16, dtype=np.float64)
    q32 = np.asarray(q32, dtype=np.float64)
    q16[~np.isfinite(q16)] = -1e30
    q32[~np.isfinite(q32)] = -1e30
    print('eager16_vs_eager32 top1_agree', float((q16.argmax(1) == q32.argmax(1)).mean()),
          'max_abs_dq', float(np.abs(q16 - q32)[masks].max()))
    out = {}
    for name, dt in (('fp16', torch.float16), ('bf16', torch.bfloat16), ('fp32', torch.float32)):
        g = B.S42Graph(rt.runner, dtype=dt)
        t0 = time.perf_counter()
        qg, h = g.q_np(obs, masks, want_h=True)
        a16 = float((qg.argmax(1) == q16.argmax(1)).mean())
        a32 = float((qg.argmax(1) == q32.argmax(1)).mean())
        d16 = float(np.abs(qg - q16)[masks].max())
        d32 = float(np.abs(qg - q32)[masks].max())
        cal = rt.opp(h[:8])
        with torch.inference_mode():
            ref = rt.runner.opp_prefix(h[:8])
        od = max(float(np.abs(cal[k].cpu().numpy() - ref[k].cpu().numpy()).max())
                 for k in ('wait_prob', 'tenpai_prob', 'hand_prob', 'val'))
        lat = {}
        for bs in (1, 2, 4, 8, 48, 64, 128, 256):
            o = torch.as_tensor(obs[:bs], device=dev)
            mk = torch.as_tensor(masks[:bs], device=dev)
            for _ in range(5):
                qq, hh = g.forward(o, mk, want_h=True)
                _ = rt.opp(hh)
            torch.cuda.synchronize()
            ts = []
            for _ in range(40):
                torch.cuda.synchronize()
                t = time.perf_counter()
                qq, hh = g.forward(o, mk, want_h=True)
                torch.cuda.synchronize()
                t1 = time.perf_counter()
                _ = rt.opp(hh)
                torch.cuda.synchronize()
                ts.append(((time.perf_counter() - t) * 1000.0, (time.perf_counter() - t1) * 1000.0))
        ts = np.asarray(ts)
        for bs in (1, 2, 4, 8, 48, 64, 128, 256):
            pass
        out[name] = {'agree_e16': a16, 'agree_e32': a32, 'max_dq16': d16, 'max_dq32': d32,
                     'opp_graph_vs_eager_maxdiff': od, 'capture_s': time.perf_counter() - t0}
        print(name, out[name], flush=True)
    g = B.S42Graph(rt.runner, dtype=torch.float16)
    for bs in (1, 2, 4, 8, 48, 64, 128, 256):
        o = torch.as_tensor(obs[:bs], device=dev)
        mk = torch.as_tensor(masks[:bs], device=dev)
        for _ in range(5):
            qq, hh = g.forward(o, mk, want_h=True)
            _ = rt.opp(hh)
        torch.cuda.synchronize()
        ts = []
        for _ in range(40):
            torch.cuda.synchronize()
            t = time.perf_counter()
            qq, hh = g.forward(o, mk, want_h=True)
            torch.cuda.synchronize()
            t1 = time.perf_counter()
            _ = rt.opp(hh)
            torch.cuda.synchronize()
            ts.append(((time.perf_counter() - t) * 1000.0, (time.perf_counter() - t1) * 1000.0))
        ts = np.asarray(ts)
        print('fp16 bs %d s42 p50 %.2f p90 %.2f | opp p50 %.2f p90 %.2f' % (
            bs, np.percentile(ts[:, 0], 50), np.percentile(ts[:, 0], 90),
            np.percentile(ts[:, 1], 50), np.percentile(ts[:, 1], 90)))
    cats = np.tile(np.array([[0, 1, 2]]), (8, 1))
    cal = rt.opp(h[:8])
    pr = rt.opp.probs(cal, cats)
    print('cat_ab', rt.opp.cat_ab, 'wait_temp', rt.opp.wait_temp)
    print('tenpai raw', cal['tenpai_prob'].cpu().numpy().round(4)[:3])
    print('tenpai cal', pr['tenpai'].round(4)[:3])
    print('score', pr['score'].round(0)[:3], 'hand_exp sum', pr['hand_exp'].sum(2).round(2)[:3])
    print('mem_mb', torch.cuda.max_memory_allocated() / 1e6)


if __name__ == '__main__':
    main()
