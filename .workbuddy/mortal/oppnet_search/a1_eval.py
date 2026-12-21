import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
from sklearn.metrics import roc_auc_score

import base as B
import shanten as S

TAUS = (0.35, 0.60)
LAMS = (0.15, 0.30, 0.60)


def load():
    files = sorted(glob.glob(os.path.join(B.CACHE, 'a1', '*.npz')))
    if not files:
        return None
    parts = [np.load(f) for f in files]
    out = {}
    for k in parts[0].files:
        if k in ('uuid', 'n'):
            continue
        out[k] = np.concatenate([p[k] for p in parts], axis=0)
    out['games'] = len(files)
    return out


def tile_of(a, reach_tile):
    t = np.full(a.shape, -1, dtype=np.int64)
    m1 = a <= 33
    t[m1] = a[m1]
    m2 = (a >= 34) & (a <= 36)
    t[m2] = np.asarray([B.BASE_OF_AKA[int(x)] for x in a[m2]])
    m3 = a == 37
    t[m3] = reach_tile[m3]
    return t


def loss_of(loss, loss_r, a, t):
    out = loss[np.arange(len(t)), np.maximum(t, 0)].astype(np.int64)
    red = (a >= 34) & (a <= 36)
    if red.any():
        lr = loss_r[np.arange(len(t))[red], t[red]]
        cur = out[red]
        out[red] = np.maximum(cur, lr)
    out[t < 0] = 0
    return out


