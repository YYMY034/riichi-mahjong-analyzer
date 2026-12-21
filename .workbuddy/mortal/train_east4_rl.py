import argparse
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
from libriichi.consts import obs_shape, ACTION_SPACE


def log(msg):
    sys.stderr.write('[east4rl] %s\n' % msg)
    sys.stderr.flush()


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
    empty = glob.glob(os.path.join(out_dir, '*.json.gz'))
    for p in empty:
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


def snapshot_infer(brain, dqn, path, config):
    inf = {
        'mortal': {k: v.detach().cpu().clone() for k, v in brain.state_dict().items()},
        'current_dqn': {k: v.detach().cpu().clone() for k, v in dqn.state_dict().items()},
        'config': config,
    }
    tmp = path + '.tmp'
    torch.save(inf, tmp)
    os.replace(tmp, path)
    return path


def split_seeds(n, k):
    groups = n // 4
    rem = n % 4
    base = groups // k
    extra = groups % k
    out = []
    for w in range(k):
        cnt = (base + (1 if w < extra else 0)) * 4
        if w == k - 1:
            cnt += rem
        out.append(cnt)
    return out


def gen_games_parallel(args, brain, dqn, version, device, config, pool, seed_start, out_dir, tag):
    os.makedirs(out_dir, exist_ok=True)
    for p in glob.glob(os.path.join(out_dir, '*.json.gz')):
        os.remove(p)
    snap = snapshot_infer(brain, dqn, os.path.join(out_dir, 'learner.pth'), config)
    k = max(1, int(args.gen_procs))
    entries = []
    total_seeds = 0
    for name, share, weights in pool:
        n = int(round(args.seeds_per_iter * share))
        if n <= 0:
            continue
        if weights == '__self__':
            wp, cn = snap, 'self'
        else:
            wp, cn = weights, os.path.basename(weights)
        entries.append((name, n, wp, cn, total_seeds))
        total_seeds += n
    sizes = [split_seeds(n, k) for _, n, _, _, _ in entries]
    expected = 0
    procs = []
    t0 = time.time()
    for w in range(k):
        wtasks = []
        for (name, n, wp, cn, off), sz in zip(entries, sizes):
            cnt = sz[w]
            if cnt <= 0:
                continue
            start_off = sum(sz[:w])
            sub = os.path.join(out_dir, '%s_w%d' % (name, w))
            wtasks.append({'name': cn, 'learner': snap, 'champion': wp,
                           'seed_start': seed_start + off + start_off,
                           'seed_key': args.seed_key, 'seeds': cnt,
                           'eps': args.boltzmann_epsilon, 'temp': args.boltzmann_temp,
                           'out': sub})
            expected += cnt * 4
        if not wtasks:
            continue
        tf = os.path.join(out_dir, 'tasks_w%d.json' % w)
        with open(tf, 'w', encoding='utf-8') as f:
            json.dump(wtasks, f)
        cmd = [sys.executable, '-I', os.path.join(HERE, 'gen_worker.py'),
               '--tasks', tf, '--length', str(args.length),
               '--torch-threads', str(args.gen_torch_threads)]
        lf = open(os.path.join(out_dir, 'worker_w%d.log' % w), 'w', encoding='utf-8')
        env = dict(os.environ)
        if args.gen_rayon_threads > 0:
            env['RAYON_NUM_THREADS'] = str(args.gen_rayon_threads)
        procs.append((w, subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env), lf))
    rc_all = 0
    for w, p, lf in procs:
        rc = p.wait()
        lf.close()
        if rc != 0:
            rc_all = rc
            log('gen worker w%d failed rc=%s' % (w, rc))
    files = sorted(glob.glob(os.path.join(out_dir, '*', '*.json.gz')))
    log('gen[%s] parallel procs=%d games=%d files=%d %.1fs' % (
        tag, len(procs), expected, len(files), time.time() - t0))
    if rc_all != 0 or len(files) != expected:
        log('gen parallel incomplete rc=%s files=%d/%d, fallback serial' % (
            rc_all, len(files), expected))
        shutil.rmtree(out_dir, ignore_errors=True)
        return gen_games(args, brain, dqn, version, device, pool, seed_start, out_dir, tag)
    return files, total_seeds


