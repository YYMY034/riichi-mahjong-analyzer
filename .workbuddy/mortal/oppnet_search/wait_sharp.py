import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np

import base as B

GRID = [0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 6.0, 10.0, 1e6]


def load():
    import glob
    files = sorted(glob.glob(os.path.join(B.CACHE, 'a1', '*.npz')))
    parts = [np.load(f) for f in files]
    out = {}
    for k in ('wait', 'ten', 'true_wait', 'opp_tenpai', 'opp_riichi', 'opp_furi', 'my_count', 'public',
              'safe', 'actor'):
        out[k] = np.concatenate([p[k] for p in parts], axis=0)
    return out


def hit_curve(p, mask_ok, truth, cs):
    p = np.clip(p, 1e-6, 1.0 - 1e-6)
    lg = np.log(p / (1.0 - p))
    res = []
    for c in cs:
        z = c * lg
        z = np.where(mask_ok, z, -1e30)
        z = z - z.max(axis=1, keepdims=True)
        q = np.exp(z)
        q = q / q.sum(axis=1, keepdims=True)
        res.append(float((q * truth).sum(axis=1).mean()))
    return res


def ce_curve(p, mask_ok, truth, cs):
    p = np.clip(p, 1e-6, 1.0 - 1e-6)
    lg = np.log(p / (1.0 - p))
    tgt = truth * mask_ok
    keep = tgt.sum(1) > 0
    tgt = tgt[keep] / tgt[keep].sum(1, keepdims=True)
    lg = lg[keep]
    mo = mask_ok[keep]
    res = []
    for c in cs:
        z = c * lg
        z = np.where(mo, z, -1e30)
        z = z - z.max(axis=1, keepdims=True)
        lq = z - np.log(np.exp(z).sum(axis=1, keepdims=True))
        res.append(float(-(tgt * lq).sum(1).mean()))
    return res


def main():
    d = load()
    n = d['wait'].shape[0]
    ar = np.arange(n)
    act = d['actor'].astype(np.int64)
    safe = np.stack([d['safe'][ar, (act + k + 1) % 4] for k in range(3)], axis=1).astype(bool)
    flat = n * 3
    p = d['wait'].reshape(flat, 34).astype(np.float64)
    truth = d['true_wait'].reshape(flat, 34).astype(np.float64)
    ten = d['opp_tenpai'].reshape(flat).astype(bool)
    ri = d['opp_riichi'].reshape(flat).astype(bool)
    furi = d['opp_furi'].reshape(flat).astype(bool)
    mc = np.repeat(d['my_count'][:, None, :], 3, axis=1).reshape(flat, 34)
    pub = np.repeat(d['public'][:, None, :], 3, axis=1).reshape(flat, 34)
    sf = safe.reshape(flat, 34)
    ok = ((pub + mc) < 4) & ~sf
    has = truth.sum(1) > 0
    top1 = truth[np.arange(flat), np.where(ok, p, -1.0).argmax(1)] > 0
    out = {'rows_tenpai': int(ten.sum()), 'rows_tenpai_with_wait': int((ten & has).sum()),
           'riichi_tenpai': int((ten & ri).sum()), 'nonriichi_tenpai': int((ten & ~ri).sum())}
    for name, sel in (('tenpai', ten & has), ('riichi', ten & ri & has),
                      ('nonriichi', ten & ~ri & has), ('nonriichi_notfuriten', ten & ~ri & has & ~furi)):
        m = sel
        if m.sum() < 20:
            continue
        curve = hit_curve(p[m], ok[m], truth[m], GRID)
        uni = float(((truth[m] * ok[m]).sum(1) / np.maximum(1, ok[m].sum(1))).mean()) if ok[m].any() else None
        ce = ce_curve(p[m], ok[m], truth[m], GRID)
        out[name] = {'n': int(m.sum()), 'curve': dict((str(c), round(v, 4)) for c, v in zip(GRID, curve)),
                     'ce': dict((str(c), round(v, 4)) for c, v in zip(GRID, ce)),
                     'ce_best_c': float(GRID[int(np.argmin(ce))]),
                     'best_c': float(GRID[int(np.argmax(curve))]), 'best_hit': float(max(curve)),
                     'hit_c1': curve[GRID.index(1.0)], 'top1_hit': float(top1[m].mean()),
                     'uniform_hit': uni, 'mean_n_ok': float(ok[m].sum(1).mean())}
    b = out['tenpai']
    c_all = b['ce_best_c']
    per = []
    half = (ten & has).nonzero()[0]
    rng = np.random.RandomState(7)
    fold = rng.randint(2, size=flat)
    for f in (0, 1):
        tr = (ten & has) & (fold == f)
        te = (ten & has) & (fold != f)
        ce = ce_curve(p[tr], ok[tr], truth[tr], GRID)
        c = GRID[int(np.argmin(ce))]
        per.append({'fold': f, 'c': float(c), 'test_hit': hit_curve(p[te], ok[te], truth[te], [c])[0],
                    'test_hit_c1': hit_curve(p[te], ok[te], truth[te], [1.0])[0],
                    'test_hit_top1': hit_curve(p[te], ok[te], truth[te], [1e6])[0]})
    out['cv'] = per
    out['c'] = c_all
    B.dump_json(out, os.path.join(B.CACHE, 'wait_sharp.json'))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
