import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

import base as B

KEYS = ('q', 'mask', 'wait', 'ten', 'score', 'cats', 'loss', 'loss_r', 'opp_riichi', 'opp_tenpai',
        'riichi_all', 'tiles_left', 'safe', 'public', 'my_count')
EDGES = [0.0, 0.002, 0.005, 0.01, 0.02, 0.03, 0.05, 0.08, 0.12, 0.2, 0.3, 0.5, 1.01]


def load():
    files = sorted(glob.glob(os.path.join(B.CACHE, 'a1', '*.npz')))
    parts = [np.load(f) for f in files]
    out = {}
    for k in KEYS:
        out[k] = np.concatenate([p[k] for p in parts], axis=0)
    out['games'] = len(files)
    return out


def bins_of(pred, actual, edges=EDGES):
    rows = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (pred >= lo) & (pred < hi)
        if m.sum() > 100:
            rows.append({'lo': lo, 'hi': hi, 'n': int(m.sum()), 'pred': float(pred[m].mean()),
                         'actual': float(actual[m].mean()),
                         'ratio': float(actual[m].mean() / max(1e-9, pred[m].mean()))})
    return rows


def main():
    d = load()
    n = d['q'].shape[0]
    ar = np.arange(n)
    act = np.concatenate([np.load(f)['actor'] for f in sorted(glob.glob(os.path.join(B.CACHE, 'a1', '*.npz')))]).astype(np.int64)
    mask = d['mask'].astype(bool)
    ten = d['ten'].astype(np.float64)
    cond = d['wait'].astype(np.float64) / np.clip(ten, 0.05, 1.0)[:, :, None]
    p_eff = np.where(d['opp_riichi'] > 0, 1.0, ten)
    safe_all = d['safe'].astype(np.float64)
    safe = np.stack([safe_all[ar, (act + k + 1) % 4] for k in range(3)], axis=1)
    prank = (p_eff[:, :, None] * cond * (1.0 - safe)).sum(1)
    risk = prank * d['score'].astype(np.float64).sum(1)[:, None]
    loss = d['loss'].astype(np.int64)
    loss_r = d['loss_r'].astype(np.int64)
    dealt = ((loss > 0) | (loss_r > 0)).astype(np.float64)
    hm = d['my_count'] > 0
    unmasked = hm & ((d['public'] + d['my_count']) < 4)
    any_ri = d['riichi_all'].sum(1) > 0
    tl = d['tiles_left']
    otp = d['opp_tenpai'].astype(bool)
    out = {'games': int(d['games']), 'decisions': int(n)}
    rows = []
    for name, m in (('all', unmasked), ('no_riichi', unmasked & ~any_ri[:, None]),
                    ('riichi_present', unmasked & any_ri[:, None]),
                    ('early_tl_ge_40', unmasked & (tl >= 40)[:, None]),
                    ('late_tl_lt_20', unmasked & (tl < 20)[:, None]),
                    ('any_opp_tenpai', unmasked & (otp.sum(1) > 0)[:, None])):
        x = prank[m]
        y = dealt[m]
        if 0 < y.sum() < len(y):
            k1 = max(1, len(x) // 100)
            rows.append({'slice': name, 'n': int(m.sum()), 'pos': int(y.sum()), 'base_rate': float(y.mean()),
                         'auc_p': float(roc_auc_score(y, x)), 'auc_risk': float(roc_auc_score(y, risk[m])),
                         'lift_top1pct': float(y[np.argsort(-x)[:k1]].mean() / max(1e-9, y.mean()))})
    out['tile_level'] = rows
    x = prank[unmasked]
    y = dealt[unmasked]
    out['p_calib_bins'] = bins_of(x, y)
    pc = np.clip(x, 1e-6, 1 - 1e-6)
    lg = np.log(pc / (1.0 - pc))
    sub = np.arange(len(x)) % 9 == 0
    lr = LogisticRegression(C=1.0, max_iter=2000)
    lr.fit(lg[sub, None], y[sub])
    z = lr.predict_proba(lg[:, None])[:, 1]
    out['platt_coef'] = [float(lr.coef_[0][0]), float(lr.intercept_[0])]
    out['p_calib_bins_platt'] = bins_of(z, y)
    mc = d['my_count']
    top = []
    for i in np.nonzero(mask[:, :37].any(1))[0]:
        ts = np.nonzero(mask[i, :37])[0]
        tt = np.array([int(t) if t <= 33 else int(B.BASE_OF_AKA[int(t)]) for t in ts])
        keep = mc[i, tt] > 0
        ts = ts[keep]
        tt = tt[keep]
        if len(ts) < 2:
            continue
        q = np.where(mask[i, :37], d['q'][i, :37], -1e30)
        a1 = int(np.argmax(q))
        if not mask[i, a1] or a1 > 36:
            continue
        t1 = int(a1) if a1 <= 33 else int(B.BASE_OF_AKA[a1])
        if loss[i, t1] <= 0 and loss_r[i, t1] <= 0:
            continue
        am = int(np.argmax(prank[i, tt]))
        top.append((int(tt[am] == t1), int(am == int(np.where(ts == a1)[0][0])), len(ts)))
    top = np.asarray(top)
    out['s42_dealin_events'] = int(len(top))
    out['oppnet_top_risk_equals_dealt_tile'] = float(top[:, 0].mean()) if len(top) else None
    out['oppnet_top_risk_equals_s42_tile'] = float(top[:, 1].mean()) if len(top) else None
    out['uniform_expected'] = float(np.mean(1.0 / top[:, 2])) if len(top) else None
    tc = []
    for c in range(4):
        m = d['cats'] == c
        tc.append({'cat': c, 'n': int(m.sum()), 'true_tenpai_rate': float(otp[m].mean()),
                   'mean_prob': float(ten[m].mean()),
                   'auc': float(roc_auc_score(otp[m], ten[m])) if 0 < otp[m].sum() < m.sum() else None})
    out['tenpai_by_cat'] = tc
    vals = []
    for i in np.nonzero((loss > 0).any(1))[0]:
        ts = np.nonzero(loss[i] > 0)[0]
        for k in range(3):
            if otp[i, k] and (p_eff[i, k] * cond[i, k, ts] > 0.02).any():
                vals.append((float(d['score'][i, k]), float(np.max(loss[i, ts]))))
    vals = np.asarray(vals) if vals else np.zeros((0, 2))
    out['value_pairs'] = int(len(vals))
    out['value_pred_median'] = float(np.median(vals[:, 0])) if len(vals) else None
    out['value_actual_median'] = float(np.median(vals[:, 1])) if len(vals) else None
    out['value_pred_mean'] = float(vals[:, 0].mean()) if len(vals) else None
    out['value_actual_mean'] = float(vals[:, 1].mean()) if len(vals) else None
    B.dump_json(out, os.path.join(B.CACHE, 'display_eval.json'))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
