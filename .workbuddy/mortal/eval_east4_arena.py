import argparse
import glob
import gzip
import json
import math
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, 'lab', 'arena'))
sys.path.insert(0, os.path.join(HERE, 'vendored'))

import torch

from model import Brain, DQN
from engine import MortalEngine
from libriichi.arena import OneVsThree

PTS_KINGDOM = [6.0, 4.0, 2.0, 0.0]
PTS_FENGMIN = [90.0, 45.0, 0.0, -135.0]
SPLIT_SEAT = {'a': 0, 'b': 1, 'c': 2, 'd': 3}


def log(msg):
    sys.stderr.write('[eval] %s\n' % msg)
    sys.stderr.flush()


def load_engine(path, device, name, graph=False):
    if graph:
        from ensemble_engine import EnsembleMortalEngine
        _eng = EnsembleMortalEngine([(os.path.abspath(path), 1.0)],
                                    mode='center', device=device, version=4,
                                    enable_amp=True, enable_quick_eval=True,
                                    enable_rule_based_agari_guard=True,
                                    name=name)
        _eng._amp_dtype = torch.float16
        return _eng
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


def rank_of(scores):
    order = sorted(range(4), key=lambda i: (-scores[i], i))
    out = [0] * 4
    for pos, seat in enumerate(order):
        out[seat] = pos + 1
    return out


def read_game(path):
    evs = []
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                evs.append(json.loads(line))
    kyokus = []
    cur = None
    for e in evs:
        t = e.get('type')
        if t == 'start_kyoku':
            if cur is not None:
                kyokus.append(cur)
            cur = {'bakaze': e.get('bakaze'), 'kyoku': int(e.get('kyoku') or 1),
                   'honba': int(e.get('honba') or 0),
                   'start_scores': [int(x) for x in (e.get('scores') or [25000] * 4)],
                   'deltas': [0] * 4, 'riichi': [0] * 4, 'fuuro': [0] * 4,
                   'hora': [], 'ryukyoku': False}
        elif t == 'hora' and cur is not None:
            d = e.get('deltas')
            if d:
                cur['deltas'] = [a + b for a, b in zip(cur['deltas'], d)]
            cur['hora'].append({'actor': e.get('actor'), 'target': e.get('target')})
        elif t == 'ryukyoku' and cur is not None:
            d = e.get('deltas')
            if d:
                cur['deltas'] = [a + b for a, b in zip(cur['deltas'], d)]
            cur['ryukyoku'] = True
        elif t == 'reach' and cur is not None:
            a = e.get('actor')
            if a is not None:
                cur['riichi'][a] += 1
        elif t in ('pon', 'chi', 'daiminkan', 'ankan', 'kakan') and cur is not None:
            a = e.get('actor')
            if a is not None:
                cur['fuuro'][a] += 1
    if cur is not None:
        kyokus.append(cur)
    for k in kyokus:
        k['end_scores'] = [a + b for a, b in zip(k['start_scores'], k['deltas'])]
        k['rank_start'] = rank_of(k['start_scores'])
        k['rank_end'] = rank_of(k['end_scores'])
    final = kyokus[-1]['end_scores'] if kyokus else [0] * 4
    return {'kyokus': kyokus, 'final_scores': final, 'rank': rank_of(final)}


