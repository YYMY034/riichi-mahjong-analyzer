import argparse
import ctypes
import glob
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
from functools import partial

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.dirname(HERE)
for _p in (HERE, MORTAL, os.path.join(MORTAL, 'lab', 'arena'), os.path.join(MORTAL, 'vendored')):
    if _p not in sys.path:
        sys.path.append(_p)

import numpy as np
import torch
from torch import nn, optim
from torch.amp import GradScaler
from torch.nn.utils import clip_grad_norm_
from torch.utils.data import DataLoader, IterableDataset

from model import Brain, DQN, AuxNet
from engine import MortalEngine
from libriichi.arena import OneVsThree
from libriichi.dataset import GameplayLoader

import grp_south_net as GN
import ms_scoring as MS

U_SCALED = [3.125, 1.5, -0.125, -5.25]


def log(msg):
    sys.stderr.write('[grpsouthrl] %s\n' % msg)
    sys.stderr.flush()


def set_below_normal():
    try:
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


class CosineWarmup:
    def __init__(self, opt, warmup, total, peak, final):
        self.opt = opt
        self.warmup = max(1, warmup)
        self.total = max(self.warmup + 1, total)
        self.peak = peak
        self.final = final
        self.step_i = 0
        self.set_lr(self._lr(0))

    def _lr(self, i):
        if i < self.warmup:
            return self.peak * i / self.warmup
        t = min(1.0, (i - self.warmup) / max(1, self.total - self.warmup))
        return self.final + 0.5 * (self.peak - self.final) * (1 + math.cos(math.pi * t))

    def set_lr(self, lr):
        for g in self.opt.param_groups:
            g['lr'] = lr

    def step(self):
        self.step_i += 1
        self.set_lr(self._lr(self.step_i))

    def state_dict(self):
        return {'step_i': self.step_i, 'warmup': self.warmup, 'total': self.total,
                'peak': self.peak, 'final': self.final}

    def load_state_dict(self, st):
        self.step_i = int(st.get('step_i', 0))
        self.warmup = int(st.get('warmup', self.warmup))
        self.total = int(st.get('total', self.total))
        self.peak = float(st.get('peak', self.peak))
        self.final = float(st.get('final', self.final))
        self.set_lr(self._lr(self.step_i))


def load_state(path):
    st = torch.load(path, map_location='cpu', weights_only=True)
    cfg = st.get('config') or {}
    ctl = cfg.get('control') or {}
    rs = cfg.get('resnet') or {}
    ver = int(ctl.get('version', 4))
    blocks = int(rs.get('num_blocks', 40))
    ch = int(rs.get('conv_channels', 192))
    return st, ver, blocks, ch


def build_model(version, blocks, channels):
    return Brain(version=version, num_blocks=blocks, conv_channels=channels), DQN(version=version)


def make_engine(brain, dqn, version, device, name, eps=0.0, temp=0.05, amp=True):
    return MortalEngine(brain, dqn, is_oracle=False, version=version, device=device,
                        enable_amp=amp, enable_quick_eval=True,
                        enable_rule_based_agari_guard=True, name=name,
                        boltzmann_epsilon=eps, boltzmann_temp=temp, top_p=1.0)


