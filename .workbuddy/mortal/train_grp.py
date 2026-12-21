import argparse
import ctypes
import glob
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'lab', 'arena'))
sys.path.insert(0, os.path.join(HERE, 'vendored'))
sys.path.insert(0, HERE)

import numpy as np
import torch
from torch import nn

from model import Brain, DQN
from engine import MortalEngine
from libriichi.arena import OneVsThree
from libriichi.dataset import Grp
from grp_net import GRPNet, build_features, INPUT_DIM


def log(msg):
    sys.stderr.write('[grp] %s\n' % msg)
    sys.stderr.flush()


def set_below_normal():
    try:
        ctypes.windll.kernel32.SetPriorityClass(
            ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


def load_engine(path, device, name):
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
    return MortalEngine(brain, dqn, is_oracle=False, version=ver, device=device,
                        enable_amp=True, enable_quick_eval=True,
                        enable_rule_based_agari_guard=True, name=name)


def generate_dataset(args, device, out_npz):
    if args.reuse_data and os.path.isfile(out_npz):
        log('reuse dataset %s' % out_npz)
        return
    s42 = load_engine(os.path.join(HERE, 'weights', 's42-inference.pth'), device, 's42')
    w582 = load_engine(os.path.join(HERE, 'weights', 'mortal_582500.pth'), device, '582500')
    total_seeds = int(round(args.games / 4.0))
    chunk = args.chunk_seeds
    tmp_dir = os.path.join(args.out, 'tmp_gen')
    Xs, ys, gids, bases, stages = [], [], [], [], []
    gid = 0
    done_seeds = 0
    t0 = time.time()
    chunk_i = 0
    while done_seeds < total_seeds:
        n = min(chunk, total_seeds - done_seeds)
        if os.path.isdir(tmp_dir):
            shutil.rmtree(tmp_dir)
        os.makedirs(tmp_dir)
        env = OneVsThree(disable_progress_bar=True, log_dir=tmp_dir, length=args.length)
        t1 = time.time()
        env.py_vs_py(challenger=s42, champion=w582,
                     seed_start=(args.seed_start + done_seeds, args.seed_key),
                     seed_count=n)
        files = sorted(glob.glob(os.path.join(tmp_dir, '*.json.gz')))
        gs = Grp.load_gz_log_files(files)
        ng = 0
        for g in gs:
            feat = g.take_feature()
            rbp = list(g.take_rank_by_player())
            if feat.shape[0] == 0:
                continue
            for p in range(4):
                X = build_features(feat, p)
                k = X.shape[0]
                Xs.append(X)
                ys.append(np.full(k, int(rbp[p]), dtype=np.int64))
                gids.append(np.full(k, gid, dtype=np.int32))
                sc = feat[:, 3:7]
                order = np.argsort(-sc, axis=1, kind='stable')
                cur_rank = np.zeros(k, dtype=np.int64)
                for r in range(4):
                    cur_rank[order[:, r] == p] = r
                bases.append(cur_rank)
                stages.append(np.clip(feat[:, 0].astype(np.int64), 0, 7))
            gid += 1
            ng += 1
        done_seeds += n
        chunk_i += 1
        log('chunk %d seeds=%d games=%d cum_games=%d samples=%d %.0fs (%.2f games/s)' % (
            chunk_i, n, ng, gid, sum(x.shape[0] for x in Xs), time.time() - t1,
            (done_seeds * 4) / max(1e-6, time.time() - t0)))
    shutil.rmtree(tmp_dir, ignore_errors=True)
    X = np.concatenate(Xs, axis=0)
    y = np.concatenate(ys, axis=0)
    gid_arr = np.concatenate(gids, axis=0)
    base = np.concatenate(bases, axis=0)
    stage = np.concatenate(stages, axis=0)
    os.makedirs(args.out, exist_ok=True)
    np.savez_compressed(out_npz, X=X, y=y, game_id=gid_arr, base=base, stage=stage)
    log('dataset saved %s X=%s y=%s games=%d elapsed=%.0fs' % (
        out_npz, X.shape, y.shape, gid, time.time() - t0))


def metrics(probs, y, base, stage, n_stage):
    n = len(y)
    eps = 1e-12
    p_true = np.clip(probs[np.arange(n), y], eps, 1.0)
    nll = float(-np.mean(np.log(p_true)))
    oh = np.zeros_like(probs)
    oh[np.arange(n), y] = 1.0
    brier = float(np.mean(np.sum((probs - oh) ** 2, axis=1)))
    acc = float(np.mean(np.argmax(probs, axis=1) == y))
    bprob = np.full_like(probs, 1e-6)
    bprob[np.arange(n), base] = 1.0 - 3e-6
    bnll = float(-np.mean(np.log(np.clip(bprob[np.arange(n), y], eps, 1.0))))
    bbrier = float(np.mean(np.sum((bprob - oh) ** 2, axis=1)))
    bacc = float(np.mean(base == y))
    calib = {}
    for s in range(n_stage):
        m = stage == s
        if int(m.sum()) < 100:
            continue
        emp = np.array([float(np.mean(y[m] == r)) for r in range(4)])
        pred = probs[m].mean(axis=0)
        calib[str(s)] = {
            'n': int(m.sum()),
            'emp': [round(float(v), 4) for v in emp],
            'pred': [round(float(v), 4) for v in pred],
            'err': round(float(np.mean(np.abs(emp - pred))), 4),
        }
    max_calib = max((v['err'] for v in calib.values()), default=0.0)
    return {'nll': nll, 'brier': brier, 'acc': acc,
            'base_nll': bnll, 'base_brier': bbrier, 'base_acc': bacc,
            'calib': calib, 'max_calib_err': max_calib}


def train_grp(args, out_npz, report_path):
    d = np.load(out_npz)
    X = d['X'].astype(np.float32)
    y = d['y'].astype(np.int64)
    gid = d['game_id']
    base = d['base'].astype(np.int64)
    stage = d['stage'].astype(np.int64)
    games = np.unique(gid)
    rng = np.random.RandomState(args.split_seed)
    rng.shuffle(games)
    n_val = max(1, int(len(games) * args.val_frac))
    val_games = set(int(g) for g in games[:n_val])
    val_mask = np.isin(gid, list(val_games))
    tr_mask = ~val_mask
    Xtr, ytr = torch.from_numpy(X[tr_mask]), torch.from_numpy(y[tr_mask])
    Xva = torch.from_numpy(X[val_mask])
    yva_np = y[val_mask]
    log('split games train=%d val=%d samples train=%d val=%d' % (
        len(games) - n_val, n_val, int(tr_mask.sum()), int(val_mask.sum())))
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    torch.manual_seed(args.seed)
    net = GRPNet(input_dim=INPUT_DIM, hidden=args.hidden, blocks=args.blocks).to(device)
    opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=args.wd)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=args.epochs)
    lossf = nn.CrossEntropyLoss()
    ntr = Xtr.shape[0]
    best = None
    best_state = None
    hist = []
    for ep in range(1, args.epochs + 1):
        net.train()
        perm = torch.randperm(ntr)
        tot = 0.0
        nb = 0
        for i in range(0, ntr, args.batch):
            idx = perm[i:i + args.batch]
            xb = Xtr[idx].to(device)
            yb = ytr[idx].to(device)
            opt.zero_grad(set_to_none=True)
            logits = net(xb)
            loss = lossf(logits, yb)
            loss.backward()
            opt.step()
            tot += float(loss.detach()) * len(idx)
            nb += len(idx)
        sched.step()
        tr_loss = tot / max(1, nb)
        net.eval()
        with torch.inference_mode():
            probs = []
            for i in range(0, Xva.shape[0], 4096):
                probs.append(net(Xva[i:i + 4096].to(device)).softmax(-1).cpu().numpy())
        probs = np.concatenate(probs, axis=0)
        m = metrics(probs, yva_np, base[val_mask], stage[val_mask], 8 if args.length > 4 else 4)
        hist.append({'epoch': ep, 'train_loss': round(tr_loss, 4), 'val_nll': round(m['nll'], 4),
                     'val_brier': round(m['brier'], 4), 'val_acc': round(m['acc'], 4),
                     'max_calib_err': m['max_calib_err']})
        log('ep %02d train=%.4f val_nll=%.4f brier=%.4f acc=%.4f calib=%.4f' % (
            ep, tr_loss, m['nll'], m['brier'], m['acc'], m['max_calib_err']))
        if best is None or m['nll'] < best['nll']:
            best = m
            best_state = {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}
        if ep >= 6 and len(hist) >= 6 and best['nll'] >= min(h['val_nll'] for h in hist[-6:]):
            pass
    os.makedirs(os.path.dirname(out_npz), exist_ok=True)
    ck = {'model': best_state,
          'config': {'input_dim': INPUT_DIM, 'hidden': args.hidden, 'blocks': args.blocks},
          'val': {'nll': best['nll'], 'brier': best['brier'], 'acc': best['acc']}}
    torch.save(ck, args.grp_out)
    rep = {'dataset': out_npz, 'games': int(len(games)), 'train_samples': int(tr_mask.sum()),
           'val_samples': int(val_mask.sum()), 'val': best, 'history': hist,
           'config': {'length': args.length, 'hidden': args.hidden, 'blocks': args.blocks,
                      'epochs': args.epochs, 'lr': args.lr}}
    ok = (best['nll'] < best['base_nll'] and best['brier'] < best['base_brier']
          and best['max_calib_err'] <= 0.05)
    rep['pass'] = bool(ok)
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    log('GRP val nll=%.4f (base %.4f) brier=%.4f (base %.4f) acc=%.4f (base %.4f) max_calib=%.4f' % (
        best['nll'], best['base_nll'], best['brier'], best['base_brier'],
        best['acc'], best['base_acc'], best['max_calib_err']))
    log('GRP_RESULT %s' % ('PASS' if ok else 'FAIL'))
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', default='tonpuu', choices=('tonpuu', 'hanchan'))
    ap.add_argument('--games', type=int, default=24000)
    ap.add_argument('--chunk-seeds', type=int, default=400)
    ap.add_argument('--seed-start', type=int, default=50000)
    ap.add_argument('--seed-key', type=int, default=0x5A17)
    ap.add_argument('--out', default=os.path.join(HERE, 'checkpoints', 'grp'))
    ap.add_argument('--grp-out', default=os.path.join(HERE, 'checkpoints', 'grp', 'grp_best.pth'))
    ap.add_argument('--reuse-data', action='store_true')
    ap.add_argument('--epochs', type=int, default=30)
    ap.add_argument('--batch', type=int, default=1024)
    ap.add_argument('--hidden', type=int, default=192)
    ap.add_argument('--blocks', type=int, default=3)
    ap.add_argument('--lr', type=float, default=1e-3)
    ap.add_argument('--wd', type=float, default=1e-4)
    ap.add_argument('--val-frac', type=float, default=0.1)
    ap.add_argument('--split-seed', type=int, default=1234)
    ap.add_argument('--seed', type=int, default=1234)
    args = ap.parse_args()
    args.length = 4 if args.mode == 'tonpuu' else 8
    set_below_normal()
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    os.makedirs(args.out, exist_ok=True)
    out_npz = os.path.join(args.out, 'dataset_%s.npz' % args.mode)
    generate_dataset(args, device, out_npz)
    ok = train_grp(args, out_npz, os.path.join(args.out, 'grp_report.json'))
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