def main():
    d = load()
    if d is None:
        print('no cache')
        return
    n = d['q'].shape[0]
    q = d['q'].astype(np.float64)
    mask = d['mask'].astype(bool)
    ar = np.arange(n)
    qm = np.where(mask, q, -1e30)
    a1 = qm.argmax(1)
    qm2 = qm.copy()
    qm2[ar, a1] = -1e30
    a2 = qm2.argmax(1)
    valid = mask[ar, a1] & mask[ar, a2]
    gap = qm[ar, a1] - qm2[ar, a2]
    rt = d['reach_tile'].astype(np.int64)
    t1 = tile_of(a1, rt)
    t2 = tile_of(a2, rt)
    cand = valid & (a1 <= 36) & (a2 <= 36)
    ten = d['ten'].astype(np.float64)
    cond = d['wait'].astype(np.float64) / np.clip(ten, 0.05, 1.0)[:, :, None]
    p_eff = np.where(d['opp_riichi'] > 0, 1.0, ten)
    safe_all = d['safe'].astype(np.float64)
    ar0 = np.arange(n)
    act = d['actor'].astype(np.int64)
    safe = np.stack([safe_all[ar0, (act + k + 1) % 4] for k in range(3)], axis=1)
    risk_all = (p_eff[:, :, None] * cond * d['score'][:, :, None] * (1.0 - safe)).sum(1)
    pany_all = (p_eff[:, :, None] * cond * (1.0 - safe)).sum(1)
    L1 = loss_of(d['loss'], d['loss_r'], a1, t1)
    L2 = loss_of(d['loss'], d['loss_r'], a2, t2)
    kp = json.load(open(os.path.join(B.CACHE, 'grp_hanchan.json'), encoding='utf-8'))
    sc = json.load(open(os.path.join(B.CACHE, 'a1_scale_kyoku.json'), encoding='utf-8'))
    kappa = float(kp['kappa_pt_per_1000'])
    mode = sys.argv[1] if len(sys.argv) > 1 else 'slope'
    ptq = float(sc['scale_with_intercept']) if mode == 'slope' else float(sc['pt_per_q'])
    out = {'games': int(d['games']), 'decisions': int(n), 'kappa': kappa, 'scale_mode': mode,
           'pt_per_q': ptq, 'q_per_1000pts': kappa / 1000.0 / ptq,
           'scale_fit': {k: sc[k] for k in ('pt_per_q', 'scale_with_intercept', 'intercept', 'corr', 'n')}}
    out['s42_top1_dealin_rate_all_cand'] = float((L1[cand] > 0).mean())
    out['s42_top2_dealin_rate_all_cand'] = float((L2[cand] > 0).mean())
    out['s42_top1_avg_loss_all_cand'] = float(L1[cand].mean())
    out['pre_reach_decisions'] = int((d['kind'] == 1).sum())
    out['human_top1_agree'] = float((d['actual_tile'][cand] == t1[cand]).mean())
    mc = d['my_count']
    pub = d['public']
    hm = mc > 0
    masked = hm & (pub + mc >= 4)
    act = (d['loss'] > 0).astype(np.float64)
    diag = {}
    for name, m in (('hand_tiles_all', hm), ('hand_tiles_masked_vis4', masked),
                    ('hand_tiles_unmasked', hm & ~masked)):
        x = pany_all[m]
        y = act[m]
        diag[name] = {'n': int(m.sum()), 'actual_rate': float(y.mean()), 'mean_pred': float(x.mean()),
                      'auc': float(roc_auc_score(y, x)) if 0 < y.sum() < len(y) else None}
    ri = d['opp_riichi'].sum(1) > 0
    diag['riichi_opp_rows_top1'] = {'n': int((cand & ri).sum()),
                                    's42_top1_dealin_rate': float((L1[cand & ri] > 0).mean()),
                                    's42_top2_dealin_rate': float((L2[cand & ri] > 0).mean()),
                                    'mean_risk_top1': float(risk_all[ar[cand & ri], t1[cand & ri]].mean())}
    bins = []
    edges = [0.0, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.35, 0.5, 1.01]
    x = pany_all[hm & ~masked]
    y = act[hm & ~masked]
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (x >= lo) & (x < hi)
        if m.sum():
            bins.append({'lo': lo, 'hi': hi, 'n': int(m.sum()), 'pred': float(x[m].mean()),
                         'actual': float(y[m].mean())})
    diag['calibration_unmasked'] = bins
    out['diagnostics'] = diag
    cfgs = []
    for tau in TAUS:
        trig = cand & (gap < tau)
        for lam in LAMS:
            beta = lam * kappa / 1000.0 / ptq
            s1 = qm[ar, a1] - beta * risk_all[ar, np.maximum(t1, 0)]
            s2 = qm2[ar, a2] - beta * risk_all[ar, np.maximum(t2, 0)]
            ch = trig & (s2 > s1)
            l1 = L1[ch]
            l2 = L2[ch]
            avoided = (l1 > 0) & (l2 == 0)
            newdeal = (l1 == 0) & (l2 > 0)
            both = (l1 > 0) & (l2 > 0)
            big = avoided & (l1 >= 5200) & (d['loss_ri'][ch, t1[ch]] == 0)
            same = ch & (d['actual_tile'] == t1)
            same_l1 = L1[same]
            retreat = breakt = 0
            for i in np.nonzero(ch)[0]:
                sa = S.after_discard(mc[i], t1[i], int(d['nm'][i]))
                sb = S.after_discard(mc[i], t2[i], int(d['nm'][i]))
                retreat += int(sb > sa)
                breakt += int(sa == 0 and sb > 0)
            pts_saved = int(l1.sum() - l2.sum())
            qloss = float(gap[ch].sum())
            cfgs.append({
                'tau': tau, 'lam': lam, 'beta': beta,
                'trigger': int(trig.sum()), 'trigger_rate_all': float(trig.sum() / n),
                'trigger_rate_cand': float(trig.sum() / max(1, cand.sum())),
                'changed': int(ch.sum()), 'changed_per_trigger': float(ch.sum() / max(1, trig.sum())),
                'trigger_top1_dealins': int((L1[trig] > 0).sum()),
                'trigger_top1_dealin_rate': float((L1[trig] > 0).mean()) if trig.any() else None,
                'avoided': int(avoided.sum()), 'avoided_pts': int(l1[avoided].sum()),
                'new_dealin': int(newdeal.sum()), 'new_dealin_pts': int(l2[newdeal].sum()),
                'both_dealin': int(both.sum()),
                'big_nonriichi_avoided': int(big.sum()), 'big_nonriichi_avoided_pts': int(l1[big].sum()),
                'same_as_human_changed': int(same.sum()),
                'same_as_human_dealins': int((same_l1 > 0).sum()),
                'pts_saved': pts_saved, 'q_loss_sum': qloss,
                'net_pt': kappa * pts_saved / 1000.0 - ptq * qloss, 'net_pt_q': kappa * pts_saved / 1000.0 / ptq - qloss,
                'retreat_shanten': retreat, 'break_tenpai': breakt,
            })
    out['configs'] = cfgs
    sel = sorted([c for c in cfgs if c['changed'] >= 20], key=lambda c: -c['net_pt'])[:2]
    out['selected'] = [(c['tau'], c['lam']) for c in sel]
    B.dump_json(out, os.path.join(B.CACHE, 'a1_eval_%s.json' % mode))
    print(json.dumps({k: v for k, v in out.items() if k != 'configs'}, ensure_ascii=False, indent=1))
    for c in cfgs:
        print(json.dumps(c, ensure_ascii=False))


if __name__ == '__main__':
    main()
