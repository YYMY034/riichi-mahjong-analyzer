import json
import math
import os
import sys
import zlib

import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader
from sklearn.metrics import roc_auc_score, average_precision_score
from scipy.optimize import minimize_scalar, minimize

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import common as C
from dataset import OppDataset


def val_entries():
    man = json.load(open(os.path.join(C.CACHE, 'manifest.json'), encoding='utf-8'))
    out = []
    for e in man['entries']:
        if e['split'] != 'val':
            continue
        if os.path.isfile(os.path.join(C.CACHE, 'labels_val', e['uuid'] + '.npz')):
            out.append(e)
    return out


def safe_auc(y, s):
    y = np.asarray(y, dtype=np.uint8)
    s = np.asarray(s, dtype=np.float32)
    if len(y) == 0 or y.min() == y.max():
        return None
    return float(roc_auc_score(y, s))


def safe_ap(y, s):
    y = np.asarray(y, dtype=np.uint8)
    s = np.asarray(s, dtype=np.float32)
    if len(y) == 0 or y.min() == y.max():
        return None
    return float(average_precision_score(y, s))


def ece_and_bins(y, p, n_bins=10):
    y = np.asarray(y, dtype=np.float64)
    p = np.asarray(p, dtype=np.float64)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    out = []
    ece = 0.0
    n = len(y)
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        if i == n_bins - 1:
            m = (p >= lo) & (p <= hi)
        else:
            m = (p >= lo) & (p < hi)
        c = int(m.sum())
        if c:
            mp = float(p[m].mean())
            act = float(y[m].mean())
            ece += (c / n) * abs(mp - act)
            out.append({'lo': float(lo), 'hi': float(hi), 'n': c,
                        'pred': mp, 'actual': act})
        else:
            out.append({'lo': float(lo), 'hi': float(hi), 'n': 0,
                        'pred': None, 'actual': None})
    return float(ece), out


def fit_temperature(logits, labels, mask=None, max_sample=150000):
    lo = np.asarray(logits, dtype=np.float64).ravel()
    y = np.asarray(labels, dtype=np.float64).ravel()
    if mask is not None:
        m = np.asarray(mask, dtype=bool).ravel()
        lo = lo[m]
        y = y[m]
    if len(y) == 0 or y.min() == y.max():
        return 1.0
    if len(y) > max_sample:
        idx = np.linspace(0, len(y) - 1, max_sample).astype(np.int64)
        lo = lo[idx]
        y = y[idx]

    def negll(t):
        z = lo / max(1e-3, float(t))
        bce = np.logaddexp(0.0, z) - y * z
        return float(np.mean(bce))

    res = minimize_scalar(negll, bounds=(0.05, 20.0), method='bounded',
                          options={'xatol': 1e-3, 'maxiter': 60})
    if not res.success or not np.isfinite(res.x):
        return 1.0
    return float(res.x)


def fit_logistic_cal(logits, labels, max_sample=120000):
    x = np.asarray(logits, dtype=np.float64).ravel()
    y = np.asarray(labels, dtype=np.float64).ravel()
    if len(y) < 50 or y.min() == y.max():
        return 1.0, 0.0
    if len(y) > max_sample:
        idx = np.linspace(0, len(y) - 1, max_sample).astype(np.int64)
        x = x[idx]
        y = y[idx]

    def nll(par):
        a, b = float(par[0]), float(par[1])
        z = a * x + b
        return float(np.mean(np.logaddexp(0.0, z) - y * z))

    res = minimize(nll, np.array([1.0, 0.0]), method='L-BFGS-B',
                   bounds=[(0.05, 5.0), (-5.0, 5.0)])
    if not res.success or not np.all(np.isfinite(res.x)):
        return 1.0, 0.0
    return float(res.x[0]), float(res.x[1])

def await_epoch():
    pass


