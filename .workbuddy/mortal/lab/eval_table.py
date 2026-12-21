import argparse
import glob
import json
import os


def fmt(v, nd=3):
    if isinstance(v, float):
        return ('%.' + str(nd) + 'f') % v
    return str(v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-dir', required=True)
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    rows = []
    for p in sorted(glob.glob(os.path.join(args.run_dir, 'eval_it*.json'))):
        d = json.load(open(p, encoding='utf-8'))
        rows.append((os.path.basename(p).replace('eval_', '').replace('.json', ''), d))
    if not rows:
        print('no eval files in', args.run_dir)
        return
    hdr = ['iter', 'games', 'diff_pt', 'ci_lo', 'ci_hi', 'p', 'chal_rank',
           '4th_avoid', 'agari', 'houjuu', 'riichi', 'fuuro', 'e4_3to4', 'e4_4esc']
    print('| ' + ' | '.join(hdr) + ' |')
    print('|' + '|'.join(['---'] * len(hdr)) + '|')
    out_rows = []
    for it, d in rows:
        rc = d['challenger_rank_rates']
        r = {
            'iter': it.replace('it', ''),
            'games': d['games'],
            'diff_pt': d['pair_diff_pt'],
            'ci_lo': d['pair_diff_ci95'][0],
            'ci_hi': d['pair_diff_ci95'][1],
            'p': d['pair_diff_p'],
            'chal_rank': d['challenger_avg_rank'],
            '4th_avoid': 1.0 - rc[3],
            'agari': d['agari_rate'],
            'houjuu': d['houjuu_rate'],
            'riichi': d['riichi_rate'],
            'fuuro': d['fuuro_rate'],
            'e4_3to4': d['e4_3rd_to_4th_rate'],
            'e4_4esc': d['e4_fourth_escape_rate'],
        }
        out_rows.append(r)
        print('| ' + ' | '.join(fmt(r[k], 4 if k in ('p', 'diff_pt') else 3)
                                for k in hdr) + ' |')
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as f:
            json.dump(out_rows, f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
