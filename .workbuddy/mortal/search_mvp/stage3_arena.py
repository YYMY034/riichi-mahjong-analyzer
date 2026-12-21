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
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MORTAL = os.path.join(ROOT, '.workbuddy', 'mortal')
sys.path.insert(0, os.path.join(MORTAL, 'lab', 'arena'))
sys.path.insert(0, os.path.join(MORTAL, 'vendored'))
sys.path.insert(0, MORTAL)
sys.path.insert(0, HERE)

import torch
from libriichi.arena import TwoVsTwo

import search_engine as SE

PTS_KINGDOM = [6.0, 4.0, 2.0, 0.0]
PTS_FENGMIN = [90.0, 45.0, 0.0, -135.0]
SPLIT_SEATS = {'a': (0, 2), 'b': (1, 3)}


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
    for k in kyokus:
        k['final_scores'] = final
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
    ap.add_argument('--seeds', type=int, default=200)
    ap.add_argument('--length', type=int, default=8)
    ap.add_argument('--seed-start', type=int, default=130000)
    ap.add_argument('--seed-key', type=int, default=0xC0FFEE)
    ap.add_argument('--alpha', type=float, default=0.5)
    ap.add_argument('--M', type=int, default=2)
    ap.add_argument('--K', type=int, default=32)
    ap.add_argument('--H', type=int, default=4)
    ap.add_argument('--tag', default='fast400')
    ap.add_argument('--out', default='')
    ap.add_argument('--keep-logs', action='store_true')
    args = ap.parse_args()
    device = torch.device('cuda')
    log_dir = os.path.join(ROOT, '.workbuddy', 'tmp', 'search_mvp_logs_' + args.tag)
    if os.path.isdir(log_dir):
        shutil.rmtree(log_dir)
    os.makedirs(log_dir, exist_ok=True)
    stats_path = os.path.join(HERE, 'stage3_engine_stats_%s.json' % args.tag)
    champ = SE.load_s42(device, 's42_champ')
    chal = SE.SearchMortalEngine(device=device, name='search_mvp_' + args.tag,
                                 M=args.M, K=args.K, H=args.H, alpha=args.alpha,
                                 stats_out=stats_path)
    env = TwoVsTwo(disable_progress_bar=True, log_dir=log_dir, length=args.length)
    t0 = time.time()
    env.py_vs_py(chal, champ, (args.seed_start, args.seed_key), args.seeds)
    elapsed = time.time() - t0
    chal.dump_stats()
    files = sorted(glob.glob(os.path.join(log_dir, '*.json.gz')))
    rc = [0, 0, 0, 0]
    rh = [0, 0, 0, 0]
    chal_pt, champ_pt, chal_fm, champ_fm = [], [], [], []
    per_seed = {}
    kyoku_n = 0
    c_ag = c_de = c_ri = c_fu = 0
    h_ag = h_de = h_ri = h_fu = 0
    for p in files:
        base = os.path.basename(p).split('.')[0]
        parts = base.split('_')
        if len(parts) < 3:
            continue
        seed, split = parts[0], parts[-1]
        cseats = SPLIT_SEATS.get(split)
        if cseats is None:
            continue
        hseats = tuple(s for s in range(4) if s not in cseats)
        g = read_game(p)
        if not g['kyokus']:
            continue
        fr = g['rank']
        for s in cseats:
            rc[fr[s] - 1] += 1
        for s in hseats:
            rh[fr[s] - 1] += 1
        pc = mean([PTS_KINGDOM[fr[s] - 1] for s in cseats])
        ph = mean([PTS_KINGDOM[fr[s] - 1] for s in hseats])
        chal_pt.append(pc)
        champ_pt.append(ph)
        chal_fm.append(mean([PTS_FENGMIN[fr[s] - 1] for s in cseats]))
        champ_fm.append(mean([PTS_FENGMIN[fr[s] - 1] for s in hseats]))
        per_seed.setdefault(seed, []).append(pc - ph)
        for k in g['kyokus']:
            kyoku_n += 1
            for s in cseats:
                c_ri += k['riichi'][s]
                c_fu += k['fuuro'][s]
            for s in hseats:
                h_ri += k['riichi'][s]
                h_fu += k['fuuro'][s]
            for h in k['hora']:
                a, t = h['actor'], h['target']
                if a in cseats:
                    c_ag += 1
                if t in cseats and a not in cseats:
                    c_de += 1
                if a in hseats:
                    h_ag += 1
                if t in hseats and a not in hseats:
                    h_de += 1
    diffs = [mean(v) for v in per_seed.values()]
    n = len(diffs)
    md = mean(diffs)
    sd = stdev(diffs)
    se = sd / math.sqrt(n) if n else 0.0
    z = md / se if se > 0 else 0.0
    ci = [md - 1.96 * se, md + 1.96 * se] if se > 0 else [md, md]
    stats = json.load(open(stats_path, encoding='utf-8'))
    res = {
        'tag': args.tag,
        'config': {'seeds': args.seeds, 'length': args.length,
                   'seed_start': args.seed_start, 'seed_key': args.seed_key,
                   'alpha': args.alpha, 'M': args.M, 'K': args.K, 'H': args.H},
        'games': len(files),
        'seeds_total': n,
        'elapsed_s': round(elapsed, 1),
        'games_per_s': round(len(files) / max(1e-6, elapsed), 2),
        'challenger_rank_dist': rc,
        'champion_rank_dist': rh,
        'challenger_rank_rates': [c / max(1, sum(rc)) for c in rc],
        'champion_rank_rates': [c / max(1, sum(rh)) for c in rh],
        'challenger_avg_rank': sum((i + 1) * c for i, c in enumerate(rc)) / max(1, sum(rc)),
        'champion_avg_rank': sum((i + 1) * c for i, c in enumerate(rh)) / max(1, sum(rh)),
        'challenger_avg_pt_kingdom': mean(chal_pt),
        'champion_avg_pt_kingdom': mean(champ_pt),
        'challenger_avg_pt_fengmin': mean(chal_fm),
        'champion_avg_pt_fengmin': mean(champ_fm),
        'pair_diff_pt': md,
        'pair_diff_ci95': ci,
        'pair_diff_z': z,
        'pair_diff_p': normal_p(z),
        'per_seed_diff': diffs,
        'kyoku': kyoku_n,
        'challenger_agari_rate': c_ag / max(1, kyoku_n * 2),
        'challenger_houjuu_rate': c_de / max(1, kyoku_n * 2),
        'challenger_riichi_rate': c_ri / max(1, kyoku_n * 2),
        'challenger_fuuro_rate': c_fu / max(1, kyoku_n * 2),
        'champion_agari_rate': h_ag / max(1, kyoku_n * 2),
        'champion_houjuu_rate': h_de / max(1, kyoku_n * 2),
        'champion_riichi_rate': h_ri / max(1, kyoku_n * 2),
        'champion_fuuro_rate': h_fu / max(1, kyoku_n * 2),
        'engine': {
            'decisions': stats.get('decisions'),
            'triggered': stats.get('triggered'),
            'trigger_rate': stats.get('triggered', 0) / max(1, stats.get('decisions', 1)),
            'changed': stats.get('changed'),
            'errors': stats.get('errors'),
            'normal_ms_p50': stats.get('normal_ms_p50'),
            'normal_ms_p90': stats.get('normal_ms_p90'),
            'normal_ms_p95': stats.get('normal_ms_p95'),
            'normal_ms_p99': stats.get('normal_ms_p99'),
            'trigger_ms_p50': stats.get('trigger_ms_p50'),
            'trigger_ms_p90': stats.get('trigger_ms_p90'),
            'trigger_ms_p95': stats.get('trigger_ms_p95'),
            'trigger_ms_p99': stats.get('trigger_ms_p99'),
            'trigger_ms_max': stats.get('trigger_ms_max'),
        },
    }
    out = args.out or os.path.join(HERE, 'stage3_%s.json' % args.tag)
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    print('saved', out)
    if not args.keep_logs:
        shutil.rmtree(log_dir, ignore_errors=True)


if __name__ == '__main__':
    main()