def launch_gen_bg(args, brain, dqn, config, pool, seed_start, out_dir, tag):
    os.makedirs(out_dir, exist_ok=True)
    for p in glob.glob(os.path.join(out_dir, '*.json.gz')):
        os.remove(p)
    snap = snapshot_infer(brain, dqn, os.path.join(out_dir, 'learner.pth'), config)
    tasks = []
    total = 0
    expected = 0
    for name, share, weights in pool:
        n = int(round(args.seeds_per_iter * share))
        if n <= 0:
            continue
        if weights == '__self__':
            wp, cn = snap, 'self'
        else:
            wp, cn = weights, os.path.basename(weights)
        sub = os.path.join(out_dir, name)
        tasks.append({'name': cn, 'learner': snap, 'champion': wp,
                      'seed_start': seed_start + total, 'seed_key': args.seed_key,
                      'seeds': n, 'eps': args.boltzmann_epsilon, 'temp': args.boltzmann_temp,
                      'out': sub})
        total += n
        expected += n * 4
    tf = os.path.join(out_dir, 'tasks_bg.json')
    with open(tf, 'w', encoding='utf-8') as f:
        json.dump(tasks, f)
    lf = open(os.path.join(out_dir, 'bg_worker.log'), 'w', encoding='utf-8')
    cmd = [sys.executable, '-I', os.path.join(HERE, 'gen_worker.py'),
           '--tasks', tf, '--length', str(args.length),
           '--torch-threads', str(args.gen_torch_threads)]
    env = dict(os.environ)
    if args.gen_rayon_threads > 0:
        env['RAYON_NUM_THREADS'] = str(args.gen_rayon_threads)
    proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env)
    return {'proc': proc, 'lf': lf, 'out_dir': out_dir, 'expected': expected,
            'total_seeds': total, 'tag': tag, 't0': time.time(),
            'seed_start': seed_start}


def finish_gen_bg(args, brain, dqn, version, device, pool, handle):
    h = handle
    rc = h['proc'].wait()
    h['lf'].close()
    files = sorted(glob.glob(os.path.join(h['out_dir'], '*', '*.json.gz')))
    if rc == 0 and len(files) == h['expected']:
        el = time.time() - h['t0']
        log('gen[%s] bg done games=%d files=%d %.1fs' % (
            h['tag'], h['expected'], len(files), el))
        return files, h['total_seeds'], el
    log('gen bg failed rc=%s files=%d/%d, fallback serial' % (rc, len(files), h['expected']))
    shutil.rmtree(h['out_dir'], ignore_errors=True)
    t0 = time.time()
    files, used = gen_games(args, brain, dqn, version, device, pool,
                            h['seed_start'], h['out_dir'], h['tag'])
    return files, used, time.time() - t0


def _dl_worker_init(worker_id, rayon_threads=2):
    os.environ['RAYON_NUM_THREADS'] = str(rayon_threads)
    torch.set_num_threads(1)


def kyoku_rewards_for(grp_feature, final_scores, rank_by_player, player_id,
                      mode, pts, score_scale, grp_calc, reward_scale=1.0):
    f = np.asarray(grp_feature, dtype=np.float64)
    k = f.shape[0]
    if grp_calc is not None:
        grp_rew = grp_calc(player_id, f, rank_by_player)
    else:
        grp_rew = np.zeros(k, dtype=np.float64)
    score_rew = np.zeros(k, dtype=np.float64)
    if mode in ('score', 'hybrid'):
        seq = np.concatenate((f[:, 3 + player_id] * 1e4, [float(final_scores[player_id])]))
        score_rew = (seq[1:] - seq[:-1]) / 1000.0
    if mode in ('grp', 'hybrid') and grp_calc is not None:
        grp_rew = np.asarray(grp_rew, dtype=np.float64)
    out = np.zeros(k, dtype=np.float64)
    if mode == 'grp':
        out = grp_rew
    elif mode == 'score':
        out = score_rew
        out[-1] += float(pts[int(rank_by_player[player_id])])
    else:
        out = score_rew * score_scale + grp_rew
        out[-1] += float(pts[int(rank_by_player[player_id])])
    return out * float(reward_scale)


