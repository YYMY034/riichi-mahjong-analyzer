import argparse
import glob
import json
import math


def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def stdev(xs):
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) if len(xs) > 1 else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('files', nargs='+')
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    files = []
    for pat in args.files:
        files.extend(sorted(glob.glob(pat)))
    ds = [json.load(open(p, encoding='utf-8')) for p in files]
    if not ds:
        raise SystemExit('no files')
    diffs = []
    for d in ds:
        diffs.extend(d['per_seed_diff'])
    n = len(diffs)
    md = mean(diffs)
    sd = stdev(diffs)
    se = sd / math.sqrt(n) if n else 0.0
    z = md / se if se else 0.0
    p = 2.0 * (1.0 - 0.5 * (1.0 + math.erf(abs(z) / math.sqrt(2.0))))
    ci = (md - 1.96 * se, md + 1.96 * se) if se else (md, md)
    rc = [sum(d['challenger_rank_dist'][i] for d in ds) for i in range(4)]
    rh = [sum(d['champion_rank_dist'][i] for d in ds) for i in range(4)]
    tot = max(1, sum(rc))
    k = max(1, sum(d['kyoku'] for d in ds))
    out = {
        'files': files,
        'games': sum(d['games'] for d in ds),
        'seeds_total': n,
        'challenger_rank_dist': rc,
        'champion_rank_dist': rh,
        'challenger_rank_rates': [c / tot for c in rc],
        'champion_rank_rates': [c / max(1, sum(rh)) for c in rh],
        'challenger_avg_rank': sum((i + 1) * c for i, c in enumerate(rc)) / tot,
        'champion_avg_rank': sum((i + 1) * c for i, c in enumerate(rh)) / max(1, sum(rh)),
        'fourth_avoid_rate': 1 - rc[3] / tot,
        'champion_fourth_avoid_rate': 1 - rh[3] / max(1, sum(rh)),
        'pair_diff_pt': md,
        'pair_diff_ci95': [ci[0], ci[1]],
        'pair_diff_z': z,
        'pair_diff_p': p,
        'agari_rate': sum(d['agari_rate'] * d['kyoku'] for d in ds) / k,
        'houjuu_rate': sum(d['houjuu_rate'] * d['kyoku'] for d in ds) / k,
        'riichi_rate': sum(d['riichi_rate'] * d['kyoku'] for d in ds) / k,
        'fuuro_rate': sum(d['fuuro_rate'] * d['kyoku'] for d in ds) / k,
        'e4_entered_3rd': sum(d['e4_entered_3rd'] for d in ds),
        'e4_3rd_to_4th': sum(d['e4_3rd_to_4th'] for d in ds),
        'e4_entered_4th': sum(d['e4_entered_4th'] for d in ds),
        'e4_fourth_escape': sum(d['e4_fourth_escape'] for d in ds),
    }
    out['e4_3rd_to_4th_rate'] = out['e4_3rd_to_4th'] / max(1, out['e4_entered_3rd'])
    out['e4_fourth_escape_rate'] = out['e4_fourth_escape'] / max(1, out['e4_entered_4th'])
    for kk in ('games', 'seeds_total', 'challenger_rank_dist', 'challenger_rank_rates',
               'champion_rank_rates', 'challenger_avg_rank', 'champion_avg_rank',
               'fourth_avoid_rate', 'champion_fourth_avoid_rate', 'pair_diff_pt',
               'pair_diff_ci95', 'pair_diff_z', 'pair_diff_p', 'agari_rate',
               'houjuu_rate', 'riichi_rate', 'fuuro_rate', 'e4_entered_3rd',
               'e4_3rd_to_4th', 'e4_3rd_to_4th_rate', 'e4_entered_4th',
               'e4_fourth_escape_rate'):
        print('%-28s %s' % (kk, out[kk]))
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
