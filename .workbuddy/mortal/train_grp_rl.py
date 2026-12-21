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
sys.path.insert(0, os.path.join(HERE, 'lab', 'arena'))
sys.path.insert(0, os.path.join(HERE, 'vendored'))
sys.path.insert(0, HERE)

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
from grp_net import load_grp, build_features


def log(msg):
    sys.stderr.write('[grprl] %s\n' % msg)
    sys.stderr.flush()


def set_below_normal():
    try:
        ctypes.windll.kernel32.SetPriorityClass(
            ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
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
        return {'step_i': self.step_i, 'warmup': self.warmup,
                'total': self.total, 'peak': self.peak, 'final': self.final}

    def load_state_dict(self, st):
        self.step_i = int(st.get('step_i', 0))
        self.warmup = int(st.get('warmup', self.warmup))
        self.total = int(st.get('total', self.total))
        self.peak = float(st.get('peak', self.peak))
        self.final = float(st.get('final', self.final))
        self.set_lr(self._lr(self.step_i))


def build_model(version, blocks, channels):
    return Brain(version=version, num_blocks=blocks, conv_channels=channels), DQN(version=version)


def load_state(path, device):
    st = torch.load(path, map_location='cpu', weights_only=True)
    cfg = st.get('config') or {}
    ctl = cfg.get('control') or {}
    rs = cfg.get('resnet') or {}
    ver = int(ctl.get('version', 4))
    blocks = int(rs.get('num_blocks', 40))
    ch = int(rs.get('conv_channels', 192))
    return st, ver, blocks, ch


def make_engine(brain, dqn, version, device, name, eps=0.0, temp=0.05, amp=True):
    return MortalEngine(brain, dqn, is_oracle=False, version=version, device=device,
                        enable_amp=amp, enable_quick_eval=True,
                        enable_rule_based_agari_guard=True, name=name,
                        boltzmann_epsilon=eps, boltzmann_temp=temp, top_p=1.0)


def gen_games(args, learner_brain, learner_dqn, version, device, pool, seed_start, out_dir, tag):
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
            st, cver, cblocks, cch = load_state(weights, device)
            champ_brain, champ_dqn = build_model(cver, cblocks, cch)
            champ_brain.load_state_dict(st['mortal'])
            champ_dqn.load_state_dict(st['current_dqn'])
            champ_name = os.path.basename(weights)
        champ = make_engine(champ_brain, champ_dqn, version, device, champ_name)
        sub = os.path.join(out_dir, name)
        os.makedirs(sub, exist_ok=True)
        for p in glob.glob(os.path.join(sub, '*.json.gz')):
            os.remove(p)
        t0 = time.time()
        env = OneVsThree(disable_progress_bar=True, log_dir=sub, length=args.length)
        rankings = env.py_vs_py(challenger=chal, champion=champ,
                                seed_start=(seed_start + total_seeds, args.seed_key),
                                seed_count=n)
        total_seeds += n
        log('gen %-8s seeds=%d games=%d %.1fs %s' % (
            name, n, n * 4, time.time() - t0, list(rankings)))
        del champ, champ_brain, champ_dqn
        torch.cuda.empty_cache()
    files = sorted(glob.glob(os.path.join(out_dir, '*', '*.json.gz')))
    log('gen[%s] games=%d files=%d' % (tag, total_seeds * 4, len(files)))
    return files, total_seeds


class DenseGRPCalc:
    def __init__(self, weights_path, u):
        self.net = load_grp(weights_path, 'cpu')
        self.u = np.asarray(u, dtype=np.float64)

    def __call__(self, player_id, feat, rank_by_player):
        X = build_features(np.asarray(feat, dtype=np.float64), int(player_id))
        with torch.inference_mode():
            logits = self.net(torch.from_numpy(X))
            prob = logits.softmax(-1).numpy().astype(np.float64)
        phi = prob @ self.u
        terminal = float(self.u[int(rank_by_player[int(player_id)])])
        seq = np.concatenate((phi, [terminal]))
        return seq[1:] - seq[:-1]


class GzSampleStream(IterableDataset):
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
        info = torch.utils.data.get_worker_info()
        for _ in range(self.epochs):
            files = list(self.file_list)
            if self.shuffle:
                random.shuffle(files)
            if info is not None:
                files = files[info.id::info.num_workers]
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
        rew = np.asarray(self.grp_calc(player_id, feat, rank_by_player), dtype=np.float64)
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
            yield (
                np.asarray(obs[i], dtype=np.float32),
                int(actions[i]),
                np.asarray(masks[i], dtype=bool),
                target,
                int(player_ranks[min(k + 1, len(player_ranks) - 1)]),
            )


def _dl_worker_init(worker_id, rayon_threads=2):
    os.environ['RAYON_NUM_THREADS'] = str(rayon_threads)
    torch.set_num_threads(1)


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
    ap.add_argument('--mode', default='tonpuu', choices=('tonpuu', 'hanchan'))
    ap.add_argument('--weights', default=os.path.join(HERE, 'weights', 's42-inference.pth'))
    ap.add_argument('--grp-weights', default=os.path.join(HERE, 'checkpoints', 'grp', 'grp_best.pth'))
    ap.add_argument('--u', default='3.0,1.0,-1.0,-5.0')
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
    ap.add_argument('--devices', default='cuda')
    ap.add_argument('--blocks', type=int, default=40)
    ap.add_argument('--channels', type=int, default=192)
    ap.add_argument('--freeze-blocks', type=int, default=26)
    ap.add_argument('--boltzmann-epsilon', type=float, default=0.005)
    ap.add_argument('--boltzmann-temp', type=float, default=0.05)
    ap.add_argument('--seed-key', type=int, default=0x5A17)
    ap.add_argument('--seed-start', type=int, default=20000)
    ap.add_argument('--out', default=os.path.join(HERE, 'checkpoints', 'grp_rl'))
    ap.add_argument('--resume', default='')
    ap.add_argument('--num-workers', type=int, default=8)
    ap.add_argument('--rayon-threads', type=int, default=0)
    ap.add_argument('--eval-every', type=int, default=4)
    ap.add_argument('--eval-games', type=int, default=1000)
    ap.add_argument('--minutes', type=float, default=360)
    ap.add_argument('--iterations', type=int, default=0)
    args = ap.parse_args()
    args.length = 4 if args.mode == 'tonpuu' else 8

    set_below_normal()
    device = torch.device(args.devices)
    torch.backends.cudnn.benchmark = True
    os.makedirs(args.out, exist_ok=True)
    u = [float(x) for x in args.u.split(',')]
    assert len(u) == 4

    st, version, blocks, ch = load_state(args.weights, device)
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

    grp_calc = DenseGRPCalc(args.grp_weights, u)
    log('grp=%s u=%s' % (os.path.basename(args.grp_weights), u))

    state = {'mortal': brain.state_dict(), 'current_dqn': dqn.state_dict(),
             'aux_net': aux.state_dict(), 'optimizer': opt.state_dict(),
             'scheduler': sched.state_dict(), 'steps': 0, 'iters': 0,
             'seed_cursor': args.seed_start, 'best': None,
             'config': {'control': {'version': version},
                        'resnet': {'num_blocks': blocks, 'conv_channels': ch},
                        'env': {'u': u, 'gamma': args.gamma}}}
    if args.resume and os.path.exists(args.resume):
        rs = torch.load(args.resume, map_location=device, weights_only=False)
        brain.load_state_dict(rs['mortal'])
        dqn.load_state_dict(rs['current_dqn'])
        aux.load_state_dict(rs['aux_net'])
        freeze_encoder_blocks(brain, args.freeze_blocks)
        opt.load_state_dict(rs['optimizer'])
        sched.load_state_dict(rs['scheduler'])
        state.update({k: rs.get(k, state[k]) for k in
                      ('steps', 'iters', 'seed_cursor', 'best', 'config')})
        log('resumed from %s steps=%d iters=%d cursor=%d' % (
            args.resume, state['steps'], state['iters'], state['seed_cursor']))

    pool_arg = args.pool
    pool = []
    for item in pool_arg.split(','):
        item = item.strip()
        if not item:
            continue
        if '=' in item:
            nm, rest = item.split('=', 1)
            share = float(rest)
        else:
            nm, share = item, 1.0
        if nm == 'self':
            pool.append(('self', share, '__self__'))
        elif nm == 's42':
            pool.append(('s42', share, os.path.join(HERE, 'weights', 's42-inference.pth')))
        elif nm == '582500':
            pool.append(('582500', share, os.path.join(HERE, 'weights', 'mortal_582500.pth')))
        elif nm == '298k':
            pool.append(('298k', share, os.path.join(HERE, 'mortal_298k.pth')))
        else:
            pool.append((nm, share, os.path.abspath(nm)))
    tot = sum(p[1] for p in pool)
    pool = [(n, s / tot, w) for n, s, w in pool]
    log('pool %s' % [(n, round(s, 3)) for n, s, _ in pool])
    log('mode=%s length=%d u=%s pool=%s kl=%.2f*frac%.2f lr=%g->%g freeze=%d' % (
        args.mode, args.length, u, args.pool, args.kl_weight, args.kl_frac,
        args.lr, args.lr_final, args.freeze_blocks))

    run_dir = os.path.join(args.out, 'iter_%s' % time.strftime('%Y%m%d_%H%M%S'))
    os.makedirs(run_dir, exist_ok=True)
    with open(os.path.join(run_dir, 'args.json'), 'w', encoding='utf-8') as f:
        json.dump(vars(args), f, ensure_ascii=False, indent=1)

    t_start = time.time()
    deadline = t_start + args.minutes * 60 if args.minutes > 0 else None
    ema = {'dqn': None, 'cql': None, 'rank': None, 'kl': None}
    stopped = False
    kl_hi = 0
    smoke_done = False
    first_loss = None
    while not stopped:
        it = state['iters'] + 1
        gen_dir = os.path.join(run_dir, 'gen', 'it%04d' % it)
        t0 = time.time()
        files, used_seeds = gen_games(args, brain, dqn, version, device, pool,
                                      state['seed_cursor'], gen_dir, 'it%04d' % it)
        state['seed_cursor'] += used_seeds
        gen_s = time.time() - t0
        if not files:
            log('no games generated, abort')
            break
        stream = GzSampleStream(files, version, grp_calc, args.gamma, args.file_batch)
        dl_kw = {}
        if args.num_workers > 0:
            dl_kw['prefetch_factor'] = 2
            if args.rayon_threads > 0:
                dl_kw['worker_init_fn'] = partial(_dl_worker_init,
                                                  rayon_threads=args.rayon_threads)
        loader = DataLoader(stream, batch_size=args.batch_size, drop_last=True,
                            num_workers=max(0, args.num_workers),
                            pin_memory=True, persistent_workers=False, **dl_kw)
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
                    float(target.mean()), float(target.std()),
                    float(target.min()), float(target.max())))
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
                        + args.rank_ce_weight * rank_loss
                        + args.kl_weight * kl_loss)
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
            if n_steps % 50 == 0 or n_steps == 1:
                peak = torch.cuda.max_memory_allocated() / 1e9 if device.type == 'cuda' else 0
                log('it%04d step %d/%d loss dqn=%.4f cql=%.3f rank=%.3f kl=%.4f '
                    'lr=%.2e peak=%.2fGB' % (
                        it, n_steps, args.steps_per_iter, ema['dqn'], ema['cql'],
                        ema['rank'], ema['kl'] or 0.0,
                        opt.param_groups[0]['lr'], peak))
            if n_steps >= args.steps_per_iter:
                break
            if deadline and time.time() > deadline:
                stopped = True
                break
        train_s = time.time() - t_train
        log('it%04d gen %.1fs (%d games, %.2f games/s) train %.1fs (%d steps, %d samples, %.1f samples/s)' % (
            it, gen_s, len(files), len(files) / max(1e-6, gen_s), train_s,
            n_steps, samples, samples / max(1e-6, train_s)))
        state['iters'] = it
        ck = {'mortal': brain.state_dict(), 'current_dqn': dqn.state_dict(),
              'aux_net': aux.state_dict(), 'optimizer': opt.state_dict(),
              'scheduler': sched.state_dict(), 'steps': state['steps'],
              'iters': state['iters'], 'seed_cursor': state['seed_cursor'],
              'best': state['best'], 'config': state['config'],
              'timestamp': time.time()}
        torch.save(ck, os.path.join(run_dir, 'train_state.pth'))
        inf = {'mortal': {k: v.detach().clone() for k, v in brain.state_dict().items()},
               'current_dqn': {k: v.detach().clone() for k, v in dqn.state_dict().items()}}
        torch.save(inf, os.path.join(run_dir, 'iter_%04d.pth' % it))
        shutil.copy(os.path.join(run_dir, 'iter_%04d.pth' % it),
                    os.path.join(args.out, 'latest.pth'))
        if not smoke_done:
            smoke_done = True
            peak = torch.cuda.max_memory_allocated() / 1e9 if device.type == 'cuda' else 0
            ok = (first_loss is not None and math.isfinite(first_loss)
                  and first_loss < 1.5 and peak < 4.0
                  and all(math.isfinite(v) for v in ema.values() if v is not None))
            log('SMOKE %s first_dqn_loss=%s peak=%.2fGB' % (
                'PASS' if ok else 'FAIL', first_loss, peak))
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
            log('KL 报警：连续 %d 轮 KL>%.2f（当前 %.3f）⇒ lr 减半为 %.2e' % (
                args.kl_alarm_patience, args.kl_alarm, ema['kl'],
                opt.param_groups[0]['lr']))
        if args.eval_every and state['iters'] % args.eval_every == 0:
            ev_out = os.path.join(run_dir, 'eval_it%04d.json' % state['iters'])
            cmd = [sys.executable, '-I', os.path.join(HERE, 'eval_east4_arena.py'),
                   '--challenger', os.path.join(args.out, 'latest.pth'),
                   '--champion', os.path.join(HERE, 'weights', 's42-inference.pth'),
                   '--seeds', str(max(1, args.eval_games // 4)),
                   '--length', str(args.length),
                   '--seed-start', str(30000 + state['iters'] * 1000),
                   '--out', ev_out]
            log('eval -> %s' % ev_out)
            r = subprocess.run(cmd, capture_output=True, text=True,
                               encoding='utf-8', errors='replace')
            if r.returncode == 0:
                try:
                    ev = json.load(open(ev_out, encoding='utf-8'))
                    log('eval it%04d pt=%+.3f ci=[%+.3f,%+.3f] p=%.3f '
                        'rank=%.3f fourth=%.3f e4_3to4=%.3f' % (
                            state['iters'], ev['pair_diff_pt'],
                            ev['pair_diff_ci95'][0], ev['pair_diff_ci95'][1],
                            ev['pair_diff_p'], ev['challenger_avg_rank'],
                            ev['challenger_rank_rates'][3],
                            ev['e4_3rd_to_4th_rate']))
                    score = ev['pair_diff_pt'] - 20.0 * max(0.0, ev['challenger_rank_rates'][3] - 0.25)
                    if state['best'] is None or score > state['best'].get('score', -1e9):
                        state['best'] = {'score': score, 'iters': state['iters'],
                                         'pair_diff_pt': ev['pair_diff_pt'],
                                         'p': ev['pair_diff_p']}
                        shutil.copy(os.path.join(args.out, 'latest.pth'),
                                    os.path.join(args.out, 'best.pth'))
                        log('new best @it%04d score=%.3f' % (state['iters'], score))
                except Exception as e:
                    log('eval parse failed: %s' % e)
            else:
                log('eval failed rc=%s %s' % (r.returncode, (r.stderr or '')[-300:]))
        if deadline and time.time() > deadline:
            stopped = True
        if args.iterations and state['iters'] >= args.iterations:
            stopped = True
    log('done steps=%d iters=%d elapsed=%.1fs peak=%.2fGB' % (
        state['steps'], state['iters'], time.time() - t_start,
        torch.cuda.max_memory_allocated() / 1e9 if device.type == 'cuda' else 0))


if __name__ == '__main__':
    main()
