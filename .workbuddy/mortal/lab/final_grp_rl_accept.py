import argparse
import glob
import json
import math
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.abspath(os.path.join(HERE, '..'))
EVAL = os.path.join(MORTAL, 'eval_east4_arena.py')
RANKW = os.path.join(MORTAL, 'rank_weights.py')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-dir', default='')
    ap.add_argument('--seeds', type=int, default=1250)
    ap.add_argument('--seed-start', type=int, default=120000)
    ap.add_argument('--length', type=int, default=4)
    ap.add_argument('--throne-games', type=int, default=40)
    ap.add_argument('--skip-rank-weights', action='store_true')
    args = ap.parse_args()

    run_dir = args.run_dir
    if not run_dir:
        dirs = sorted(glob.glob(os.path.join(MORTAL, 'checkpoints', 'grp_rl', 'iter_*')))
        dirs = [d for d in dirs if glob.glob(os.path.join(d, 'eval_it*.json'))]
        if not dirs:
            raise SystemExit('no grp_rl run dir with evals')
        run_dir = dirs[-1]
    evs = []
    for p in sorted(glob.glob(os.path.join(run_dir, 'eval_it*.json'))):
        d = json.load(open(p, encoding='utf-8'))
        m = re.search(r'eval_it(\d+)', os.path.basename(p))
        it = int(m.group(1)) if m else 0
        score = d['pair_diff_pt'] - 20.0 * max(0.0, d['challenger_rank_rates'][3] - 0.25)
        evs.append({'it': it, 'pt': d['pair_diff_pt'], 'p': d['pair_diff_p'],
                    'fourth': d['challenger_rank_rates'][3], 'score': score,
                    'file': os.path.join(run_dir, 'iter_%04d.pth' % it)})
    evs.sort(key=lambda x: -x['score'])
    print('eval history:')
    for e in evs:
        print('  it%04d pt=%+.3f p=%.3f fourth=%.3f score=%.3f' % (
            e['it'], e['pt'], e['p'], e['fourth'], e['score']))
    top = [e for e in evs if os.path.isfile(e['file'])][:2]
    if not top:
        raise SystemExit('no candidate checkpoint files')
    report = {'run_dir': run_dir, 'eval_history': evs, 'candidates': []}
    for i, e in enumerate(top):
        tag = 'it%04d' % e['it']
        out = os.path.join(MORTAL, 'eval', 'grp_rl_final_%s.json' % tag)
        cmd = [sys.executable, '-I', EVAL, '--challenger', e['file'],
               '--champion', os.path.join(MORTAL, 'weights', 's42-inference.pth'),
               '--seeds', str(args.seeds), '--length', str(args.length),
               '--seed-start', str(args.seed_start), '--out', out]
        print('final eval %s ...' % tag, flush=True)
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding='utf-8', errors='replace')
        rec = {'tag': tag, 'checkpoint': e['file'], 'eval_out': out,
               'returncode': r.returncode}
        if r.returncode == 0 and os.path.isfile(out):
            d = json.load(open(out, encoding='utf-8'))
            rec.update({'games': d['games'], 'pair_diff_pt': d['pair_diff_pt'],
                        'pair_diff_ci95': d['pair_diff_ci95'],
                        'pair_diff_p': d['pair_diff_p'],
                        'challenger_rank_rates': d['challenger_rank_rates'],
                        'champion_rank_rates': d['champion_rank_rates'],
                        'challenger_avg_rank': d['challenger_avg_rank'],
                        'fourth_avoid_rate': d['fourth_avoid_rate'],
                        'agari_rate': d['agari_rate'], 'houjuu_rate': d['houjuu_rate'],
                        'riichi_rate': d['riichi_rate'], 'fuuro_rate': d['fuuro_rate'],
                        'e4_3rd_to_4th_rate': d['e4_3rd_to_4th_rate'],
                        'e4_fourth_escape_rate': d['e4_fourth_escape_rate']})
            print('  %s pt=%+.4f ci=[%+.4f,%+.4f] p=%.4f rank=%.3f' % (
                tag, d['pair_diff_pt'], d['pair_diff_ci95'][0], d['pair_diff_ci95'][1],
                d['pair_diff_p'], d['challenger_avg_rank']), flush=True)
        else:
            rec['stderr'] = (r.stderr or '')[-400:]
            print('  %s FAILED rc=%s' % (tag, r.returncode), flush=True)
        report['candidates'].append(rec)
    if not args.skip_rank_weights:
        ws = [os.path.join(MORTAL, 'weights', 's42-inference.pth')] + [t['checkpoint'] for t in top]
        cmd = [sys.executable, '-I', RANKW,
               '--tar', os.path.join(MORTAL, 'data', 'majsoul-throne-2026.tar'),
               '--games', str(args.throne_games), '--weights'] + ws
        print('rank_weights ...', flush=True)
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding='utf-8', errors='replace')
        rows = []
        for line in (r.stdout or '').splitlines():
            line = line.strip()
            if line.startswith('{') and '"agree_pct"' in line:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
        report['throne_agreement'] = rows
        report['throne_rc'] = r.returncode
        for row in rows:
            print('  %s agree=%s%% discards=%s' % (
                row.get('weights'), row.get('agree_pct'), row.get('discards')), flush=True)
        if r.returncode != 0:
            report['throne_stderr'] = (r.stderr or '')[-400:]
    outp = os.path.join(MORTAL, 'eval', 'grp_rl_accept_report.json')
    with open(outp, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print('saved', outp)


if __name__ == '__main__':
    main()
