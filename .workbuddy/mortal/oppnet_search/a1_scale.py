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


def final_pts(path):
    evs = B.read_lines(path)
    fin = G.final_scores(path)
    if fin is None:
        return None
    last = max(i for i, e in enumerate(evs) if e.get('type') == 'start_kyoku')
    kt = 0
    for e in evs[last:]:
        if e.get('type') == 'reach_accepted':
            kt += 1
        elif e.get('type') == 'hora':
            kt = 0
    if kt > 0:
        top = max(range(4), key=lambda i: (fin[i], -i))
        fin = list(fin)
        fin[top] += 1000 * kt
    rk = G.rank_of(fin)
    return [B.PTS[r] for r in rk]


def main():
    grp = G.load()
    xs = []
    ys = []
    stg = []
    rows_g = []
    files = sorted(glob.glob(os.path.join(B.CACHE, 'a1', '*.npz')))
    for f in files:
        d = np.load(f, allow_pickle=True)
        uuid = str(d['uuid'])
        path = os.path.join(B.IO.C.VAL_DIR, uuid + '.jsonl')
        try:
            fp = final_pts(path)
        except BaseException:
            continue
        if fp is None:
            continue
        evs = B.read_lines(path)
        idx = d['idx'].astype(int)
        actor = d['actor'].astype(int)
        q = d['q'].astype(np.float64)
        mask = d['mask'].astype(bool)
        qm = np.where(mask, q, -1e30).max(1)
        phi = None
        pos = 0
        gx = []
        gy = []
        for i, e in enumerate(evs):
            if e.get('type') == 'start_kyoku':
                sc = [int(x) for x in e.get('scores') or []]
                if len(sc) == 4:
                    st = G.stage_of(e)
                    hb = int(e.get('honba', 0))
                    kt = int(e.get('kyotaku', 0))
                    oya = int(e.get('oya', 0))
                    phi = [G.e_pt(grp, st, hb, kt, sc, p, oya)[0] for p in range(4)]
                    cur_stage = st
                    continue
            while pos < len(idx) and idx[pos] == i:
                if phi is not None:
                    x = float(qm[pos])
                    y = fp[actor[pos]] - phi[actor[pos]]
                    xs.append(x)
                    ys.append(y)
                    stg.append(cur_stage)
                    gx.append(x)
                    gy.append(y)
                pos += 1
        if gx:
            gx = np.asarray(gx)
            gy = np.asarray(gy)
            rows_g.append((float(gx.mean()), float(gy.mean()), float((gx * gy).mean()), float((gx * gx).mean()), len(gx)))
    x = np.asarray(xs)
    y = np.asarray(ys)
    stg = np.asarray(stg)
    a0 = float((x * y).sum() / (x * x).sum())
    A = np.stack([x, np.ones_like(x)], 1)
    a1, b1 = np.linalg.lstsq(A, y, rcond=None)[0]
    out = {'n': int(len(x)), 'q_mean': float(x.mean()), 'y_mean': float(y.mean()), 'q_std': float(x.std()),
           'y_std': float(y.std()), 'scale_through_origin': a0, 'scale_with_intercept': float(a1),
           'intercept': float(b1), 'corr': float(np.corrcoef(x, y)[0, 1])}
    per = {}
    for s in range(12):
        m = stg == s
        if m.sum() > 200:
            xx = x[m]
            yy = y[m]
            per[str(s)] = {'n': int(m.sum()), 'scale': float((xx * yy).sum() / (xx * xx).sum()),
                           'corr': float(np.corrcoef(xx, yy)[0, 1]), 'q_mean': float(xx.mean()), 'y_mean': float(yy.mean())}
    out['per_stage'] = per
    qk = np.quantile(x, [0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99])
    out['q_quantiles'] = [float(v) for v in qk]
    bins = []
    edges = [-1e9, -20, -10, -4, -2, -1, -0.5, 0, 0.5, 1, 2, 4, 10, 1e9]
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (x >= lo) & (x < hi)
        if m.sum() > 50:
            bins.append({'lo': lo, 'hi': hi, 'n': int(m.sum()), 'q': float(x[m].mean()), 'y': float(y[m].mean())})
    out['q_bins'] = bins
    rg = np.asarray([r[:4] for r in rows_g])
    out['game_level_scale'] = float((rg[:, 2].mean()) / max(1e-9, rg[:, 3].mean()))
    B.dump_json(out, os.path.join(B.CACHE, 'a1_scale.json'))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
