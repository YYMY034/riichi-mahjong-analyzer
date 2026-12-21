import argparse
import glob
import json
import math
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.dirname(HERE)
for _p in (HERE, MORTAL, os.path.join(MORTAL, 'lab', 'arena'), os.path.join(MORTAL, 'vendored'),
           os.path.join(MORTAL, 'oppnet_search')):
    if _p not in sys.path:
        sys.path.append(_p)

import numpy as np

import ms_scoring as MS
import grp_south_net as GN

BAVAZE_IDX = {'E': 0, 'S': 4, 'W': 8, 'N': 12}


def log(msg):
    sys.stderr.write('[grpsouth] %s\n' % msg)
    sys.stderr.flush()


def gen_dataset(args):
    import torch
    from libriichi.arena import OneVsThree
    device = torch.device('cuda')
    out_npz = os.path.join(args.out_dir, 'dataset_south.npz')
    if os.path.isfile(out_npz) and not args.force_gen:
        d = np.load(out_npz)
        if int(d['n_seeds']) == args.n_seeds:
            log('dataset exists: rows=%d games=%d' % (len(d['y_rank']), int(d['n_games'])))
            return out_npz
    os.makedirs(args.out_dir, exist_ok=True)
    s42 = MS.load_s42(os.path.join(MORTAL, 'weights', 's42-inference.pth'), device, 's42')
    m582 = MS.load_s42(os.path.join(MORTAL, 'weights', 'mortal_582500.pth'), device, 'm582500')
    log_dir = os.path.join(args.out_dir, 'gen_logs')
    Xs, YR, YS, GID, STG, SELF = [], [], [], [], [], []
    game_counter = 0
    t_all = time.time()
    done_seeds = 0
    while done_seeds < args.n_seeds:
        n = min(args.chunk_seeds, args.n_seeds - done_seeds)
        if os.path.isdir(log_dir):
            shutil.rmtree(log_dir)
        os.makedirs(log_dir, exist_ok=True)
        env = OneVsThree(disable_progress_bar=True, log_dir=log_dir, length=8)
        t0 = time.time()
        env.py_vs_py(challenger=s42, champion=m582,
                     seed_start=(args.seed_start + done_seeds, args.seed_key), seed_count=n)
        files = sorted(glob.glob(os.path.join(log_dir, '*.json.gz')))
        ng = 0
        for p in files:
            try:
                g = MS.read_log(p)
            except BaseException:
                continue
            ks = g['kyokus']
            if not ks:
                continue
            rank = g['final_rank']
            fin = g['final_scores']
            for k in ks:
                stage = BAVAZE_IDX.get(k['bakaze'], 0) + int(k['kyoku']) - 1
                if stage < 0 or stage >= 8:
                    continue
                sc = k['start_scores']
                for pl in range(4):
                    Xs.append(GN.build_features(stage, k['honba'], k['kyotaku_start'], sc, k['oya'], pl))
                    YR.append(int(rank[pl]))
                    YS.append((float(fin[pl]) - 25000.0) / 10000.0)
                    GID.append(game_counter)
                    STG.append(stage)
                    SELF.append(float(sc[pl]))
            game_counter += 1
            ng += 1
        done_seeds += n
        log('gen seeds %d/%d games=%d rows=%d %.1fs (%.2f games/s)' % (
            done_seeds, args.n_seeds, game_counter, len(YR), time.time() - t0, ng / max(1e-6, time.time() - t0)))
    X = np.stack(Xs, axis=0).astype(np.float32)
    YR = np.asarray(YR, dtype=np.int64)
    YS = np.asarray(YS, dtype=np.float32)
    GID = np.asarray(GID, dtype=np.int32)
    STG = np.asarray(STG, dtype=np.int8)
    SELF = np.asarray(SELF, dtype=np.float32)
    np.savez(out_npz, X=X, y_rank=YR, y_score=YS, game_id=GID, stage=STG, score_self=SELF,
             n_seeds=np.int64(done_seeds), n_games=np.int64(game_counter))
    log('dataset saved %s rows=%d games=%d %.1fs' % (out_npz, len(YR), game_counter, time.time() - t_all))
    return out_npz