def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def stdev(xs):
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def normal_p(z):
    return 2.0 * (1.0 - 0.5 * (1.0 + math.erf(abs(z) / math.sqrt(2.0))))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--challenger', required=True)
    ap.add_argument('--champion', default=os.path.join(HERE, 'weights', 's42-inference.pth'))
    ap.add_argument('--seeds', type=int, default=100)
    ap.add_argument('--length', type=int, default=4)
    ap.add_argument('--seed-start', type=int, default=20000)
    ap.add_argument('--seed-key', type=int, default=0xC0FFEE)
    ap.add_argument('--device', default='cuda')
    ap.add_argument('--log-dir', default='')
    ap.add_argument('--out', default='')
    ap.add_argument('--keep-logs', action='store_true')
    ap.add_argument('--stage-fix', action='store_true')
    ap.add_argument('--e4-s4-fix', action='store_true')
    ap.add_argument('--all-es-fix', action='store_true')
    ap.add_argument('--e4-s4-condfix', action='store_true')
    ap.add_argument('--graph', action='store_true')
    args = ap.parse_args()

    device = torch.device(args.device if torch.cuda.is_available() else 'cpu')
    tag = time.strftime('%Y%m%d_%H%M%S')
    log_dir = args.log_dir or os.path.join(HERE, 'eval', 'logs_%s' % tag)
    if os.path.isdir(log_dir):
        shutil.rmtree(log_dir)
    os.makedirs(log_dir, exist_ok=True)
    chal = load_engine(args.challenger, device, 'trainee', graph=args.graph)
    champ = load_engine(args.champion, device, 'champion', graph=args.graph)
    if args.stage_fix:
        import numpy as _np
        _orig = chal._react_batch

        def _fix_obs(obs_list):
            out = []
            for o in obs_list:
                a = _np.array(o, dtype=_np.float32, copy=True)
                if a[25, 27] > 0.5:
                    k = int(a[19:23, 0].argmax())
                    a[27, :] = (4.0 + k) / 7.0
                out.append(a)
            return out

        def _patched(obs, masks, invisible_obs):
            return _orig(_fix_obs(obs), masks, invisible_obs)
        chal._react_batch = _patched
    if args.e4_s4_fix:
        import numpy as _np2
        _orig2 = chal._react_batch

        def _fix_e4(obs_list):
            out = []
            for o in obs_list:
                a = _np2.array(o, dtype=_np2.float32, copy=True)
                if a[25, 27] > 0.5 and int(a[19:23, 0].argmax()) == 3:
                    a[25, 27] = 0.0
                    a[25, 28] = 1.0
                    a[27, :] = 1.0
                out.append(a)
            return out

        def _patched2(obs, masks, invisible_obs):
            return _orig2(_fix_e4(obs), masks, invisible_obs)
        chal._react_batch = _patched2
    if args.all_es_fix:
        import numpy as _np3
        _orig3 = chal._react_batch

        def _fix_all(obs_list):
            out = []
            for o in obs_list:
                a = _np3.array(o, dtype=_np3.float32, copy=True)
                if a[25, 27] > 0.5:
                    k = int(a[19:23, 0].argmax())
                    a[25, 27] = 0.0
                    a[25, 28] = 1.0
                    a[27, :] = (4.0 + k) / 7.0
                out.append(a)
            return out

        def _patched3(obs, masks, invisible_obs):
            return _orig3(_fix_all(obs), masks, invisible_obs)
        chal._react_batch = _patched3
    if args.e4_s4_condfix:
        import numpy as _np4
        _orig4 = chal._react_batch

        def _fix_e4cond(obs_list):
            out = []
            for o in obs_list:
                a = _np4.array(o, dtype=_np4.float32, copy=True)
                if a[25, 27] > 0.5 and int(a[19:23, 0].argmax()) == 3:
                    e_cnt = float(a[0:4, 27].sum())
                    s_cnt = float(a[0:4, 28].sum())
                    if e_cnt < 2 and s_cnt < 2:
                        a[25, 27] = 0.0
                        a[25, 28] = 1.0
                        a[27, :] = 1.0
                out.append(a)
            return out

        def _patched4(obs, masks, invisible_obs):
            return _orig4(_fix_e4cond(obs), masks, invisible_obs)
        chal._react_batch = _patched4
    env = OneVsThree(disable_progress_bar=True, log_dir=log_dir, length=args.length)
    t0 = time.time()
    rankings = env.py_vs_py(challenger=chal, champion=champ,
                            seed_start=(args.seed_start, args.seed_key),
                            seed_count=args.seeds)
    elapsed = time.time() - t0
    log('games=%d %.1fs %.2f games/s' % (args.seeds * 4, elapsed,
                                        args.seeds * 4 / max(1e-6, elapsed)))

    files = sorted(glob.glob(os.path.join(log_dir, '*.json.gz')))
    chal_pt, champ_pt, chal_fm, champ_fm = [], [], [], []
    per_seed = {}
    rc = [0, 0, 0, 0]
    rh = [0, 0, 0, 0]
    agari = dealin = riichi = fuuro = kyoku_n = 0
    e4_hist = {}
    e4_third = e4_third_lost = e4_fourth = e4_fourth_escape = 0
    e4_net = []
    for p in files:
        base = os.path.basename(p).split('.')[0]
        parts = base.split('_')
        if len(parts) < 3:
            continue
        seed, split = parts[0], parts[-1]
        cseat = SPLIT_SEAT.get(split)
        if cseat is None:
            continue
        g = read_game(p)
        if not g['kyokus']:
            continue
        fr = g['rank']
        rc[fr[cseat] - 1] += 1
        for s in range(4):
            if s != cseat:
                rh[fr[s] - 1] += 1
        pc = PTS_KINGDOM[fr[cseat] - 1]
        ph = mean([PTS_KINGDOM[fr[s] - 1] for s in range(4) if s != cseat])
        chal_pt.append(pc)
        champ_pt.append(ph)
        chal_fm.append(PTS_FENGMIN[fr[cseat] - 1])
        champ_fm.append(mean([PTS_FENGMIN[fr[s] - 1] for s in range(4) if s != cseat]))
        per_seed.setdefault(seed, []).append(pc - ph)
        for k in g['kyokus']:
            kyoku_n += 1
            riichi += k['riichi'][cseat]
            fuuro += k['fuuro'][cseat]
            for h in k['hora']:
                if h['actor'] == cseat:
                    agari += 1
                if h['target'] == cseat and h['actor'] != cseat:
                    dealin += 1
        e4 = [k for k in g['kyokus'] if k['bakaze'] == 'E' and k['kyoku'] >= 4]
        if e4:
            r_in = e4[0]['rank_start'][cseat]
            r_out = fr[cseat]
            e4_hist[str(r_in)] = e4_hist.get(str(r_in), 0) + 1
            if r_in == 3:
                e4_third += 1
                if r_out == 4:
                    e4_third_lost += 1
            if r_in == 4:
                e4_fourth += 1
                if r_out < 4:
                    e4_fourth_escape += 1
            e4_net.append(e4[0]['end_scores'][cseat] - e4[0]['start_scores'][cseat])

    diffs = [mean(v) for v in per_seed.values()]
    n = len(diffs)
    md = mean(diffs)
    sd = stdev(diffs)
    se = sd / math.sqrt(n) if n else 0.0
    z = md / se if se > 0 else 0.0
    ci = (md - 1.96 * se, md + 1.96 * se) if se > 0 else (md, md)
    res = {
        'challenger': os.path.abspath(args.challenger),
        'champion': os.path.abspath(args.champion),
        'seeds': args.seeds,
        'games': len(files),
        'length': args.length,
        'elapsed_s': round(elapsed, 1),
        'games_per_s': round(args.seeds * 4 / max(1e-6, elapsed), 2),
        'arena_rankings': list(map(int, rankings)),
        'challenger_rank_dist': rc,
        'champion_rank_dist': rh,
        'challenger_avg_rank': sum((i + 1) * c for i, c in enumerate(rc)) / max(1, sum(rc)),
        'champion_avg_rank': sum((i + 1) * c for i, c in enumerate(rh)) / max(1, sum(rh)),
        'challenger_rank_rates': [c / max(1, sum(rc)) for c in rc],
        'champion_rank_rates': [c / max(1, sum(rh)) for c in rh],
        'fourth_avoid_rate': 1.0 - rc[3] / max(1, sum(rc)),
        'challenger_avg_pt_kingdom': mean(chal_pt),
        'champion_avg_pt_kingdom': mean(champ_pt),
        'challenger_avg_pt_fengmin': mean(chal_fm),
        'champion_avg_pt_fengmin': mean(champ_fm),
        'pair_diff_pt': md,
        'pair_diff_ci95': [ci[0], ci[1]],
        'pair_diff_z': z,
        'pair_diff_p': normal_p(z),
        'per_seed_diff': diffs,
        'kyoku': kyoku_n,
        'agari_rate': agari / max(1, kyoku_n),
        'houjuu_rate': dealin / max(1, kyoku_n),
        'riichi_rate': riichi / max(1, kyoku_n),
        'fuuro_rate': fuuro / max(1, kyoku_n),
        'e4_games': sum(e4_hist.values()),
        'e4_enter_rank_hist': dict(sorted(e4_hist.items())),
        'e4_entered_3rd': e4_third,
        'e4_3rd_to_4th': e4_third_lost,
        'e4_3rd_to_4th_rate': e4_third_lost / max(1, e4_third),
        'e4_entered_4th': e4_fourth,
        'e4_fourth_escape': e4_fourth_escape,
        'e4_fourth_escape_rate': e4_fourth_escape / max(1, e4_fourth),
        'e4_avg_net_points': mean(e4_net),
    }
    out = args.out or os.path.join(HERE, 'eval', 'eval_%s.json' % tag)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    for k in ('games', 'challenger_rank_dist', 'champion_rank_dist',
              'challenger_avg_rank', 'champion_avg_rank',
              'challenger_rank_rates', 'champion_rank_rates',
              'fourth_avoid_rate', 'challenger_avg_pt_kingdom',
              'champion_avg_pt_kingdom', 'challenger_avg_pt_fengmin',
              'champion_avg_pt_fengmin', 'pair_diff_pt', 'pair_diff_ci95',
              'pair_diff_z', 'pair_diff_p', 'agari_rate', 'houjuu_rate',
              'riichi_rate', 'fuuro_rate', 'e4_games', 'e4_enter_rank_hist',
              'e4_entered_3rd', 'e4_3rd_to_4th', 'e4_3rd_to_4th_rate',
              'e4_entered_4th', 'e4_fourth_escape_rate', 'e4_avg_net_points'):
        print('%-30s %s' % (k, res[k]))
    print('saved', out)
    if not args.keep_logs:
        shutil.rmtree(log_dir, ignore_errors=True)


if __name__ == '__main__':
    main()
