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
for _p in (HERE, MORTAL, os.path.join(MORTAL, 'lab', 'arena'), os.path.join(MORTAL, 'vendored')):
    if _p not in sys.path:
        sys.path.append(_p)

import ms_scoring as MS

SCHEMES = ('jade_h2', 'jade_h3', 'throne_s1', 'tenhou_fm', 'tenhou_fm_rankonly')


def paired_stats(diffs):
    n = len(diffs)
    if n == 0:
        return {'n': 0, 'mean': 0.0, 'sd': 0.0, 'se': 0.0, 'z': 0.0, 'p': 1.0, 'ci95': [0.0, 0.0]}
    m = sum(diffs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in diffs) / (n - 1)) if n > 1 else 0.0
    se = sd / math.sqrt(n) if n else 0.0
    z = m / se if se > 0 else 0.0
    p = 2.0 * (1.0 - 0.5 * (1.0 + math.erf(abs(z) / math.sqrt(2.0))))
    ci = [m - 1.96 * se, m + 1.96 * se] if se > 0 else [m, m]
    return {'n': n, 'mean': m, 'sd': sd, 'se': se, 'z': z, 'p': p, 'ci95': ci}


def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--challenger', default=os.path.join(MORTAL, 'weights', 's42-inference.pth'))
    ap.add_argument('--champion', default=os.path.join(MORTAL, 'weights', 's42-inference.pth'))
    ap.add_argument('--seeds', type=int, default=150)
    ap.add_argument('--seed-start', type=int, default=400000)
    ap.add_argument('--seed-key', type=int, default=0x5A17)
    ap.add_argument('--out', default='')
    ap.add_argument('--log-dir', default='')
    ap.add_argument('--keep-logs', action='store_true')
    ap.add_argument('--device', default='cuda')
    args = ap.parse_args()
    MS.set_below_normal()
    import torch
    from libriichi.arena import OneVsThree
    device = torch.device(args.device if torch.cuda.is_available() else 'cpu')
    tag = time.strftime('%Y%m%d_%H%M%S')
    log_dir = args.log_dir or os.path.join(HERE, 'eval_logs_%s' % tag)
    if os.path.isdir(log_dir):
        shutil.rmtree(log_dir)
    os.makedirs(log_dir, exist_ok=True)
    chal = MS.load_s42(args.challenger, device, 'challenger')
    champ = MS.load_s42(args.champion, device, 'champion')
    env = OneVsThree(disable_progress_bar=True, log_dir=log_dir, length=8)
    t0 = time.time()
    rankings = env.py_vs_py(challenger=chal, champion=champ,
                            seed_start=(args.seed_start, args.seed_key), seed_count=args.seeds)
    elapsed = time.time() - t0
    files = sorted(glob.glob(os.path.join(log_dir, '*.json.gz')))
    per_seed = {s: {} for s in SCHEMES}
    per_seed_rank = {}
    rc = [0, 0, 0, 0]
    rh = [0.0, 0.0, 0.0, 0.0]
    chal_bust = 0.0
    champ_bust = 0.0
    n_games = 0
    kyoku_n = 0
    agari = dealin = riichi = fuuro = 0
    win_pts = []
    dealin_pts = []
    ch_agari = ch_dealin = ch_riichi = ch_fuuro = 0
    ch_win_pts = []
    ch_dealin_pts = []
    s3s4_games = 0
    s3s4_chal_p4 = 0
    s3s4_champ_p4 = 0.0
    s3s4_enter4 = 0
    s3s4_enter4_esc = 0
    low_enter4 = 0
    low_enter4_esc = 0
    low_s3s4_games = 0
    low_s3s4_champ_p4 = 0.0
    for p in files:
        base = os.path.basename(p).split('.')[0]
        parts = base.split('_')
        if len(parts) < 3:
            continue
        seed, split = parts[0], parts[-1]
        cs = MS.SPLIT_SEAT.get(split)
        if cs is None:
            continue
        try:
            g = MS.read_log(p)
        except BaseException:
            continue
        if not g['kyokus']:
            continue
        n_games += 1
        fin = g['final_scores']
        rk = g['final_rank']
        ch = [s for s in range(4) if s != cs]
        for sc in SCHEMES:
            pc = MS.ms_pt(sc, rk[cs], fin[cs])
            ph = mean([MS.ms_pt(sc, rk[s], fin[s]) for s in ch])
            per_seed[sc].setdefault(seed, []).append(pc - ph)
        per_seed_rank.setdefault(seed, []).append(mean([rk[s] + 1 for s in ch]) - (rk[cs] + 1))
        rc[rk[cs]] += 1
        for s in ch:
            rh[rk[s]] += 1.0 / 3.0
        chal_bust += 1.0 if fin[cs] < 0 else 0.0
        champ_bust += mean([1.0 if fin[s] < 0 else 0.0 for s in ch])
        ks = g['kyokus']
        kyoku_n += len(ks)
        for k in ks:
            for h in k['hora']:
                if h['actor'] == cs:
                    agari += 1
                    win_pts.append(h['deltas'][cs])
                if h['target'] == cs and h['actor'] != cs:
                    dealin += 1
                    dealin_pts.append(-h['deltas'][cs])
                for s in ch:
                    if h['actor'] == s:
                        ch_agari += 1
                        ch_win_pts.append(h['deltas'][s])
                    if h['target'] == s and h['actor'] != s:
                        ch_dealin += 1
                        ch_dealin_pts.append(-h['deltas'][s])
        for ev in g['events']:
            t = ev.get('type')
            a = int(ev.get('actor', -1))
            if t == 'reach_accepted':
                if a == cs:
                    riichi += 1
                if a in ch:
                    ch_riichi += 1
            if t in ('chi', 'pon', 'daiminkan'):
                if a == cs:
                    fuuro += 1
                if a in ch:
                    ch_fuuro += 1
        first_s = None
        for k in ks:
            if k['bakaze'] == 'S' and int(k['kyoku']) >= 3:
                first_s = k
                break
        if first_s is not None:
            s3s4_games += 1
            s3s4_chal_p4 += 1 if rk[cs] == 3 else 0
            s3s4_champ_p4 += mean([1.0 if rk[s] == 3 else 0.0 for s in ch])
            r0 = MS.rank_of(first_s['start_scores'])[cs]
            if r0 == 3:
                s3s4_enter4 += 1
                if rk[cs] != 3:
                    s3s4_enter4_esc += 1
                if int(first_s['start_scores'][cs]) < 15000:
                    low_enter4 += 1
                    low_s3s4_games += 1
                    low_s3s4_champ_p4 += mean([1.0 if rk[s] == 3 else 0.0 for s in ch])
                    if rk[cs] != 3:
                        low_enter4_esc += 1
    out = {
        'challenger': os.path.abspath(args.challenger),
        'champion': os.path.abspath(args.champion),
        'seeds': args.seeds, 'games': n_games, 'length': 8, 'elapsed_s': round(elapsed, 1),
        'games_per_s': round(n_games / max(1e-6, elapsed), 3),
        'arena_rankings': list(map(int, rankings)),
        'challenger_rank_dist': rc,
        'champion_rank_dist': [round(x, 2) for x in rh],
        'challenger_rank_rates': [c / max(1, n_games) for c in rc],
        'champion_rank_rates': [x / max(1, n_games) for x in rh],
        'challenger_avg_rank': sum((i + 1) * c for i, c in enumerate(rc)) / max(1, n_games),
        'champion_avg_rank': sum((i + 1) * x for i, x in enumerate(rh)) / max(1, n_games),
        'delta_p4': rc[3] / max(1, n_games) - rh[3] / max(1, n_games),
        'challenger_bust_rate': chal_bust / max(1, n_games),
        'champion_bust_rate': champ_bust / max(1, n_games),
        'delta_p_bust': (chal_bust - champ_bust) / max(1, n_games),
        'kyoku': kyoku_n,
        'agari_rate': agari / max(1, kyoku_n),
        'dealin_rate': dealin / max(1, kyoku_n),
        'riichi_rate': riichi / max(1, kyoku_n),
        'fuuro_rate': fuuro / max(1, kyoku_n),
        'avg_win_pts': mean(win_pts),
        'avg_dealin_pts': mean(dealin_pts),
        'win_n': len(win_pts), 'dealin_n': len(dealin_pts),
        'champion_agari_rate': ch_agari / max(1, kyoku_n * 3),
        'champion_dealin_rate': ch_dealin / max(1, kyoku_n * 3),
        'champion_riichi_rate': ch_riichi / max(1, kyoku_n * 3),
        'champion_fuuro_rate': ch_fuuro / max(1, kyoku_n * 3),
        'champion_avg_win_pts': mean(ch_win_pts),
        'champion_avg_dealin_pts': mean(ch_dealin_pts),
        'low15000_s3s4_champ_p4': low_s3s4_champ_p4 / max(1, low_s3s4_games),
        's3s4_games': s3s4_games,
        's3s4_chal_p4': s3s4_chal_p4 / max(1, s3s4_games),
        's3s4_champ_p4': s3s4_champ_p4 / max(1, s3s4_games),
        's3s4_enter4_n': s3s4_enter4,
        's3s4_enter4_escape_rate': s3s4_enter4_esc / max(1, s3s4_enter4),
        'low15000_s3s4_enter4_n': low_enter4,
        'low15000_s3s4_enter4_escape_rate': low_enter4_esc / max(1, low_enter4),
    }
    for sc in SCHEMES:
        diffs = [mean(v) for v in per_seed[sc].values()]
        st = paired_stats(diffs)
        out['pair_' + sc] = st
        out['per_seed_diff_' + sc] = diffs
    out['pair_rank'] = paired_stats([mean(v) for v in per_seed_rank.values()])
    out['pair_diff_pt'] = out['pair_jade_h3']['mean']
    out['pair_diff_ci95'] = out['pair_jade_h3']['ci95']
    out['pair_diff_p'] = out['pair_jade_h3']['p']
    outp = args.out or os.path.join(HERE, 'eval_1v3_%s.json' % tag)
    os.makedirs(os.path.dirname(os.path.abspath(outp)), exist_ok=True)
    with open(outp, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    for k in ('games', 'elapsed_s', 'games_per_s', 'challenger_rank_rates', 'champion_rank_rates',
              'challenger_avg_rank', 'champion_avg_rank', 'delta_p4', 'delta_p_bust',
              'challenger_bust_rate', 'champion_bust_rate', 'agari_rate', 'dealin_rate', 'riichi_rate',
              'fuuro_rate', 'avg_win_pts', 'avg_dealin_pts', 's3s4_games', 's3s4_enter4_n',
              's3s4_enter4_escape_rate', 'low15000_s3s4_enter4_n', 'low15000_s3s4_enter4_escape_rate',
              'pair_jade_h2', 'pair_jade_h3', 'pair_throne_s1', 'pair_tenhou_fm', 'pair_tenhou_fm_rankonly',
              'pair_rank'):
        print('%-36s %s' % (k, out[k]))
    print('saved', outp)
    if not args.keep_logs:
        shutil.rmtree(log_dir, ignore_errors=True)


if __name__ == '__main__':
    main()
