import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(MORTAL))
sys.path.insert(0, HERE)

import numpy as np

import torch
from torch import nn

EVAL_DIR = os.path.join(MORTAL, 'eval')
REPORT_MD = os.path.join(EVAL_DIR, 'hoad_h0_report_20261220.md')
REPORT_JSON = os.path.join(EVAL_DIR, 'hoad_h0_report_20261220.json')
RIDGE_ALPHA = 1.0
MLP_EPOCHS = 5
MLP_BS = 4096
MLP_LR = 1e-3
MLP_WD = 1e-4
MLP_HIDDEN = 128
SEED = 20261220
N_BOOT = 1000
THRESH = 0.005
PASS_FLIP = 0.015
STOP_FLIP = 0.010


def log(msg):
    sys.stderr.write('[h0_probe] %s\n' % msg)
    sys.stderr.flush()


def cluster_of(uuid_s, room_arr):
    out = []
    for u, r in zip(uuid_s, room_arr):
        out.append(str(u))
    return np.array(out, dtype=object)


def pearson(x, y):
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    xm = x.mean()
    ym = y.mean()
    vx = ((x - xm) ** 2).mean()
    vy = ((y - ym) ** 2).mean()
    if vx <= 0 or vy <= 0:
        return 0.0
    return float(((x - xm) * (y - ym)).mean() / math.sqrt(vx * vy))


def build_Xs(hpool, low, q_gap):
    return np.concatenate([hpool.astype(np.float32), low.astype(np.float32), q_gap[:, None].astype(np.float32)], axis=1)


def inter_block(low, is_top2):
    return np.stack([
        is_top2 * low[:, 2], is_top2 * low[:, 5], is_top2 * low[:, 3], is_top2 * low[:, 1],
        is_top2 * low[:, 0], is_top2 * low[:, 6]], axis=1).astype(np.float32)


def build_Xf(Xs, low, af, is_top2):
    return np.concatenate([Xs, af.astype(np.float32), inter_block(low, is_top2.astype(np.float32))], axis=1)


def standardize(Xtr, Xte):
    mu = Xtr.mean(axis=0, dtype=np.float64).astype(np.float32)
    sd = Xtr.std(axis=0, dtype=np.float64).astype(np.float32)
    sd[sd < 1e-6] = 1.0
    return (Xtr - mu) / sd, (Xte - mu) / sd, mu, sd


def ridge_fit_prep(Ztr):
    return (Ztr.T @ Ztr).astype(np.float64)


def ridge_solve(XtX, Ztr, ytr, alpha=RIDGE_ALPHA):
    ym = float(ytr.mean())
    Xty = (Ztr.T @ (ytr - ym)).astype(np.float64)
    A = XtX + alpha * np.eye(XtX.shape[0], dtype=np.float64)
    w = np.linalg.solve(A, Xty)
    return w.astype(np.float32), ym


def ridge_pred(Z, w, ym):
    return (Z @ w).astype(np.float64) + ym


def mlp_fit_predict(Ztr, ytr, Zte_list, seed=SEED, device='auto'):
    torch.manual_seed(seed)
    np.random.seed(seed)
    ym = float(ytr.mean())
    ys = float(ytr.std())
    if ys < 1e-9:
        ys = 1.0
    yn = ((ytr - ym) / ys).astype(np.float32)
    dev = torch.device('cuda' if (device == 'auto' and torch.cuda.is_available()) else ('cpu' if device == 'cpu' else device))
    Xt = torch.as_tensor(Ztr, device=dev)
    yt = torch.as_tensor(yn, device=dev).unsqueeze(1)
    net = nn.Sequential(nn.Linear(Ztr.shape[1], MLP_HIDDEN), nn.SiLU(), nn.Linear(MLP_HIDDEN, 1)).to(dev)
    opt = torch.optim.Adam(net.parameters(), lr=MLP_LR, weight_decay=MLP_WD)
    lossf = nn.MSELoss()
    n = Xt.shape[0]
    g = torch.Generator(device='cpu')
    g.manual_seed(seed)
    for ep in range(MLP_EPOCHS):
        perm = torch.randperm(n, generator=g)
        for i in range(0, n, MLP_BS):
            idx = perm[i:i + MLP_BS].to(dev)
            opt.zero_grad(set_to_none=True)
            out = net(Xt[idx])
            loss = lossf(out, yt[idx])
            loss.backward()
            opt.step()
    net.eval()
    preds = []
    with torch.inference_mode():
        for Z in Zte_list:
            Zt = torch.as_tensor(Z, device=dev)
            chunks = []
            for i in range(0, Zt.shape[0], 16384):
                chunks.append(net(Zt[i:i + 16384]).squeeze(1).float().cpu().numpy())
            p = np.concatenate(chunks, axis=0).astype(np.float64) * ys + ym
            preds.append(p)
    del Xt, yt, net
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return preds


