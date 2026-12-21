import argparse
import json
import math
import os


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
    ap.add_argument('--out', required=True)
    ap.add_argument('parts', nargs='+')
    args = ap.parse_args()
    ds = [json.load(open(p, encoding='utf-8')) for p in args.parts]
    if not ds:
        raise SystemExit('no parts')
    diffs = []
    for d in ds:
        diffs.extend(d['per_seed_diff'])
    n = len(diffs)
    md = mean(diffs)
    sd = stdev(diffs)
    se = sd / math.sqrt(n) if n else 0.0
    z = md / se if se > 0 else 0.0
    ci = (md - 1.96 * se, md + 1.96 * se) if se > 0 else (md, md)
    games = sum(d['games'] for d in ds)
    kyoku = sum(d['kyoku'] for d in ds)
    rc = [sum(d['challenger_rank_dist'][i] for d in ds) for i in range(4)]
    rh = [sum(d['champion_rank_dist'][i] for d in ds) for i in range(4)]
    out = {
        'tag': ds[0].get('tag', ''),
        'config': ds[0]['config'],
        'parts': args.parts,
        'games': games,
        'seeds_total': n,
        'elapsed_s': sum(d.get('elapsed_s', 0) for d in ds),
        'challenger_rank_dist': rc,
        'champion_rank_dist': rh,
        'challenger_rank_rates': [c / max(1, sum(rc)) for c in rc],
        'champion_rank_rates': [c / max(1, sum(rh)) for c in rh],
        'challenger_avg_rank': sum((i + 1) * c for i, c in enumerate(rc)) / max(1, sum(rc)),
        'champion_avg_rank': sum((i + 1) * c for i, c in enumerate(rh)) / max(1, sum(rh)),
        'fourth_avoid_rate': 1.0 - rc[3] / max(1, sum(rc)),
        'champion_fourth_avoid_rate': 1.0 - rh[3] / max(1, sum(rh)),
        'challenger_avg_pt_kingdom': sum(d['challenger_avg_pt_kingdom'] * d['games'] for d in ds) / max(1, games),
        'champion_avg_pt_kingdom': sum(d['champion_avg_pt_kingdom'] * d['games'] for d in ds) / max(1, games),
        'challenger_avg_pt_fengmin': sum(d['challenger_avg_pt_fengmin'] * d['games'] for d in ds) / max(1, games),
        'champion_avg_pt_fengmin': sum(d['champion_avg_pt_fengmin'] * d['games'] for d in ds) / max(1, games),
        'pair_diff_pt': md,
        'pair_diff_ci95': [ci[0], ci[1]],
        'pair_diff_z': z,
        'pair_diff_p': normal_p(z),
        'per_seed_diff': diffs,
        'kyoku': kyoku,
    }
    for k in ('challenger_agari_rate', 'challenger_houjuu_rate',
              'challenger_riichi_rate', 'challenger_fuuro_rate',
              'champion_agari_rate', 'champion_houjuu_rate',
              'champion_riichi_rate', 'champion_fuuro_rate'):
        out[k] = sum(d[k] * d['kyoku'] for d in ds) / max(1, kyoku)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    for k in ('games', 'seeds_total', 'challenger_rank_rates', 'champion_rank_rates',
              'challenger_avg_rank', 'champion_avg_rank', 'fourth_avoid_rate',
              'champion_fourth_avoid_rate', 'pair_diff_pt', 'pair_diff_ci95',
              'pair_diff_z', 'pair_diff_p', 'challenger_agari_rate',
              'challenger_houjuu_rate', 'challenger_riichi_rate', 'challenger_fuuro_rate'):
        print('%-28s %s' % (k, out[k]))
    print('saved', args.out)


if __name__ == '__main__':
    main()
