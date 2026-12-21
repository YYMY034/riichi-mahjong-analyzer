import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np

import base as B
import grp_pot as G
from a1_scale import final_pts


def pot(e, grp, p):
    return G.e_pt(grp, G.stage_of(e), int(e.get('honba', 0)), int(e.get('kyotaku', 0)),
                  [int(x) for x in e.get('scores') or []], p, int(e.get('oya', 0)))[0]


def main():
    grp = G.load()
    xs = []
    ys = []
    stg = []
    files = sorted(glob.glob(os.path.join(B.CACHE, 'a1', '*.npz')))
    for f in files:
        d = np.load(f, allow_pickle=True)
        uuid = str(d['uuid'])
        path = os.path.join(B.IO.C.VAL_DIR, uuid + '.jsonl')
        try:
            fp = final_pts(path)
            evs = B.read_lines(path)
        except BaseException:
            continue
        if fp is None:
            continue
        idx = d['idx'].astype(int)
        actor = d['actor'].astype(int)
        q = d['q'].astype(np.float64)
        mask = d['mask'].astype(bool)
        qm = np.where(mask, q, -1e30).max(1)
        starts = [i for i, e in enumerate(evs) if e.get('type') == 'start_kyoku'
                  and len(e.get('scores') or []) == 4]
        pos = 0
        for k, si in enumerate(starts):
            nxt_s = starts[k + 1] if k + 1 < len(starts) else None
            if nxt_s is None:
                nxt = fp
            else:
                nxt = [pot(evs[nxt_s], grp, p) for p in range(4)]
            phi = [pot(evs[si], grp, p) for p in range(4)]
            st = G.stage_of(evs[si])
            end_i = nxt_s if nxt_s is not None else len(evs)
            while pos < len(idx) and idx[pos] < end_i:
                if idx[pos] >= si:
                    xs.append(float(qm[pos]))
                    ys.append(nxt[actor[pos]] - phi[actor[pos]])
                    stg.append(st)
                pos += 1
    x = np.asarray(xs)
    y = np.asarray(ys)
    stg = np.asarray(stg)
    a0 = float((x * y).sum() / (x * x).sum())
    A = np.stack([x, np.ones_like(x)], 1)
    a1, b1 = np.linalg.lstsq(A, y, rcond=None)[0]
    out = {'n': int(len(x)), 'q_mean': float(x.mean()), 'y_mean': float(y.mean()), 'q_std': float(x.std()),
           'y_std': float(y.std()), 'pt_per_q': a0, 'scale_with_intercept': float(a1),
           'intercept': float(b1), 'corr': float(np.corrcoef(x, y)[0, 1])}
    per = {}
    for s in range(12):
        m = stg == s
        if m.sum() > 200:
            xx = x[m]
            yy = y[m]
            per[str(s)] = {'n': int(m.sum()), 'pt_per_q': float((xx * yy).sum() / (xx * xx).sum()),
                           'corr': float(np.corrcoef(xx, yy)[0, 1]), 'q_mean': float(xx.mean()),
                           'y_mean': float(yy.mean())}
    out['per_stage'] = per
    edges = [-1e9, -1, -0.5, -0.25, -0.1, 0, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5, 1e9]
    bins = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (x >= lo) & (x < hi)
        if m.sum() > 50:
            bins.append({'lo': lo, 'hi': hi, 'n': int(m.sum()), 'q': float(x[m].mean()), 'y': float(y[m].mean())})
    out['q_bins'] = bins
    kp = json.load(open(os.path.join(B.CACHE, 'grp_hanchan.json'), encoding='utf-8'))
    kappa = float(kp['kappa_pt_per_1000'])
    out['kappa_pt_per_1000'] = kappa
    out['q_per_1000pts'] = kappa / a0
    B.dump_json(out, os.path.join(B.CACHE, 'a1_scale_kyoku.json'))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
