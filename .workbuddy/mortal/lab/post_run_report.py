import argparse
import glob
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))


def parse_log(path):
    it = {}
    for line in open(path, encoding='utf-8', errors='replace'):
        m = re.search(r'it(\d+) step (\d+)/\d+ loss dqn=([\d.]+) cql=([\d.]+) rank=([\d.]+) kl=([\d.]+) lr=([\d.eE+-]+) peak=([\d.]+)GB', line)
        if m:
            k = int(m.group(1))
            it.setdefault(k, {})['step'] = int(m.group(2))
            it[k].update({'dqn': float(m.group(3)), 'cql': float(m.group(4)),
                          'rank': float(m.group(5)), 'kl': float(m.group(6)),
                          'lr': float(m.group(7)), 'peak': float(m.group(8))})
        m = re.search(r'it(\d+) gen ([\d.]+)s \((\d+) games, ([\d.]+) games/s\) train ([\d.]+)s \((\d+) steps, (\d+) samples, ([\d.]+) samples/s\)', line)
        if m:
            k = int(m.group(1))
            it.setdefault(k, {}).update({'gen_s': float(m.group(2)),
                                         'games': int(m.group(3)),
                                         'gps': float(m.group(4)),
                                         'train_s': float(m.group(5)),
                                         'steps': int(m.group(6)),
                                         'sps': float(m.group(8))})
    return it


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--log', default='/tmp/east4_2h.log')
    ap.add_argument('--run-dir', required=True)
    args = ap.parse_args()
    it = parse_log(args.log)
    print('## training per iteration')
    print('| it | games | gen_s | games/s | train_s | steps | samples/s | dqn | cql | rankCE | KL | lr | peakGB |')
    print('|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for k in sorted(it):
        d = it[k]
        if 'gen_s' not in d:
            continue
        print('| %d | %d | %.0f | %.2f | %.0f | %d | %.0f | %.3f | %.3f | %.3f | %.4f | %.2e | %.2f |' % (
            k, d['games'], d['gen_s'], d['gps'], d['train_s'], d['steps'],
            d['sps'], d.get('dqn', 0), d.get('cql', 0), d.get('rank', 0),
            d.get('kl', 0), d.get('lr', 0), d.get('peak', 0)))
    print()
    print('## latest partial')
    if it:
        k = max(it)
        d = it[k]
        print('it%04d step %d: dqn=%.3f cql=%.3f rank=%.3f kl=%.4f' % (
            k, d.get('step', 0), d.get('dqn', 0), d.get('cql', 0),
            d.get('rank', 0), d.get('kl', 0)))
    print()
    print('## eval table')
    rows = sorted(glob.glob(os.path.join(args.run_dir, 'eval_it*.json')))
    if rows:
        hdr = ['iter', 'games', 'diff_pt', 'ci_lo', 'ci_hi', 'p', 'chal_rank',
               '4th_avoid', 'agari', 'houjuu', 'riichi', 'fuuro', 'e4_3to4', 'e4_4esc']
        print('| ' + ' | '.join(hdr) + ' |')
        print('|' + '|'.join(['---'] * len(hdr)) + '|')
        for p in rows:
            d = json.load(open(p, encoding='utf-8'))
            rc = d['challenger_rank_rates']
            name = os.path.basename(p).replace('eval_', '').replace('.json', '')
            print('| %s | %d | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f |' % (
                name, d['games'], d['pair_diff_pt'], d['pair_diff_ci95'][0],
                d['pair_diff_ci95'][1], d['pair_diff_p'], d['challenger_avg_rank'],
                1 - rc[3], d['agari_rate'], d['houjuu_rate'], d['riichi_rate'],
                d['fuuro_rate'], d['e4_3rd_to_4th_rate'], d['e4_fourth_escape_rate']))


if __name__ == '__main__':
    main()
