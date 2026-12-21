import argparse
import json
import math
import os
import sys
import time

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import common as C
from dataset import OppDataset
from model_oppnet import OppNet, nparams, trainable_nparams
from evaluate import evaluate_model, val_entries


def collate_items(items):
    obs = torch.from_numpy(np.stack([x['obs'] for x in items], axis=0))
    y_wait = torch.from_numpy(np.stack([x['y_wait'] for x in items], axis=0))
    y_tenpai = torch.from_numpy(np.stack([x['y_tenpai'] for x in items], axis=0))
    y_hand = torch.from_numpy(np.stack([x['y_hand'] for x in items], axis=0))
    y_val = torch.from_numpy(np.stack([x['y_val'] for x in items], axis=0))
    wait_mask = torch.from_numpy(np.stack([x['wait_mask'] for x in items], axis=0))
    return {
        'obs': obs, 'y_wait': y_wait, 'y_tenpai': y_tenpai,
        'y_hand': y_hand, 'y_val': y_val, 'wait_mask': wait_mask,
    }


def composite_score(metrics):
    s = metrics.get('slices', {})
    ri = s.get('riichi', {})
    al = s.get('all', {})
    da = s.get('damen', {})
    op = s.get('open2', {})
    w = ri.get('wait_tile_auc')
    if w is None:
        w = al.get('wait_tile_auc') or 0.5
    t = al.get('tenpai_auc') or 0.5
    td = da.get('tenpai_auc') or 0.5
    to = op.get('tenpai_auc') or 0.5
    kl = al.get('hand_kl')
    kl = 1.2 if kl is None else kl
    vm = al.get('val_mae')
    vm = 3000.0 if vm is None else vm
    return float(w + 0.3 * t + 0.2 * td + 0.1 * to - 0.05 * kl - 0.00002 * vm)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=float, default=360.0)
    ap.add_argument('--batch-size', type=int, default=256)
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--eval-workers', type=int, default=4)
    ap.add_argument('--eval-every', type=int, default=4000)
    ap.add_argument('--resume', action='store_true')
    ap.add_argument('--lr', type=float, default=3e-4)
    ap.add_argument('--min-lr', type=float, default=1e-5)
    ap.add_argument('--warmup', type=int, default=400)
    ap.add_argument('--wait-pos-weight', type=float, default=10.0)
    ap.add_argument('--tenpai-pos-weight', type=float, default=3.0)
    ap.add_argument('--ckpt', default=os.path.join(C.ROOT, '.workbuddy', 'mortal',
                                                   'checkpoints', 'oppnet', 'oppnet_best.pth'))
    ap.add_argument('--log', default=os.path.join(HERE, 'train_log.jsonl'))
    ap.add_argument('--init-eval', action='store_true')
    args = ap.parse_args()
    device = torch.device('cuda')
    os.makedirs(os.path.dirname(args.ckpt), exist_ok=True)
    man = json.load(open(os.path.join(C.CACHE, 'manifest.json'), encoding='utf-8'))
    train_entries = [e for e in man['entries'] if e['split'] == 'train' and
                     os.path.isfile(os.path.join(C.CACHE, 'labels_train', e['uuid'] + '.npz'))]
    vals = val_entries()
    print('train_entries', len(train_entries), 'val_entries', len(vals), flush=True)
    model = OppNet().to(device)
    model.train()
    print('params total', nparams(model), 'trainable', trainable_nparams(model), flush=True)
    best_comp = -1e9
    start_step = 0
    if args.resume and os.path.isfile(args.ckpt):
        ck0 = torch.load(args.ckpt, map_location='cpu', weights_only=True)
        model.load_trainable_state_dict(ck0['state_dict'])
        best_comp = float(ck0.get('composite', -1e9))
        start_step = int(ck0.get('step', 0))
        print('resumed from', args.ckpt, 'step', start_step, 'best_comp', best_comp, flush=True)
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad],
                            lr=args.lr, weight_decay=1e-4)
    pw_wait = torch.tensor(args.wait_pos_weight, device=device)
    pw_ten = torch.tensor(args.tenpai_pos_weight, device=device)
    start = time.time()
    deadline = start + args.minutes * 60.0
    step = start_step
    epoch = 0
    best_step = start_step
    no_improve = 0
    logf = open(args.log, 'a', encoding='utf-8')
    torch.cuda.reset_peak_memory_stats()

    def run_eval(tag):
        nonlocal best_comp, best_step, no_improve
        model.eval()
        t0 = time.time()
        metrics = evaluate_model(model, vals, device=device, workers=args.eval_workers,
                                 batch_size=256, calibrate=False)
        comp = composite_score(metrics)
        improved = comp > best_comp
        if improved:
            best_comp = comp
            best_step = step
            no_improve = 0
            ck = {
                'state_dict': model.trainable_state_dict(),
                'step': step, 'epoch': epoch,
                'composite': comp, 'val_metrics': metrics,
                'config': {
                    'version': 4, 'blocks': 40, 'channels': 192,
                    'frozen_blocks': 36, 'trainable_blocks': 4,
                    'wait_pos_weight': args.wait_pos_weight,
                    'tenpai_pos_weight': args.tenpai_pos_weight,
                },
            }
            torch.save(ck, args.ckpt)
        else:
            no_improve += 1
        rec = {'t': round(time.time() - start, 1), 'step': step, 'epoch': epoch,
               'eval_tag': tag, 'composite': comp, 'improved': bool(improved),
               'eval_sec': round(time.time() - t0, 1),
               'slices': {k: {kk: v.get(kk) for kk in (
                   'wait_tile_auc', 'wait_tile_ap', 'tenpai_auc', 'tenpai_ap',
                   'tenpai_ece_cal', 'hand_ll', 'hand_kl', 'val_mae', 'val_rmse',
                   'val_mangan_auc', 'topk', 'n_opp', 'n_tenpai')}
                   for k, v in metrics.get('slices', {}).items()}}
        logf.write(json.dumps(rec, ensure_ascii=False) + '\n')
        logf.flush()
        print('EVAL', json.dumps(rec, ensure_ascii=False)[:1200], flush=True)
        model.train()
        return comp, improved

    if args.init_eval:
        run_eval('init')

    while time.time() < deadline:
        epoch += 1
        ds = OppDataset('train', train_entries, shuffle_seed=epoch, include_meta=False)
        dl = DataLoader(ds, batch_size=args.batch_size, num_workers=args.workers,
                        pin_memory=True, shuffle=False, drop_last=True,
                        prefetch_factor=2 if args.workers > 0 else None,
                        collate_fn=collate_items)
        for batch in dl:
            if time.time() >= deadline:
                break
            obs = batch['obs'].to(device, non_blocking=True)
            y_wait = batch['y_wait'].to(device, non_blocking=True).float()
            y_ten = batch['y_tenpai'].to(device, non_blocking=True).float()
            y_hand = batch['y_hand'].to(device, non_blocking=True).long()
            y_val = batch['y_val'].to(device, non_blocking=True).float()
            wmask = batch['wait_mask'].to(device, non_blocking=True).bool()
            step += 1
            if step <= args.warmup:
                lr = args.lr * max(1e-3, step / max(1, args.warmup))
            else:
                prog = min(1.0, max(0.0, (time.time() - start) / max(1.0, args.minutes * 60.0)))
                lr = args.min_lr + 0.5 * (args.lr - args.min_lr) * (1.0 + math.cos(math.pi * prog))
            for pg in opt.param_groups:
                pg['lr'] = lr
            with torch.autocast('cuda', dtype=torch.bfloat16):
                out = model(obs)
                lw = F.binary_cross_entropy_with_logits(
                    out['wait'].float()[wmask[:, None, :].expand_as(out['wait']).bool()],
                    y_wait[wmask[:, None, :].expand_as(out['wait']).bool()],
                    pos_weight=pw_wait)
                lt = F.binary_cross_entropy_with_logits(out['tenpai'].float(), y_ten,
                                                        pos_weight=pw_ten)
                lh = F.cross_entropy(
                    out['hand'].float().reshape(obs.shape[0] * 3, 4, 34),
                    y_hand.reshape(obs.shape[0] * 3, 34))
                vm = y_ten > 0.5
                if vm.any():
                    lv = F.smooth_l1_loss(out['val'].float()[vm], y_val[vm])
                else:
                    lv = out['val'].float().sum() * 0.0
                loss = lw + lt + lh + lv
            if not torch.isfinite(loss):
                print('nonfinite loss step', step, flush=True)
                opt.zero_grad(set_to_none=True)
                continue
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
            opt.step()
            if step % 100 == 0:
                rec = {'t': round(time.time() - start, 1), 'step': step, 'epoch': epoch,
                       'lr': lr, 'loss': float(loss.detach().cpu()),
                       'lw': float(lw.detach().cpu()), 'lt': float(lt.detach().cpu()),
                       'lh': float(lh.detach().cpu()), 'lv': float(lv.detach().cpu()),
                       'mem_mb': round(torch.cuda.max_memory_allocated() / 1e6, 1)}
                logf.write(json.dumps(rec) + '\n')
                logf.flush()
                if step % 500 == 0:
                    print('STEP', json.dumps(rec), flush=True)
            if step % args.eval_every == 0:
                comp, improved = run_eval('periodic')
                if no_improve >= 3:
                    print('early stop no_improve=3', flush=True)
                    break
        if no_improve >= 3:
            break
    run_eval('final')
    logf.close()
    print('DONE steps', step, 'best_step', best_step, 'best_comp', best_comp,
          'elapsed', round(time.time() - start, 1), 'peak_mb',
          round(torch.cuda.max_memory_allocated() / 1e6, 1), flush=True)


if __name__ == '__main__':
    main()
