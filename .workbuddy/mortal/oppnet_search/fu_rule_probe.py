import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import base as B
import scoring as SC
from probe_scoring import check_game


def classify(rows):
    tot = {'hora': 0, 'multi': 0, 'exact': 0, 'ura_possible': 0, 'mismatch': 0, 'diff_rules': 0}
    bad = []
    for ev, mine, ri, hb, grp, meta in rows:
        if grp > 1:
            tot['multi'] += 1
            continue
        tot['hora'] += 1
        log = [int(x) for x in ev.get('deltas') or []]
        if mine is None:
            tot['mismatch'] += 1
            bad.append(meta | {'log': log, 'mine': None})
            continue
        if mine == log:
            tot['exact'] += 1
            continue
        a = int(ev['actor'])
        if ri and mine[a] <= log[a] and all(mine[q] >= log[q] for q in range(4) if q != a):
            tot['ura_possible'] += 1
            continue
        tot['mismatch'] += 1
        bad.append(meta | {'log': log, 'mine': mine})
    return tot, bad


def main():
    files = sorted(glob.glob(os.path.join(B.ROOT, 'logs', 'paipu', 'mjai', '*.mjson')))
    allrows = []
    for f in files:
        try:
            allrows.extend(check_game(f))
        except BaseException:
            continue
    out = {}
    for add8 in (False, True):
        for kan in (False, True):
            SC.TSUMO_ADD8 = add8
            SC.KAN_STD = kan
            rows = []
            for f in files:
                try:
                    rows.extend(check_game(f))
                except BaseException:
                    continue
            tot, bad = classify(rows)
            key = 'add8_%d_kanstd_%d' % (add8, kan)
            tot['bad_tsumo'] = sum(1 for x in bad if x['tsumo'])
            tot['bad_open_tsumo'] = sum(1 for x in bad if x['tsumo'] and x['open'])
            tot['bad_menzen_tsumo'] = sum(1 for x in bad if x['tsumo'] and not x['open'])
            tot['bad_ron'] = sum(1 for x in bad if not x['tsumo'])
            tot['bad_kan'] = sum(1 for x in bad if x['kan'])
            tot['bad_none'] = sum(1 for x in bad if x['mine'] is None)
            out[key] = {'summary': tot, 'bad': bad}
            print(key, json.dumps(tot), flush=True)
    B.dump_json(out, os.path.join(B.CACHE, 'fu_rule_probe.json'))
    for key in out:
        print('==', key)
        for x in out[key]['bad'][:25]:
            print('  ', x['pai'], 'open' if x['open'] else 'men', 'kan' if x['kan'] else '', 'fu', x['fu'],
                  'log', x['log'], 'mine', x['mine'], x['names'], x['fd'])


if __name__ == '__main__':
    main()