def collect_predictions(model, entries, device, workers=4, batch_size=256, max_samples=None):
    ds = OppDataset('val', entries, shuffle_seed=0, include_meta=True)
    dl = DataLoader(ds, batch_size=batch_size, num_workers=workers,
                    pin_memory=True, shuffle=False, drop_last=False,
                    prefetch_factor=2 if workers > 0 else None)
    model.eval()
    bufs = {k: [] for k in (
        'wait_logit', 'tenpai_logit', 'hand_prob', 'val_pred',
        'y_wait', 'y_ron', 'y_tenpai', 'y_hand', 'y_val', 'wait_mask',
        'opp_riichi', 'opp_open', 'opp_menzen', 'opp_furiten',
        'event_idx', 'game_fold')}
    seen = 0
    with torch.inference_mode():
        for batch in dl:
            obs = batch['obs'].to(device, non_blocking=True)
            with torch.autocast('cuda', dtype=torch.bfloat16):
                out = model(obs)
                wait_logit = out['wait'].float()
                tenpai_logit = out['tenpai'].float()
                hand_prob = F.softmax(out['hand'].float(), dim=2)
                val_pred = out['val'].float()
            bufs['wait_logit'].append(wait_logit.cpu().numpy().astype(np.float32))
            bufs['tenpai_logit'].append(tenpai_logit.cpu().numpy().astype(np.float32))
            bufs['hand_prob'].append(hand_prob.cpu().numpy().astype(np.float16))
            bufs['val_pred'].append(val_pred.cpu().numpy().astype(np.float32))
            for k in ('y_wait', 'y_ron', 'y_tenpai', 'y_hand', 'y_val', 'wait_mask',
                      'opp_riichi', 'opp_open', 'opp_menzen', 'opp_furiten'):
                bufs[k].append(batch[k].numpy())
            bufs['event_idx'].append(batch['event_idx'].numpy())
            bufs['game_fold'].append(batch['game_fold'].numpy().astype(np.uint8))
            seen += obs.shape[0]
            if max_samples and seen >= max_samples:
                break
    out = {}
    for k, v in bufs.items():
        if len(v) == 0:
            raise ValueError('empty buffer ' + k)
        out[k] = np.concatenate(v, axis=0)
    return out