class GzSampleStream(IterableDataset):
    def __init__(self, file_list, version, mode, pts, score_scale, gamma,
                 target_mode, grp_calc, file_batch, epochs=1, shuffle=True,
                 reward_scale=1.0):
        super().__init__()
        self.file_list = list(file_list)
        self.version = version
        self.mode = mode
        self.pts = pts
        self.score_scale = score_scale
        self.gamma = gamma
        self.target_mode = target_mode
        self.grp_calc = grp_calc
        self.reward_scale = reward_scale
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
        rew = kyoku_rewards_for(feat, final_scores, rank_by_player, player_id,
                                self.mode, self.pts, self.score_scale, self.grp_calc,
                                self.reward_scale)
        cum = np.cumsum(rew[::-1])[::-1]
        scores_seq = np.concatenate((feat[:, 3:] * 1e4, [final_scores]))
        rank_seq = (-scores_seq).argsort(-1, kind='stable').argsort(-1, kind='stable')
        player_ranks = rank_seq[:, player_id]
        steps_to_done = np.zeros(n, dtype=np.int64)
        for i in reversed(range(n)):
            if not dones[i]:
                steps_to_done[i] = steps_to_done[i + 1] + int(apply_gamma[i])
        for i in range(n):
            k = int(at_kyoku[i])
            if self.target_mode == 'return':
                target = self.gamma ** int(steps_to_done[i]) * float(cum[k])
            else:
                target = self.gamma ** int(steps_to_done[i]) * float(rew[k])
            yield (
                np.asarray(obs[i], dtype=np.float32),
                int(actions[i]),
                np.asarray(masks[i], dtype=bool),
                target,
                int(player_ranks[min(k + 1, len(player_ranks) - 1)]),
            )