def train_and_gate(args):
    import torch
    from torch import nn
    MS.set_below_normal()
    device = torch.device('cuda')
    d = np.load(os.path.join(args.out_dir, 'dataset_south.npz'))
    X = d['X']
    YR = d['y_rank']
    YS = d['y_score']
    GID = d['game_id']
    STG = d['stage']
    SELF = d['score_self']
    gids = np.unique(GID)
    rng = np.random.RandomState(0)
    perm = rng.permutation(len(gids))
    n_val_g = max(1, int(round(len(gids) * 0.1)))
    val_g = set(int(gids[i]) for i in perm[:n_val_g])
    is_val = np.asarray([int(g) in val_g for g in GID])
    tr_idx = np.nonzero(~is_val)[0]
    va_idx = np.nonzero(is_val)[0]
    log('rows train=%d val=%d games train=%d val=%d' % (len(tr_idx), len(va_idx), len(gids) - n_val_g, n_val_g))
    torch.manual_seed(0)
    net = GN.GRPNetSouth().to(device)
    if args.regate:
        ck0 = torch.load(os.path.join(args.out_dir, 'grp_south_net.pth'), map_location='cpu', weights_only=True)
        net.load_state_dict(ck0['model'])
        log('regate: loaded existing weights')
    opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=args.epochs, eta_min=1e-5)
    ce = nn.CrossEntropyLoss()
    sl1 = nn.SmoothL1Loss(beta=1.0)
    Xt = torch.from_numpy(X)
    YRt = torch.from_numpy(YR)
    YSt = torch.from_numpy(YS)
    bs = args.batch_size
    t0 = time.time()
    for ep in range(0 if args.regate else args.epochs):
        net.train()
        idx = tr_idx[rng.permutation(len(tr_idx))]
        tot = 0.0
        nb = 0
        for i in range(0, len(idx), bs):
            b = torch.from_numpy(idx[i:i + bs])
            xb = Xt[b].to(device)
            rb = YRt[b].to(device)
            sb = YSt[b].to(device)
            logits, sc = net(xb)
            loss = ce(logits, rb) + sl1(sc, sb)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            tot += float(loss.detach())
            nb += 1
        sched.step()
        if (ep + 1) % 5 == 0 or ep == 0:
            log('epoch %d/%d loss=%.4f lr=%.2e %.1fs' % (ep + 1, args.epochs, tot / max(1, nb),
                                                          opt.param_groups[0]['lr'], time.time() - t0))
    net.eval()
    with torch.inference_mode():
        lg = []
        sc = []
        for i in range(0, len(va_idx), 4096):
            b = torch.from_numpy(va_idx[i:i + 4096])
            l, s = net(Xt[b].to(device))
            lg.append(l.float().cpu().numpy())
            sc.append(s.float().cpu().numpy())
    logits = np.concatenate(lg, axis=0)
    pred_score = np.concatenate(sc, axis=0)
    prob = np.exp(logits - logits.max(1, keepdims=True))
    prob = prob / prob.sum(1, keepdims=True)
    y_r = YR[va_idx]
    y_s = YS[va_idx]
    nll_rows = -np.log(np.clip(prob[np.arange(len(y_r)), y_r], 1e-12, 1.0))
    nll = float(nll_rows.mean())
    acc = float((prob.argmax(1) == y_r).mean())
    tr_prior = np.bincount(YR[tr_idx], minlength=4).astype(np.float64)
    tr_prior = tr_prior / tr_prior.sum()
    nll_marg_rows = -np.log(np.clip(tr_prior[y_r], 1e-12, 1.0))
    nll_marg = float(nll_marg_rows.mean())
    nll_unif = math.log(4.0)
    diff_rows = nll_rows - nll_marg_rows
    z_vs_marg = float(diff_rows.mean() / (diff_rows.std(ddof=1) / math.sqrt(len(diff_rows)) + 1e-12))
    old_nll = None
    try:
        from grp_pot import load as load_old_grp
        old = load_old_grp(os.path.join(MORTAL, 'oppnet_search', 'grp_hanchan.pth'))
        old_X = np.zeros((len(va_idx), 22), dtype=np.float32)
        old_X[:, :8] = X[va_idx, :8]
        old_X[:, 12] = X[va_idx, 8]
        old_X[:, 13] = X[va_idx, 9]
        old_X[:, 14:18] = X[va_idx, 14:18]
        old_X[:, 18:22] = X[va_idx, 18:22]
        with torch.inference_mode():
            ol = old(torch.from_numpy(old_X)).softmax(-1).numpy()
        old_nll = float((-np.log(np.clip(ol[np.arange(len(y_r)), y_r], 1e-12, 1.0))).mean())
    except BaseException as ex:
        old_nll = None
        log('old grp net eval skipped: %r' % (ex,))
    calib = {}
    max_stage_err = 0.0
    for s in range(8):
        m = STG[va_idx] == s
        if m.sum() < 50:
            continue
        row = {}
        for r in range(4):
            err = abs(float(prob[m, r].mean()) - float((y_r[m] == r).mean()))
            row['r%d' % (r + 1)] = {'pred': float(prob[m, r].mean()), 'actual': float((y_r[m] == r).mean()), 'err': err}
            max_stage_err = max(max_stage_err, err)
        calib['stage%d' % s] = {'n': int(m.sum()), 'rows': row}
    low_m = SELF[va_idx] < 15000.0
    low_calib_err = None
    if low_m.sum() > 0:
        low_calib_err = abs(float(prob[low_m, 3].mean()) - float((y_r[low_m] == 3).mean()))
    sc_mae = float(np.abs(pred_score - y_s).mean())
    sc_corr = float(np.corrcoef(pred_score, y_s)[0, 1]) if len(y_s) > 2 else None
    gates = {
        'nll_below_marginal': bool(nll < nll_marg),
        'nll_below_old': bool(old_nll is not None and nll < old_nll),
        'nll_paired_z_lt_m3': bool(z_vs_marg < -3.0),
        'stage_calib_max_lt_0.015': bool(max_stage_err < 0.015),
        'low_score_calib_lt_0.02': bool(low_calib_err is not None and low_calib_err < 0.02),
    }
    passed = all(gates.values())
    res = {
        'rows_total': int(len(YR)), 'rows_train': int(len(tr_idx)), 'rows_val': int(len(va_idx)),
        'games_total': int(len(gids)), 'games_val': int(n_val_g), 'n_seeds': int(d['n_seeds']),
        'val_nll': nll, 'val_acc': acc, 'nll_uniform': nll_unif, 'nll_marginal': nll_marg,
        'nll_old_grpnet': old_nll, 'nll_paired_z_vs_marginal': z_vs_marg,
        'max_stage_calib_err': max_stage_err, 'low_score_n': int(low_m.sum()),
        'low_score_p4_calib_err': low_calib_err,
        'score_head_mae_scaled': sc_mae, 'score_head_mae_points': sc_mae * 10000.0,
        'score_head_corr': sc_corr, 'calibration_by_stage': calib,
        'gates': gates, 'gate_pass': passed, 'epochs': args.epochs, 'train_s': round(time.time() - t0, 1),
    }
    outp = os.path.join(args.out_dir, 'grp_south_net.pth')
    torch.save({'model': {k: v.detach().cpu() for k, v in net.state_dict().items()},
                'config': {'input_dim': GN.INPUT_DIM, 'hidden': 192, 'blocks': 3,
                           'u_h3': GN.U_H3, 'u_h2': GN.U_H2, 'u_s1': GN.U_S1,
                           'val_nll': nll, 'gate_pass': passed}}, outp)
    with open(os.path.join(args.out_dir, 'stage2_gate.json'), 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    log('STAGE2 GATE %s nll=%.4f marg=%.4f old=%s z=%.1f stage_calib=%.4f low_calib=%s score_mae=%.4f corr=%s' % (
        'PASS' if passed else 'FAIL', nll, nll_marg, ('%.4f' % old_nll) if old_nll is not None else 'NA',
        z_vs_marg, max_stage_err, ('%.4f' % low_calib_err) if low_calib_err is not None else 'NA',
        sc_mae, ('%.3f' % sc_corr) if sc_corr is not None else 'NA'))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out-dir', default=os.path.join(MORTAL, 'checkpoints', 'grp_south_ms'))
    ap.add_argument('--seed-start', type=int, default=200000)
    ap.add_argument('--n-seeds', type=int, default=4000)
    ap.add_argument('--chunk-seeds', type=int, default=100)
    ap.add_argument('--seed-key', type=int, default=0x5A17)
    ap.add_argument('--epochs', type=int, default=30)
    ap.add_argument('--lr', type=float, default=1e-3)
    ap.add_argument('--batch-size', type=int, default=1024)
    ap.add_argument('--gen-only', action='store_true')
    ap.add_argument('--train-only', action='store_true')
    ap.add_argument('--force-gen', action='store_true')
    ap.add_argument('--regate', action='store_true')
    args = ap.parse_args()
    MS.set_below_normal()
    if not args.train_only:
        gen_dataset(args)
    if not args.gen_only:
        train_and_gate(args)


if __name__ == '__main__':
    main()