def group_metrics(y, pred_b, pred_f, pred_s, flip_f, flip_s, clusters, target, probe, group, rng, n_boot=N_BOOT):
    n = len(y)
    if n == 0:
        return None
    eb = y - pred_b
    ef = y - pred_f
    es = y - pred_s
    eb2 = eb * eb
    ef2 = ef * ef
    es2 = es * es
    var_y = float(np.var(y))
    mse_b = float(eb2.mean())
    mse_f = float(ef2.mean())
    mse_s = float(es2.mean())
    d = mse_b - mse_f
    d_rel = d / var_y if var_y > 0 else 0.0
    d_s = mse_b - mse_s
    d_s_rel = d_s / var_y if var_y > 0 else 0.0
    fl_f = float(flip_f.mean())
    fl_s = float(flip_s.mean())
    uniq, inv = np.unique(clusters, return_inverse=True)
    C = len(uniq)
    n_c = np.bincount(inv, minlength=C).astype(np.float64)
    v_eb2 = np.bincount(inv, weights=eb2, minlength=C)
    v_ef2 = np.bincount(inv, weights=ef2, minlength=C)
    v_es2 = np.bincount(inv, weights=es2, minlength=C)
    v_y = np.bincount(inv, weights=y, minlength=C)
    v_y2 = np.bincount(inv, weights=y * y, minlength=C)
    v_fl = np.bincount(inv, weights=flip_f.astype(np.float64), minlength=C)
    v_fls = np.bincount(inv, weights=flip_s.astype(np.float64), minlength=C)
    W = rng.multinomial(C, [1.0 / C] * C, size=n_boot).astype(np.float64)
    bn = W @ n_c
    b_eb2 = W @ v_eb2
    b_ef2 = W @ v_ef2
    b_es2 = W @ v_es2
    b_y = W @ v_y
    b_y2 = W @ v_y2
    b_fl = W @ v_fl
    b_fls = W @ v_fls
    b_msb = b_eb2 / bn
    b_msf = b_ef2 / bn
    b_mss = b_es2 / bn
    b_var = b_y2 / bn - (b_y / bn) ** 2
    b_var = np.maximum(b_var, 1e-12)
    b_d = b_msb - b_msf
    b_drel = b_d / b_var
    b_ds = b_msb - b_mss
    b_dsrel = b_ds / b_var
    b_flrate = b_fl / bn
    b_flsrate = b_fls / bn
    q = lambda a, lo=2.5, hi=97.5: [float(np.percentile(a, lo)), float(np.percentile(a, hi))]
    return {'n': int(n), 'n_clusters': int(C), 'mse_b': mse_b, 'mse_f': mse_f, 'mse_shuf': mse_s,
            'D': float(d), 'D_rel': float(d_rel), 'D_rel_ci': q(b_drel), 'D_ci': q(b_d),
            'D_shuf_rel': float(d_s_rel), 'D_shuf_rel_ci': q(b_dsrel), 'gain_shuf': float(d_s),
            'flip_cov': fl_f, 'flip_cov_ci': q(b_flrate),
            'flip_shuf': fl_s, 'flip_shuf_ci': q(b_flsrate),
            '_boot_drel': b_drel, '_boot_flip': b_flrate}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rows', default=os.path.join(HERE, 'cache', 'rows.npz'))
    ap.add_argument('--summary', default=os.path.join(HERE, 'cache', 'summary.json'))
    ap.add_argument('--bench', default=os.path.join(HERE, 'bench.json'))
    ap.add_argument('--ctrl-gen', default=os.path.join(HERE, 'ctrl_gen.json'))
    ap.add_argument('--redline-start', default=os.path.join(HERE, 'redline_start.txt'))
    ap.add_argument('--wall-start', default='2026-12-20 12:19:49')
    ap.add_argument('--wall-deadline', default='2026-12-20 13:19:49')
    ap.add_argument('--device', default='auto')
    ap.add_argument('--out-json', default='')
    args = ap.parse_args()
    t0 = time.time()
    rng = np.random.RandomState(SEED)
    d = np.load(args.rows, allow_pickle=True)
    summary = json.load(open(args.summary, encoding='utf-8'))
    bench = json.load(open(args.bench, encoding='utf-8'))
    ctrl_gen = json.load(open(args.ctrl_gen, encoding='utf-8'))
    uuid = np.array([str(x) for x in d['uuid']], dtype=object)
    room = d['room'].astype(np.int64)
    split = d['split'].astype(np.int64)
    is_top2 = d['is_top2'].astype(np.int64)
    q_gap = d['q_gap'].astype(np.float64)
    q_actual = d['q_actual'].astype(np.float64)
    delta_phi = d['delta_phi'].astype(np.float64)
    next_v42 = d['next_v42'].astype(np.float64)
    hpool = d['hpool'].astype(np.float32)
    low = d['low'].astype(np.float32)
    af1 = d['af1'].astype(np.float32)
    af2 = d['af2'].astype(np.float32)
    N = len(uuid)
    log('loaded rows=%d jade=%d throne=%d ctrl=%d' % (
        N, int((room == 0).sum()), int((room == 1).sum()), int((room == 2).sum())))
    ctrl_tr = (room == 2) & (split == 0)
    xa = q_actual[ctrl_tr]
    ya = delta_phi[ctrl_tr]
    xm = xa.mean()
    ym = ya.mean()
    vx = ((xa - xm) ** 2).mean()
    alpha = float(((xa - xm) * (ya - ym)).mean() / vx) if vx > 0 else 0.0
    beta = float(ym - alpha * xm)
    r_scale = pearson(xa, ya)
    scale = {'alpha': alpha, 'beta': beta, 'r': r_scale, 'n_train_ctrl': int(ctrl_tr.sum()),
             'q_mean': float(xm), 'q_sd': float(math.sqrt(vx)), 'dphi_mean': float(ym),
             'dphi_sd': float(ya.std()), 'alpha_ok': bool(abs(alpha) > 1e-9),
             'r_ok': bool(r_scale >= 0.15)}
    log('scale alpha=%.4f beta=%.4f r=%.4f n=%d' % (alpha, beta, r_scale, int(ctrl_tr.sum())))
    last_in = ~np.isfinite(next_v42)
    delta_td = np.where(last_in, (delta_phi - beta) / (alpha if abs(alpha) > 1e-9 else 1.0) - q_actual,
                        next_v42 - q_actual)
    delta_kyoku = delta_phi - (alpha * q_actual + beta)
    Xs = build_Xs(hpool, low, q_gap)
    Xf_actual = build_Xf(Xs, low, np.where(is_top2[:, None] > 0, af2, af1), is_top2)
    Xf_a1 = build_Xf(Xs, low, af1, np.zeros(N, dtype=np.float32))
    Xf_a2 = build_Xf(Xs, low, af2, np.ones(N, dtype=np.float32))
    log('features built Xs=%s Xf=%s %.1fs' % (Xs.shape, Xf_actual.shape, time.time() - t0))
    datasets = {
        'human': {'tr': (room != 2) & (split == 0), 'te_groups': {
            'jade': (room == 0) & (split == 1), 'throne': (room == 1) & (split == 1),
            'human': (room != 2) & (split == 1)}},
        'ctrl': {'tr': (room == 2) & (split == 0), 'te_groups': {'s42_ctrl': (room == 2) & (split == 1)}},
    }
    targets = {'td': delta_td, 'kyoku': delta_kyoku}
    results = {}
    if scale['r_ok']:
        for ds_name, dsc in datasets.items():
            tr = dsc['tr']
            tds = list(dsc['te_groups'].keys())
            log('dataset %s train=%d' % (ds_name, int(tr.sum())))
            Zs_tr, Zs_tes = [], []
            Xs_te_stack = Xs[dsc['te_groups'][tds[0]]]
            mu_s = Xs[tr].mean(axis=0, dtype=np.float64).astype(np.float32)
            sd_s = Xs[tr].std(axis=0, dtype=np.float64).astype(np.float32)
            sd_s[sd_s < 1e-6] = 1.0
            def norm_s(A):
                return (A - mu_s) / sd_s
            mu_f = Xf_actual[tr].mean(axis=0, dtype=np.float64).astype(np.float32)
            sd_f = Xf_actual[tr].std(axis=0, dtype=np.float64).astype(np.float32)
            sd_f[sd_f < 1e-6] = 1.0
            def norm_f(A):
                return (A - mu_f) / sd_f
            Zb_tr = norm_s(Xs[tr])
            Zf_tr = norm_f(Xf_actual[tr])
            Zb_te = {g: norm_s(Xs[m]) for g, m in dsc['te_groups'].items()}
            Zf_te = {g: norm_f(Xf_actual[m]) for g, m in dsc['te_groups'].items()}
            Zf1_te = {g: norm_f(Xf_a1[m]) for g, m in dsc['te_groups'].items()}
            Zf2_te = {g: norm_f(Xf_a2[m]) for g, m in dsc['te_groups'].items()}
            XtX_b = ridge_fit_prep(Zb_tr)
            XtX_f = ridge_fit_prep(Zf_tr)
            n_tr = int(tr.sum())
            bin_id = np.minimum((np.argsort(np.argsort(q_gap[tr])) * 10) // n_tr, 9)
            order = np.arange(len(bin_id))
            perm_idx = np.empty(len(bin_id), dtype=np.int64)
            for b in range(10):
                m = np.where(bin_id == b)[0]
                if len(m) == 0:
                    continue
                perm_idx[m] = m[rng.permutation(len(m))]
            aft_tr = np.concatenate([np.where(is_top2[:, None] > 0, af2, af1)[tr],
                                     inter_block(low, is_top2.astype(np.float32))[tr]], axis=1)
            Xf_shuf_tr = np.concatenate([Xs[tr], aft_tr[perm_idx]], axis=1)
            mu_sh = Xf_shuf_tr.mean(axis=0, dtype=np.float64).astype(np.float32)
            sd_sh = Xf_shuf_tr.std(axis=0, dtype=np.float64).astype(np.float32)
            sd_sh[sd_sh < 1e-6] = 1.0
            Zs_sh_tr = (Xf_shuf_tr - mu_sh) / sd_sh
            XtX_sh = ridge_fit_prep(Zs_sh_tr)
            log('prep %s XtX done %.1fs' % (ds_name, time.time() - t0))
            for tname, y_all in targets.items():
                ytr = y_all[tr]
                preds = {'ridge': {'b': {}, 'f': {}, 's': {}}, 'mlp': {'b': {}, 'f': {}, 's': {}}}
                flips = {'ridge': {'f': {}, 's': {}}, 'mlp': {'f': {}, 's': {}}}
                w_b, ym_b = ridge_solve(XtX_b, Zb_tr, ytr)
                w_f, ym_f = ridge_solve(XtX_f, Zf_tr, ytr)
                w_s, ym_s = ridge_solve(XtX_sh, Zs_sh_tr, ytr)
                Zsh_te = {g: (Xf_actual[m] - mu_sh) / sd_sh for g, m in dsc['te_groups'].items()}
                for g in tds:
                    preds['ridge']['b'][g] = ridge_pred(Zb_te[g], w_b, ym_b)
                    preds['ridge']['f'][g] = ridge_pred(Zf_te[g], w_f, ym_f)
                    preds['ridge']['s'][g] = ridge_pred(Zsh_te[g], w_s, ym_s)
                    flips['ridge']['f'][g] = ridge_pred(Zf2_te[g], w_f, ym_f) - ridge_pred(Zf1_te[g], w_f, ym_f)
                    flips['ridge']['s'][g] = ridge_pred(Zf2_te[g], w_s, ym_s) - ridge_pred(Zf1_te[g], w_s, ym_s)
                nt = len(tds)
                outs = mlp_fit_predict(Zb_tr, ytr, [Zb_te[g] for g in tds], device=args.device)
                for i, g in enumerate(tds):
                    preds['mlp']['b'][g] = outs[i]
                outs = mlp_fit_predict(Zf_tr, ytr, [Zf_te[g] for g in tds] + [Zf1_te[g] for g in tds] + [Zf2_te[g] for g in tds], device=args.device)
                for i, g in enumerate(tds):
                    preds['mlp']['f'][g] = outs[i]
                    flips['mlp']['f'][g] = outs[2 * nt + i] - outs[nt + i]
                outs = mlp_fit_predict(Zs_sh_tr, ytr, [Zsh_te[g] for g in tds] + [Zf1_te[g] for g in tds] + [Zf2_te[g] for g in tds], device=args.device)
                for i, g in enumerate(tds):
                    preds['mlp']['s'][g] = outs[i]
                    flips['mlp']['s'][g] = outs[2 * nt + i] - outs[nt + i]
                log('fit %s %s done %.1fs' % (ds_name, tname, time.time() - t0))
                for probe in ('ridge', 'mlp'):
                    for g, m in dsc['te_groups'].items():
                        yg = y_all[m]
                        pb = preds[probe]['b'][g]
                        pf = preds[probe]['f'][g]
                        ps = preds[probe]['s'][g]
                        df = flips[probe]['f'][g]
                        ds_ = flips[probe]['s'][g]
                        qg = q_gap[m]
                        fl_f = df > qg
                        fl_s = ds_ > qg
                        cl = uuid[m]
                        rng_g = np.random.RandomState(SEED + 1000 + len(results))
                        met = group_metrics(yg, pb, pf, ps, fl_f, fl_s, cl, tname, probe, g, rng_g)
                        met['flip_agree_cov'] = float((fl_f & (is_top2[m] == 1)).mean())
                        met['flip_mean_qgap'] = float(qg[fl_f].mean()) if fl_f.any() else 0.0
                        met['flip_mean_df'] = float(df[fl_f].mean()) if fl_f.any() else 0.0
                        met['top2_rate_rows'] = float(is_top2[m].mean())
                        met['mean_y'] = float(yg.mean())
                        met['var_y'] = float(np.var(yg))
                        results['%s|%s|%s' % (tname, probe, g)] = met
            del Zb_tr, Zf_tr, Zs_sh_tr
            log('dataset %s done %.1fs' % (ds_name, time.time() - t0))
    diff_ci = {}
    for tname in targets:
        for probe in ('ridge', 'mlp'):
            hk = '%s|%s|human' % (tname, probe)
            ck = '%s|%s|s42_ctrl' % (tname, probe)
            if hk in results and ck in results:
                bh = results[hk]['_boot_drel']
                bc = results[ck]['_boot_drel']
                dd = bh - bc
                diff_ci['%s|%s' % (tname, probe)] = {
                    'point': results[hk]['D_rel'] - results[ck]['D_rel'],
                    'ci': [float(np.percentile(dd, 2.5)), float(np.percentile(dd, 97.5))],
                    'p_gt0': float((dd > 0).mean())}
    verdict = 'INCONCLUSIVE'
    combos = {}
    if scale['r_ok']:
        any_pass = False
        all_stop = True
        for tname in targets:
            for probe in ('ridge', 'mlp'):
                h = results.get('%s|%s|human' % (tname, probe))
                j = results.get('%s|%s|jade' % (tname, probe))
                t = results.get('%s|%s|throne' % (tname, probe))
                df = diff_ci.get('%s|%s' % (tname, probe), {'ci': [0.0, 0.0], 'point': 0.0})
                if h is None:
                    continue
                conds = {
                    'drel_lo_ge_0.005': bool(h['D_rel_ci'][0] >= THRESH),
                    'shuf_no_gain': bool(h['D_shuf_rel'] < THRESH),
                    'rooms_same_pos': bool(j['D_rel'] > 0 and t['D_rel'] > 0),
                    'above_ctrl': bool(df['ci'][0] > 0),
                    'flip_ge_1.5pct': bool(h['flip_cov'] >= PASS_FLIP)}
                passed = all(conds.values())
                stop_any = bool(h['D_rel_ci'][1] < THRESH or (df['ci'][0] <= 0 <= df['ci'][1]) or
                                h['flip_cov'] < STOP_FLIP)
                combos['%s|%s' % (tname, probe)] = {'conds': conds, 'pass': passed, 'stop_any': stop_any,
                                                   'drel_ci': h['D_rel_ci'], 'flip_cov': h['flip_cov'],
                                                   'diff_ci': df['ci']}
                any_pass = any_pass or passed
                all_stop = all_stop and stop_any
        if any_pass:
            verdict = 'PASS'
        elif all_stop:
            verdict = 'STOP'
        else:
            verdict = 'INCONCLUSIVE'
    now = time.strftime('%Y-%m-%d %H:%M:%S')
    out = {'verdict': verdict, 'scale': scale, 'combos': combos, 'diff': diff_ci,
           'results': {k: {kk: vv for kk, vv in v.items() if not kk.startswith('_')} for k, v in results.items()},
           'summary': summary, 'bench': bench, 'ctrl_gen': ctrl_gen,
           'n_rows': int(N), 'wall_start': args.wall_start, 'wall_deadline': args.wall_deadline,
           'finished_at': now, 'probe_elapsed_s': round(time.time() - t0, 1),
           'target_stats': {'td_mean': float(np.nanmean(delta_td)), 'td_sd': float(np.nanstd(delta_td)),
                            'kyoku_mean': float(np.nanmean(delta_kyoku)), 'kyoku_sd': float(np.nanstd(delta_kyoku)),
                            'last_in_kyoku_frac': float(last_in.mean()),
                            'nonfinite_td': int((~np.isfinite(delta_td)).sum()),
                            'nonfinite_kyoku': int((~np.isfinite(delta_kyoku)).sum())},
           'thresholds': {'thresh': THRESH, 'pass_flip': PASS_FLIP, 'stop_flip': STOP_FLIP,
                          'ridge_alpha': RIDGE_ALPHA, 'mlp_epochs': MLP_EPOCHS, 'mlp_bs': MLP_BS,
                          'mlp_lr': MLP_LR, 'mlp_wd': MLP_WD, 'mlp_hidden': MLP_HIDDEN,
                          'seed': SEED, 'n_boot': N_BOOT}}
    os.makedirs(EVAL_DIR, exist_ok=True)
    rj = args.out_json or REPORT_JSON
    json.dump(out, open(rj, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    log('verdict=%s saved=%s elapsed=%.1fs' % (verdict, rj, time.time() - t0))


if __name__ == '__main__':
    main()