class GRPCalc:
    def __init__(self, weights_path, pts):
        from model import GRP
        gst = torch.load(weights_path, map_location='cpu', weights_only=True)
        self.net = GRP(**gst.get('network', {'hidden_size': 64, 'num_layers': 2}))
        self.net.load_state_dict(gst['model'])
        self.net.eval()
        self.pts = torch.tensor(pts, dtype=torch.float64)

    def __call__(self, player_id, feat, rank_by_player):
        seq = [torch.as_tensor(feat[:i + 1]) for i in range(feat.shape[0])]
        with torch.inference_mode():
            logits = self.net(seq)
            matrix = self.net.calc_matrix(logits)
        final = torch.zeros((1, 4), dtype=torch.float64)
        final[0, int(rank_by_player[player_id])] = 1.0
        prob = torch.cat((matrix[:, player_id], final))
        exp_pts = prob @ self.pts
        return (exp_pts[1:] - exp_pts[:-1]).numpy()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--weights', default=os.path.join(HERE, 'weights', 's42-inference.pth'))
    ap.add_argument('--pool', default=None)
    ap.add_argument('--seeds-per-iter', type=int, default=200)
    ap.add_argument('--iterations', type=int, default=0)
    ap.add_argument('--minutes', type=float, default=0)
    ap.add_argument('--steps-per-iter', type=int, default=900)
    ap.add_argument('--batch-size', type=int, default=256)
    ap.add_argument('--file-batch', type=int, default=8)
    ap.add_argument('--lr', type=float, default=1e-5)
    ap.add_argument('--lr-final', type=float, default=3e-6)
    ap.add_argument('--warmup', type=int, default=200)
    ap.add_argument('--max-total-steps', type=int, default=200000)
    ap.add_argument('--gamma', type=float, default=1.0)
    ap.add_argument('--pts', default='45,15,-15,-75')
    ap.add_argument('--reward-scale', type=float, default=1.0 / 15.0)
    ap.add_argument('--reward-mode', choices=('grp', 'score', 'hybrid'), default='score')
    ap.add_argument('--score-scale', type=float, default=1.0)
    ap.add_argument('--target-mode', choices=('delta', 'return'), default='delta')
    ap.add_argument('--grp-weights', default='')
    ap.add_argument('--cql-weight', type=float, default=3.0)
    ap.add_argument('--rank-ce-weight', type=float, default=0.2)
    ap.add_argument('--kl-weight', type=float, default=0.3)
    ap.add_argument('--kl-frac', type=float, default=0.25)
    ap.add_argument('--kl-temp', type=float, default=1.0)
    ap.add_argument('--max-grad-norm', type=float, default=0.5)
    ap.add_argument('--weight-decay', type=float, default=0.01)
    ap.add_argument('--amp', default='bf16', choices=('bf16', 'fp16', 'off'))
    ap.add_argument('--devices', default='cuda')
    ap.add_argument('--length', type=int, default=4)
    ap.add_argument('--blocks', type=int, default=40)
    ap.add_argument('--channels', type=int, default=192)
    ap.add_argument('--boltzmann-epsilon', type=float, default=0.005)
    ap.add_argument('--boltzmann-temp', type=float, default=0.05)
    ap.add_argument('--seed-key', type=int, default=0x5A17)
    ap.add_argument('--seed-start', type=int, default=10000)
    ap.add_argument('--out', default=os.path.join(HERE, 'checkpoints', 'east4_rl'))
    ap.add_argument('--resume', default='')
    ap.add_argument('--num-workers', type=int, default=8)
    ap.add_argument('--rayon-threads', type=int, default=0)
    ap.add_argument('--gen-procs', type=int, default=1)
    ap.add_argument('--gen-torch-threads', type=int, default=1)
    ap.add_argument('--gen-rayon-threads', type=int, default=8)
    ap.add_argument('--overlap-gen', action='store_true')
    ap.add_argument('--save-every', type=int, default=400)
    ap.add_argument('--eval-every', type=int, default=0)
    ap.add_argument('--eval-games', type=int, default=400)
    args = ap.parse_args()

    device = torch.device(args.devices)
    torch.backends.cudnn.benchmark = True
    os.makedirs(args.out, exist_ok=True)
    pts = [float(x) for x in args.pts.split(',')]
    assert len(pts) == 4

    st, version, blocks, ch = load_state(args.weights, device)
    blocks = args.blocks or blocks
    ch = args.channels or ch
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

    decay, no_decay = [], []
    for model in (brain, dqn, aux):
        for mod_name, mod in model.named_modules():
            for name, p in mod.named_parameters(prefix=mod_name, recurse=False):
                if isinstance(mod, (nn.Linear, nn.Conv1d)) and name.endswith('weight'):
                    decay.append(p)
                else:
                    no_decay.append(p)
    opt = optim.AdamW([{'params': decay, 'weight_decay': args.weight_decay},
                       {'params': no_decay}], lr=1e-5, betas=(0.9, 0.999), eps=1e-8)
    sched = CosineWarmup(opt, args.warmup, args.max_total_steps, args.lr, args.lr_final)
    scaler = GradScaler('cuda', enabled=(args.amp == 'fp16'))
    use_bf16 = args.amp == 'bf16'

    grp_calc = None
    if args.reward_mode in ('grp', 'hybrid'):
        if not args.grp_weights or not os.path.exists(args.grp_weights):
            raise SystemExit('reward-mode %s needs --grp-weights' % args.reward_mode)
        grp_calc = GRPCalc(args.grp_weights, pts)

    state = {'mortal': brain.state_dict(), 'current_dqn': dqn.state_dict(),
             'aux_net': aux.state_dict(), 'optimizer': opt.state_dict(),
             'scheduler': sched.state_dict(), 'steps': 0, 'iters': 0,
             'seed_cursor': args.seed_start, 'best': None,
             'config': {'control': {'version': version},
                        'resnet': {'num_blocks': blocks, 'conv_channels': ch},
                        'env': {'pts': pts, 'gamma': args.gamma}}}
    if args.resume and os.path.exists(args.resume):
        rs = torch.load(args.resume, map_location=device, weights_only=False)
        brain.load_state_dict(rs['mortal'])
        dqn.load_state_dict(rs['current_dqn'])
        aux.load_state_dict(rs['aux_net'])
        opt.load_state_dict(rs['optimizer'])
        sched.load_state_dict(rs['scheduler'])
        state.update({k: rs.get(k, state[k]) for k in
                      ('steps', 'iters', 'seed_cursor', 'best', 'config')})
        log('resumed from %s steps=%d iters=%d cursor=%d' % (
            args.resume, state['steps'], state['iters'], state['seed_cursor']))

    pool_arg = args.pool or 'self=0.25,s42=0.5'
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
    log('reward mode=%s pts=%s score_scale=%.3f reward_scale=%.5f target=%s gamma=%.2f '
        'cql=%.2f kl=%.2f*frac%.2f rank_ce=%.2f lr=%g->%g'
        % (args.reward_mode, pts, args.score_scale, args.reward_scale,
           args.target_mode, args.gamma, args.cql_weight, args.kl_weight,
           args.kl_frac, args.rank_ce_weight, args.lr, args.lr_final))

    run_dir = os.path.join(args.out, 'iter_%s' % time.strftime('%Y%m%d_%H%M%S'))
    os.makedirs(run_dir, exist_ok=True)
    with open(os.path.join(run_dir, 'args.json'), 'w', encoding='utf-8') as f:
        json.dump(vars(args), f, ensure_ascii=False, indent=1)

    t_start = time.time()
    deadline = t_start + args.minutes * 60 if args.minutes > 0 else None
    ema = {'dqn': None, 'cql': None, 'rank': None, 'kl': None}
    games_total = 0
    stopped = False
    pending = None
    while not stopped:
        it = state['iters'] + 1
        gen_dir = os.path.join(run_dir, 'gen', 'it%04d' % it)
        t0 = time.time()
        if pending is not None:
            files, used_seeds, gen_s = pending
            pending = None
            log('gen[%s] from bg (%d games, %.1fs)' % ('it%04d' % it, len(files), gen_s))
        elif args.gen_procs > 1:
            files, used_seeds = gen_games_parallel(args, brain, dqn, version, device,
                                                   state['config'], pool,
                                                   state['seed_cursor'], gen_dir, 'it%04d' % it)
            gen_s = time.time() - t0
        else:
            files, used_seeds = gen_games(args, brain, dqn, version, device, pool,
                                          state['seed_cursor'], gen_dir, 'it%04d' % it)
            gen_s = time.time() - t0
        state['seed_cursor'] += used_seeds
        games_total = int(state['steps'] / max(1, args.steps_per_iter)) * 0
        if not files:
            log('no games generated, abort')
            break
        bg = None
        if args.overlap_gen:
            next_dir = os.path.join(run_dir, 'gen', 'it%04d' % (it + 1))
            bg = launch_gen_bg(args, brain, dqn, state['config'], pool,
                               state['seed_cursor'], next_dir, 'it%04d' % (it + 1))
            log('gen[it%04d] bg launched (overlap with train)' % (it + 1))
        stream = GzSampleStream(files, version, args.reward_mode, pts,
                                args.score_scale, args.gamma, args.target_mode,
                                grp_calc, args.file_batch,
                                reward_scale=args.reward_scale)
        dl_kw = {}
        if args.num_workers > 0:
            dl_kw['prefetch_factor'] = 2
            if args.rayon_threads > 0:
                dl_kw['worker_init_fn'] = partial(_dl_worker_init,
                                                  rayon_threads=args.rayon_threads)
        loader = DataLoader(stream, batch_size=args.batch_size, drop_last=True,
                            num_workers=max(0, args.num_workers),
                            pin_memory=True, persistent_workers=False,
                            **dl_kw)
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
                clip_grad_norm_(list(brain.parameters()) + list(dqn.parameters())
                                + list(aux.parameters()), args.max_grad_norm)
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
        log('it%04d gen %.1fs (%d games, %.2f games/s) train %.1fs (%d steps, %d samples, %.1f samples/s)'
            % (it, gen_s, len(files), len(files) / max(1e-6, gen_s), train_s,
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
        if args.eval_every and state['iters'] % args.eval_every == 0:
            ev_out = os.path.join(run_dir, 'eval_it%04d.json' % state['iters'])
            cmd = [sys.executable, '-I', os.path.join(HERE, 'eval_east4_arena.py'),
                   '--challenger', os.path.join(args.out, 'latest.pth'),
                   '--champion', os.path.join(HERE, 'weights', 's42-inference.pth'),
                   '--seeds', str(max(1, args.eval_games // 4)),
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
        if bg is not None:
            if stopped:
                try:
                    bg['proc'].terminate()
                except Exception:
                    pass
                try:
                    bg['lf'].close()
                except Exception:
                    pass
            else:
                pending = finish_gen_bg(args, brain, dqn, version, device, pool, bg)
    log('done steps=%d iters=%d elapsed=%.1fs peak=%.2fGB' % (
        state['steps'], state['iters'], time.time() - t_start,
        torch.cuda.max_memory_allocated() / 1e9 if device.type == 'cuda' else 0))


if __name__ == '__main__':
    main()