def gen_games(args, learner_brain, learner_dqn, version, device, pool, seed_start, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    for p in glob.glob(os.path.join(out_dir, '*.json.gz')):
        os.remove(p)
    chal = make_engine(learner_brain, learner_dqn, version, device, 'trainee',
                       eps=args.boltzmann_epsilon, temp=args.boltzmann_temp)
    total_seeds = 0
    for name, share, weights in pool:
        n = int(round(args.seeds_per_iter * share))
        if n <= 0:
            continue
        if weights == '__self__':
            champ_brain, champ_dqn = build_model(version, args.blocks, args.channels)
            champ_brain.load_state_dict(learner_brain.state_dict())
            champ_dqn.load_state_dict(learner_dqn.state_dict())
            champ_name = 'self'
        else:
            st, cver, cblocks, cch = load_state(weights)
            champ_brain, champ_dqn = build_model(cver, cblocks, cch)
            champ_brain.load_state_dict(st['mortal'])
            champ_dqn.load_state_dict(st['current_dqn'])
            champ_name = os.path.basename(weights)
        champ_brain.to(device)
        champ_dqn.to(device)
        champ = make_engine(champ_brain, champ_dqn, version, device, champ_name)
        sub = os.path.join(out_dir, name)
        os.makedirs(sub, exist_ok=True)
        for p in glob.glob(os.path.join(sub, '*.json.gz')):
            os.remove(p)
        t0 = time.time()
        env = OneVsThree(disable_progress_bar=True, log_dir=sub, length=args.length)
        env.py_vs_py(challenger=chal, champion=champ,
                     seed_start=(seed_start + total_seeds, args.seed_key), seed_count=n)
        total_seeds += n
        log('gen %-8s seeds=%d games=%d %.1fs' % (name, n, n * 4, time.time() - t0))
        del champ, champ_brain, champ_dqn
        torch.cuda.empty_cache()
    files = sorted(glob.glob(os.path.join(out_dir, '*', '*.json.gz')))
    return files, total_seeds


class DenseGRPCalcSouth:
    def __init__(self, weights_path, u):
        self.net = GN.load_grp_south(weights_path, 'cpu')
        self.u = np.asarray(u, dtype=np.float64)

    def __call__(self, player_id, feat, rank_by_player, final_scores):
        feat = np.asarray(feat, dtype=np.float64)
        n = feat.shape[0]
        stage = feat[:, 0].astype(np.int64)
        X = GN.build_features_batch(stage, feat[:, 1], feat[:, 2], feat[:, 3:7] * 1e4, stage % 4,
                                    np.full(n, int(player_id), dtype=np.int64))
        with torch.inference_mode():
            logits, sc = self.net(torch.from_numpy(X))
            prob = logits.softmax(-1).numpy().astype(np.float64)
            pred = sc.numpy().astype(np.float64)
        phi = prob @ self.u + 0.25 * pred
        rk = int(rank_by_player[int(player_id)])
        terminal = float(self.u[rk]) + 0.25 * (float(final_scores[int(player_id)]) - 25000.0) / 10000.0
        seq = np.concatenate((phi, [terminal]))
        return seq[1:] - seq[:-1]


class SouthSampleStream(IterableDataset):
    def __init__(self, file_list, version, grp_calc, gamma, file_batch, epochs=1, shuffle=True):
        super().__init__()
        self.file_list = list(file_list)
        self.version = version
        self.grp_calc = grp_calc
        self.gamma = gamma
        self.file_batch = max(1, file_batch)
        self.epochs = epochs
        self.shuffle = shuffle

    def __iter__(self):
        for _ in range(self.epochs):
            files = list(self.file_list)
            if self.shuffle:
                random.shuffle(files)
            for i in range(0, len(files), self.file_batch):
                chunk = files[i:i + self.file_batch]
                loader = GameplayLoader(self.version, oracle=False)
                try:
                    data = loader.load_gz_log_files(chunk)
                except Exception as e:
                    log('skip chunk %s: %s' % (chunk[:1], e))
                    continue
                for file_games in data:
                    for game in file_games:
                        yield from self._samples(game)

    def _samples(self, game):
        obs = game.take_obs()
        actions = game.take_actions()
        masks = game.take_masks()
        at_kyoku = game.take_at_kyoku()
        dones = game.take_dones()
        apply_gamma = game.take_apply_gamma()
        grp = game.take_grp()
        player_id = game.take_player_id()
        feat = grp.take_feature()
        rank_by_player = grp.take_rank_by_player()
        final_scores = grp.take_final_scores()
        n = len(obs)
        if n == 0:
            return
        rew = np.asarray(self.grp_calc(player_id, feat, rank_by_player, final_scores), dtype=np.float64)
        scores_seq = np.concatenate((feat[:, 3:] * 1e4, [final_scores]))
        rank_seq = (-scores_seq).argsort(-1, kind='stable').argsort(-1, kind='stable')
        player_ranks = rank_seq[:, player_id]
        steps_to_done = np.zeros(n, dtype=np.int64)
        for i in reversed(range(n)):
            if not dones[i]:
                steps_to_done[i] = steps_to_done[i + 1] + int(apply_gamma[i])
        for i in range(n):
            k = int(at_kyoku[i])
            target = self.gamma ** int(steps_to_done[i]) * float(rew[k])
            yield (np.asarray(obs[i], dtype=np.float32), int(actions[i]),
                   np.asarray(masks[i], dtype=bool), target,
                   int(player_ranks[min(k + 1, len(player_ranks) - 1)]))


def freeze_encoder_blocks(brain, n):
    net = brain.encoder.net
    frozen = 0
    for i in range(1, 1 + n):
        for p in net[i].parameters():
            p.requires_grad = False
        frozen += 1
    return frozen


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--weights', default=os.path.join(MORTAL, 'weights', 's42-inference.pth'))
    ap.add_argument('--grp-weights', default=os.path.join(MORTAL, 'checkpoints', 'grp_south_ms', 'grp_south_net.pth'))
    ap.add_argument('--pool', default='self=0.4,s42=0.4,582500=0.2')
    ap.add_argument('--seeds-per-iter', type=int, default=200)
    ap.add_argument('--steps-per-iter', type=int, default=800)
    ap.add_argument('--batch-size', type=int, default=256)
    ap.add_argument('--file-batch', type=int, default=8)
    ap.add_argument('--lr', type=float, default=1.5e-5)
    ap.add_argument('--lr-final', type=float, default=3e-6)
    ap.add_argument('--warmup', type=int, default=300)
    ap.add_argument('--max-total-steps', type=int, default=200000)
    ap.add_argument('--gamma', type=float, default=1.0)
    ap.add_argument('--cql-weight', type=float, default=3.0)
    ap.add_argument('--rank-ce-weight', type=float, default=0.2)
    ap.add_argument('--kl-weight', type=float, default=0.12)
    ap.add_argument('--kl-frac', type=float, default=0.25)
    ap.add_argument('--kl-temp', type=float, default=1.0)
    ap.add_argument('--kl-alarm', type=float, default=1.2)
    ap.add_argument('--kl-alarm-patience', type=int, default=3)
    ap.add_argument('--max-grad-norm', type=float, default=0.5)
    ap.add_argument('--weight-decay', type=float, default=0.01)
    ap.add_argument('--amp', default='bf16', choices=('bf16', 'fp16', 'off'))
    ap.add_argument('--blocks', type=int, default=40)
    ap.add_argument('--channels', type=int, default=192)
    ap.add_argument('--freeze-blocks', type=int, default=26)
    ap.add_argument('--boltzmann-epsilon', type=float, default=0.005)
    ap.add_argument('--boltzmann-temp', type=float, default=0.05)
    ap.add_argument('--seed-key', type=int, default=0x5A17)
    ap.add_argument('--seed-start', type=int, default=300000)
    ap.add_argument('--out', default=os.path.join(MORTAL, 'checkpoints', 'grp_south_ms'))
    ap.add_argument('--num-workers', type=int, default=6)
    ap.add_argument('--eval-every', type=int, default=4)
    ap.add_argument('--eval-seeds', type=int, default=150)
    ap.add_argument('--eval-seed-start', type=int, default=400000)
    ap.add_argument('--minutes', type=float, default=330)
    ap.add_argument('--iterations', type=int, default=0)
    ap.add_argument('--cand-kl-max', type=float, default=0.6)
    args = ap.parse_args()
    args.length = 8
    set_below_normal()
    device = torch.device('cuda')
    torch.backends.cudnn.benchmark = True
    os.makedirs(args.out, exist_ok=True)
    st, version, blocks, ch = load_state(args.weights)
    brain, dqn = build_model(version, blocks, ch)
    brain.load_state_dict(st['mortal'])
    dqn.load_state_dict(st['current_dqn'])
    brain.to(device)
    dqn.to(device)
    brain.freeze_bn(True)
    aux = AuxNet((4,)).to(device)
    ref_brain, ref_dqn = build_model(version, blocks, ch)
    ref_brain.load_state_dict(st['mortal'])
    ref_dqn.load_state_dict(st['current_dqn'])
    ref_brain.to(device).eval()
    ref_dqn.to(device).eval()
    ref_brain.freeze_bn(True)
    n_frozen = freeze_encoder_blocks(brain, args.freeze_blocks)
    trainable = [p for p in list(brain.parameters()) + list(dqn.parameters()) + list(aux.parameters())
                 if p.requires_grad]
    log('frozen encoder blocks=%d trainable_tensors=%d' % (n_frozen, len(trainable)))
    decay, no_decay = [], []
    for model in (brain, dqn, aux):
        for mod_name, mod in model.named_modules():
            for name, p in mod.named_parameters(prefix=mod_name, recurse=False):
                if not p.requires_grad:
                    continue
                if isinstance(mod, (nn.Linear, nn.Conv1d)) and name.endswith('weight'):
                    decay.append(p)
                else:
                    no_decay.append(p)
    opt = optim.AdamW([{'params': decay, 'weight_decay': args.weight_decay},
                       {'params': no_decay}], lr=args.lr, betas=(0.9, 0.999), eps=1e-8)
    sched = CosineWarmup(opt, args.warmup, args.max_total_steps, args.lr, args.lr_final)
    scaler = GradScaler('cuda', enabled=(args.amp == 'fp16'))
    use_bf16 = args.amp == 'bf16'
    grp_calc = DenseGRPCalcSouth(args.grp_weights, U_SCALED)
    log('grp=%s u_scaled=%s' % (os.path.basename(args.grp_weights), U_SCALED))
    state = {'steps': 0, 'iters': 0, 'seed_cursor': args.seed_start}
    pool = []
    for item in args.pool.split(','):
        item = item.strip()
        if not item:
            continue
        nm, rest = item.split('=', 1) if '=' in item else (item, '1.0')
        share = float(rest)
        if nm == 'self':
            pool.append(('self', share, '__self__'))
        elif nm == 's42':
            pool.append(('s42', share, os.path.join(MORTAL, 'weights', 's42-inference.pth')))
        elif nm == '582500':
            pool.append(('582500', share, os.path.join(MORTAL, 'weights', 'mortal_582500.pth')))
        else:
            pool.append((nm, share, os.path.abspath(nm)))
    tot = sum(p[1] for p in pool)
    pool = [(n, s / tot, w) for n, s, w in pool]
    log('pool %s mode=length8 u=%s kl=%.2f lr=%g->%g freeze=%d' % (
        [(n, round(s, 3)) for n, s, _ in pool], U_SCALED, args.kl_weight, args.lr, args.lr_final, args.freeze_blocks))
    run_dir = os.path.join(args.out, 'iter_%s' % time.strftime('%Y%m%d_%H%M%S'))
    os.makedirs(run_dir, exist_ok=True)
    with open(os.path.join(run_dir, 'args.json'), 'w', encoding='utf-8') as f:
        json.dump(vars(args), f, ensure_ascii=False, indent=1)
    metrics_path = os.path.join(run_dir, 'metrics.jsonl')
    t_start = time.time()
    deadline = t_start + args.minutes * 60 if args.minutes > 0 else None
    ema = {'dqn': None, 'cql': None, 'rank': None, 'kl': None}
    stopped = False
    kl_hi = 0
    smoke_done = False
    first_loss = None
    eval_rows = []
    while not stopped:
        it = state['iters'] + 1
        gen_dir = os.path.join(run_dir, 'gen', 'it%04d' % it)
        t0 = time.time()
        files, used_seeds = gen_games(args, brain, dqn, version, device, pool, state['seed_cursor'], gen_dir)
        state['seed_cursor'] += used_seeds
        gen_s = time.time() - t0
        if not files:
            log('no games generated, abort')
            break
        stream = SouthSampleStream(files, version, grp_calc, args.gamma, args.file_batch)
        dl_kw = {}
        if args.num_workers > 0:
            dl_kw['prefetch_factor'] = 2
        loader = DataLoader(stream, batch_size=args.batch_size, drop_last=True,
                            num_workers=max(0, args.num_workers), pin_memory=True,
                            persistent_workers=False, **dl_kw)
        brain.train()
        dqn.train()
        aux.train()
        mse = nn.MSELoss()
        ce = nn.CrossEntropyLoss()
        opt.zero_grad(set_to_none=True)
        n_steps = 0
        t_train = time.time()
        samples = 0
        for obs, act, mask, target, rank in loader:
            if first_loss is None:
                log('smoke targets mean=%.3f std=%.3f min=%.3f max=%.3f' % (
                    float(target.mean()), float(target.std()), float(target.min()), float(target.max())))
            obs = obs.to(device, non_blocking=True)
            act = act.to(device, non_blocking=True).long()
            mask = mask.to(device, non_blocking=True).bool()
            target = target.to(device, non_blocking=True).float()
            rank = rank.to(device, non_blocking=True).long()
            with torch.autocast('cuda', enabled=(args.amp != 'off'), dtype=torch.bfloat16 if use_bf16 else torch.float16):
                phi = brain(obs)
                q_out = dqn(phi, mask)
                q = q_out.gather(1, act[:, None]).squeeze(1)
                dqn_loss = 0.5 * mse(q.float(), target)
                neg = q_out.masked_fill(~mask, -1e4)
                cql_loss = neg.logsumexp(-1).mean() - q.mean()
                next_rank_logits, = aux(phi.float())
                rank_loss = ce(next_rank_logits, rank)
                kl_loss = torch.zeros((), device=device)
                if args.kl_weight > 0 and args.kl_frac > 0:
                    nk = max(1, int(obs.shape[0] * args.kl_frac))
                    idx = torch.randperm(obs.shape[0], device=device)[:nk]
                    with torch.no_grad():
                        rphi = ref_brain(obs[idx])
                        rq = ref_dqn(rphi, mask[idx])
                    lq = q_out[idx].float().masked_fill(~mask[idx], -1e4)
                    lqr = rq.float().masked_fill(~mask[idx], -1e4)
                    logp = torch.log_softmax(lq / args.kl_temp, -1)
                    logpr = torch.log_softmax(lqr / args.kl_temp, -1)
                    pr = logpr.exp()
                    kl_loss = (pr * (logpr - logp)).sum(-1).mean()
                loss = (dqn_loss + args.cql_weight * cql_loss
                        + args.rank_ce_weight * rank_loss + args.kl_weight * kl_loss)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            if args.max_grad_norm > 0:
                clip_grad_norm_(trainable, args.max_grad_norm)
            scaler.step(opt)
            scaler.update()
            opt.zero_grad(set_to_none=True)
            sched.step()
            state['steps'] += 1
            n_steps += 1
            samples += int(obs.shape[0])
            for k, v in (('dqn', dqn_loss), ('cql', cql_loss), ('rank', rank_loss), ('kl', kl_loss)):
                val = float(v.detach())
                ema[k] = val if ema[k] is None else 0.98 * ema[k] + 0.02 * val
            if n_steps == 1:
                first_loss = float(dqn_loss.detach())
            if n_steps % 100 == 0 or n_steps == 1:
                peak = torch.cuda.max_memory_allocated() / 1e9 if device.type == 'cuda' else 0
                log('it%04d step %d/%d dqn=%.4f cql=%.3f rank=%.3f kl=%.4f lr=%.2e peak=%.2fGB' % (
                    it, n_steps, args.steps_per_iter, ema['dqn'], ema['cql'], ema['rank'], ema['kl'] or 0.0,
                    opt.param_groups[0]['lr'], peak))
            if n_steps >= args.steps_per_iter:
                break
            if deadline and time.time() > deadline:
                stopped = True
                break
        train_s = time.time() - t_train
        peak = torch.cuda.max_memory_allocated() / 1e9 if device.type == 'cuda' else 0
        log('it%04d gen %.1fs (%d games) train %.1fs (%d steps, %d samples) kl=%.4f peak=%.2fGB' % (
            it, gen_s, len(files), train_s, n_steps, samples, ema['kl'] or 0.0, peak))
        state['iters'] = it
        ck = {'mortal': brain.state_dict(), 'current_dqn': dqn.state_dict(), 'aux_net': aux.state_dict(),
              'optimizer': opt.state_dict(), 'scheduler': sched.state_dict(), 'steps': state['steps'],
              'iters': state['iters'], 'seed_cursor': state['seed_cursor'],
              'config': {'control': {'version': version},
                         'resnet': {'num_blocks': blocks, 'conv_channels': ch}},
              'timestamp': time.time()}
        torch.save(ck, os.path.join(run_dir, 'train_state.pth'))
        inf = {'mortal': {k: v.detach().clone() for k, v in brain.state_dict().items()},
               'current_dqn': {k: v.detach().clone() for k, v in dqn.state_dict().items()}}
        ck_path = os.path.join(run_dir, 'iter_%04d.pth' % it)
        torch.save(inf, ck_path)
        shutil.copy(ck_path, os.path.join(args.out, 'latest.pth'))
        row = {'iter': it, 'gen_s': round(gen_s, 1), 'train_s': round(train_s, 1), 'steps': n_steps,
               'dqn': ema['dqn'], 'cql': ema['cql'], 'rank': ema['rank'], 'kl': ema['kl'], 'peak_gb': peak,
               'lr': opt.param_groups[0]['lr'], 'elapsed_s': round(time.time() - t_start, 1)}
        with open(metrics_path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
        if not smoke_done:
            smoke_done = True
            ok = (first_loss is not None and math.isfinite(first_loss) and first_loss < 1.5
                  and peak < 4.5 and ema['kl'] is not None and math.isfinite(ema['kl']) and ema['kl'] < 0.8)
            log('SMOKE %s first_dqn_loss=%s kl=%s peak=%.2fGB' % (
                'PASS' if ok else 'FAIL', first_loss, ema['kl'], peak))
            if not ok:
                log('smoke test failed, abort')
                break
        if ema['kl'] is not None and ema['kl'] > args.kl_alarm:
            kl_hi += 1
        else:
            kl_hi = 0
        if kl_hi >= args.kl_alarm_patience:
            sched.peak *= 0.5
            sched.final *= 0.5
            sched.set_lr(sched._lr(sched.step_i))
            kl_hi = 0
            log('KL alarm: %d consecutive iters kl>%.2f (%.3f) -> halve lr' % (
                args.kl_alarm_patience, args.kl_alarm, ema['kl']))
        if args.eval_every and state['iters'] % args.eval_every == 0:
            ev_out = os.path.join(run_dir, 'eval_it%04d.json' % state['iters'])
            cmd = [sys.executable, '-I', os.path.join(HERE, 'eval_1v3_south.py'),
                   '--challenger', os.path.join(args.out, 'latest.pth'),
                   '--champion', os.path.join(MORTAL, 'weights', 's42-inference.pth'),
                   '--seeds', str(args.eval_seeds), '--seed-start', str(args.eval_seed_start),
                   '--out', ev_out]
            log('eval -> %s' % ev_out)
            r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
            if r.returncode == 0:
                try:
                    ev = json.load(open(ev_out, encoding='utf-8'))
                    kl_now = float(ema['kl'] or 0.0)
                    erow = {'iter': state['iters'], 'kl': kl_now,
                            'ms_pt_h3': ev['pair_jade_h3']['mean'], 'h3_ci': ev['pair_jade_h3']['ci95'],
                            'h3_p': ev['pair_jade_h3']['p'], 'ms_pt_h2': ev['pair_jade_h2']['mean'],
                            'ms_pt_s1': ev['pair_throne_s1']['mean'], 'delta_p4': ev['delta_p4'],
                            'delta_bust': ev['delta_p_bust'], 'avg_rank': ev['challenger_avg_rank'],
                            'ckpt': ck_path}
                    eval_rows.append(erow)
                    with open(os.path.join(run_dir, 'eval_rows.jsonl'), 'a', encoding='utf-8') as f:
                        f.write(json.dumps(erow, ensure_ascii=False) + '\n')
                    log('eval it%04d h3=%+.3f ci=[%+.3f,%+.3f] p=%.3f h2=%+.3f s1=%+.3f dP4=%+.4f kl=%.3f' % (
                        state['iters'], erow['ms_pt_h3'], erow['h3_ci'][0], erow['h3_ci'][1], erow['h3_p'],
                        erow['ms_pt_h2'], erow['ms_pt_s1'], erow['delta_p4'], kl_now))
                except Exception as e:
                    log('eval parse failed: %s' % e)
            else:
                log('eval failed rc=%s %s' % (r.returncode, (r.stderr or '')[-300:]))
        if deadline and time.time() > deadline:
            stopped = True
        if args.iterations and state['iters'] >= args.iterations:
            stopped = True
    ok_rows = [e for e in eval_rows if e['kl'] < args.cand_kl_max and e['delta_p4'] <= 0.0]
    ok_rows.sort(key=lambda e: -e['ms_pt_h3'])
    for i, e in enumerate(ok_rows[:2], 1):
        dst = os.path.join(args.out, 'cand%d.pth' % i)
        shutil.copy(e['ckpt'], dst)
        e['frozen_as'] = dst
        log('frozen cand%d <- it%04d h3=%+.3f kl=%.3f dP4=%+.4f' % (
            i, e['iter'], e['ms_pt_h3'], e['kl'], e['delta_p4']))
    with open(os.path.join(args.out, 'stage3_summary.json'), 'w', encoding='utf-8') as f:
        json.dump({'iters': state['iters'], 'steps': state['steps'], 'elapsed_s': round(time.time() - t_start, 1),
                   'run_dir': run_dir, 'eval_rows': eval_rows, 'candidates': ok_rows[:2],
                   'smoke_done': smoke_done, 'first_loss': first_loss}, f, ensure_ascii=False, indent=1)
    log('done steps=%d iters=%d elapsed=%.1fs' % (state['steps'], state['iters'], time.time() - t_start))


if __name__ == '__main__':
    main()