def compute_metrics(data, calibrate=True):
    wait_logit = data['wait_logit'].astype(np.float32)
    tenpai_logit = data['tenpai_logit'].astype(np.float32)
    y_wait = data['y_wait'].astype(bool)
    y_ron = data['y_ron'].astype(bool)
    y_tenpai = data['y_tenpai'].astype(bool)
    y_hand = data['y_hand'].astype(np.float32)
    y_val = data['y_val'].astype(np.float32)
    wait_mask = data['wait_mask'].astype(bool)
    riichi = data['opp_riichi'].astype(bool)
    open2 = data['opp_open'] >= 2
    menzen = data['opp_menzen'].astype(bool)
    furiten = data['opp_furiten'].astype(bool)
    n = wait_logit.shape[0]
    wait_prob_raw = 1.0 / (1.0 + np.exp(-np.clip(wait_logit, -30, 30)))
    ten_prob_raw = 1.0 / (1.0 + np.exp(-np.clip(tenpai_logit, -30, 30)))
    wait_prob_cal = wait_prob_raw
    ten_prob_cal = ten_prob_raw
    temps = {'wait_temp': 1.0, 'tenpai_temp': 1.0}
    if calibrate and 'game_fold' in data and (data['game_fold'] == 0).any() and (data['game_fold'] == 1).any():
        fold = data['game_fold']
        wait_cal = np.empty_like(wait_prob_raw)
        ten_cal = np.empty_like(ten_prob_raw)
        for cf in (0, 1):
            tf = fold == cf
            ef = fold == (1 - cf)
            m_cal = wait_mask[tf][:, None, :] & np.ones((tf.sum(), 3, 1), dtype=bool)
            t0 = fit_temperature(wait_logit[tf], y_wait[tf], m_cal)
            wait_cal[ef] = 1.0 / (1.0 + np.exp(-np.clip(wait_logit[ef] / max(1e-3, t0), -30, 30)))
            t1 = fit_temperature(tenpai_logit[tf], y_tenpai[tf], None)
            ten_cal[ef] = 1.0 / (1.0 + np.exp(-np.clip(tenpai_logit[ef] / max(1e-3, t1), -30, 30)))
            if cf == 0:
                temps['wait_temp_fold0'] = t0
                temps['tenpai_temp_fold0'] = t1
            else:
                temps['wait_temp_fold1'] = t0
                temps['tenpai_temp_fold1'] = t1
        wait_prob_cal = wait_cal
        ten_prob_cal = ten_cal
        temps['wait_temp'] = float(0.5 * (temps['wait_temp_fold0'] + temps['wait_temp_fold1']))
        temps['tenpai_temp'] = float(0.5 * (temps['tenpai_temp_fold0'] + temps['tenpai_temp_fold1']))
        cats = np.where(riichi, 0, np.where(open2, 1, np.where(menzen, 2, 3)))
        fold2 = np.broadcast_to(fold[:, None], (n, 3))
        ten_cat = np.empty_like(ten_prob_raw)
        params_cat = {}
        for c in range(4):
            p_ab = []
            for cf in (0, 1):
                m_fit = (fold2 == cf) & (cats == c)
                if int(m_fit.sum()) >= 100 and y_tenpai[m_fit].min() != y_tenpai[m_fit].max():
                    a, b = fit_logistic_cal(tenpai_logit[m_fit], y_tenpai[m_fit])
                else:
                    a, b = 1.0 / max(1e-3, float(temps['tenpai_temp'])), 0.0
                p_ab.append([a, b])
                m_app = (fold2 == (1 - cf)) & (cats == c)
                if m_app.any():
                    z = a * tenpai_logit[m_app] + b
                    ten_cat[m_app] = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
            params_cat[str(c)] = p_ab
        ten_prob_cal = ten_cat
        temps['tenpai_by_cat'] = params_cat

    hand_prob = data['hand_prob'].astype(np.float32)
    hand_exp = hand_prob[:, :, 1, :] + 2.0 * hand_prob[:, :, 2, :] + 3.0 * hand_prob[:, :, 3, :]
    val_pred = data['val_pred'].astype(np.float32)

    slices = {
        'all': np.ones((n, 3), dtype=bool),
        'riichi': riichi,
        'open2': open2,
        'damen': menzen & (~riichi),
        'non_riichi': ~riichi,
    }
    res = {'n_samples': int(n), 'n_opp': int(n * 3), 'temperatures': temps, 'slices': {}}
    rows_flat_mask = wait_mask[:, None, :] & np.ones((n, 3, 1), dtype=bool)
    for sname, sm in slices.items():
        out = {'n_opp': int(sm.sum()), 'n_tenpai': int((sm & y_tenpai).sum()),
               'n_dama_tenpai': int((sm & y_tenpai & menzen & (~riichi)).sum())}
        wm = rows_flat_mask & sm[:, :, None]
        yy = y_wait[wm]
        pr = wait_prob_cal[wm]
        out['wait_tile_auc'] = safe_auc(yy, pr)
        out['wait_tile_ap'] = safe_ap(yy, pr)
        out['wait_tile_auc_raw_prob'] = safe_auc(yy, wait_prob_raw[wm])
        yr = y_ron[wm]
        out['ron_tile_auc'] = safe_auc(yr, pr)
        out['ron_tile_ap'] = safe_ap(yr, pr)
        out['wait_pos_frac'] = float(yy.mean()) if len(yy) else None
        topk = {}
        true_rows = sm & y_tenpai & (y_wait & wm).any(axis=2)
        nt = int(true_rows.sum())
        out['topk_den'] = nt
        if nt:
            wl = wait_logit[true_rows].copy()
            wmask = wm[true_rows]
            wl[~wmask] = -1e30
            order = np.argsort(-wl, axis=1)
            yt = y_wait[true_rows]
            for k in (1, 3, 5, 8):
                hit = 0
                for i in range(nt):
                    if yt[i, order[i, :k]].any():
                        hit += 1
                topk[str(k)] = float(hit / nt)
        out['topk'] = topk
        t_rows = sm
        yt = y_tenpai[t_rows].astype(np.uint8)
        tp_raw = ten_prob_raw[t_rows]
        tp_cal = ten_prob_cal[t_rows]
        out['tenpai_auc'] = safe_auc(yt, tp_cal)
        out['tenpai_ap'] = safe_ap(yt, tp_cal)
        out['tenpai_pos_frac'] = float(yt.mean()) if len(yt) else None
        out['tenpai_brier'] = float(np.mean((tp_cal - yt) ** 2)) if len(yt) else None
        out['tenpai_ece_raw'], _ = ece_and_bins(yt, tp_raw)
        out['tenpai_ece_cal'], bins = ece_and_bins(yt, tp_cal)
        out['tenpai_cal_bins'] = bins
        wm2 = wm
        yw = y_wait[wm2]
        wp_c = wait_prob_cal[wm2]
        out['wait_tile_ece_cal'], wbins = ece_and_bins(yw.astype(np.float64), wp_c,
                                                         n_bins=10)
        out['wait_tile_ece_raw'], _ = ece_and_bins(yw.astype(np.float64),
                                                    wait_prob_raw[wm2], n_bins=10)
        out['wait_tile_brier'] = float(np.mean((wp_c - yw.astype(np.float64)) ** 2))
        out['wait_cal_bins'] = wbins
        if sm.any():
            q_sum = hand_exp[sm].sum(axis=1, keepdims=True)
            q = hand_exp[sm] / np.maximum(q_sum, 1e-9)
            c = y_hand[sm]
            nhand = np.maximum(c.sum(axis=1), 1.0)
            ll = 0.0
            kl = 0.0
            for i in range(q.shape[0]):
                ci = c[i]
                qi = q[i]
                nz = ci > 0
                if not nz.any():
                    continue
                ll += float(np.sum(ci[nz] * np.log(np.maximum(qi[nz], 1e-12))))
                pi = ci / nhand[i]
                kl += float(np.sum(pi[nz] * np.log(np.maximum(pi[nz], 1e-12) / np.maximum(qi[nz], 1e-12))))
            out['hand_ll'] = ll / q.shape[0]
            out['hand_kl'] = kl / q.shape[0]
        vt = sm & y_tenpai
        nv = int(vt.sum())
        out['val_n'] = nv
        if nv:
            yp = np.exp(np.clip(y_val[vt], 0.0, 12.0)) - 1.0
            yp = yp * 1000.0
            pp = np.exp(np.clip(val_pred[vt], 0.0, 12.0)) - 1.0
            pp = pp * 1000.0
            out['val_mae'] = float(np.mean(np.abs(pp - yp)))
            out['val_rmse'] = float(np.sqrt(np.mean((pp - yp) ** 2)))
            out['val_mean_true'] = float(np.mean(yp))
            out['val_mean_pred'] = float(np.mean(pp))
            hi = yp >= 8000.0
            if hi.any() and (~hi).any():
                out['val_mangan_auc'] = safe_auc(hi.astype(np.uint8), pp)
                out['val_mangan_ap'] = safe_ap(hi.astype(np.uint8), pp)
            else:
                out['val_mangan_auc'] = None
                out['val_mangan_ap'] = None
        res['slices'][sname] = out
    return res


def evaluate_model(model, entries=None, device=None, workers=4, batch_size=256,
                   calibrate=True, max_samples=None):
    if device is None:
        device = next(model.parameters()).device
    if entries is None:
        entries = val_entries()
    data = collect_predictions(model, entries, device, workers=workers,
                               batch_size=batch_size, max_samples=max_samples)
    return compute_metrics(data, calibrate=calibrate)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--ckpt', default=os.path.join(C.ROOT, '.workbuddy', 'mortal',
                                                   'checkpoints', 'oppnet', 'oppnet_best.pth'))
    ap.add_argument('--out', default=os.path.join(C.ROOT, '.workbuddy', 'mortal', 'eval',
                                                  'oppnet_val_metrics.json'))
    ap.add_argument('--workers', type=int, default=4)
    args = ap.parse_args()
    from model_oppnet import OppNet
    device = torch.device('cuda')
    model = OppNet().to(device)
    ck = torch.load(args.ckpt, map_location='cpu', weights_only=True)
    model.load_trainable_state_dict(ck['state_dict'])
    res = evaluate_model(model, device=device, workers=args.workers)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(res['slices']['all'], ensure_ascii=False, indent=1))
    print('saved', args.out)


if __name__ == '__main__':
    main()
