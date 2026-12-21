import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import base as B

PAIPU = os.path.join(B.ROOT, 'logs', 'paipu')
TABLE = os.path.join(PAIPU, 'mortal_table.jsonl')
SUMMARY = os.path.join(PAIPU, 'mortal_summary.json')


def load(path):
    rows = []
    with open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def tally(rows):
    by_seat = {str(s): {'agree': 0, 'total': 0} for s in range(4)}
    by_kaze = {'E': {'agree': 0, 'total': 0}, 'S': {'agree': 0, 'total': 0}}
    by_day = {}
    uuids = set()
    agree = 0
    for r in rows:
        uuids.add(r['uuid'])
        s = str(r['seat'])
        by_seat[s]['total'] += 1
        by_kaze[r['bakaze']]['total'] += 1
        day = str(r['uuid'])[:6]
        dd = by_day.setdefault(day, {'agree': 0, 'total': 0, 'games': set()})
        dd['games'].add(r['uuid'])
        dd['total'] += 1
        if r['agree']:
            agree += 1
            by_seat[s]['agree'] += 1
            by_kaze[r['bakaze']]['agree'] += 1
            dd['agree'] += 1
    n = len(rows)
    out = {'games': len(uuids), 'decisions': n, 'agree': agree,
           'agree_pct': round(100.0 * agree / max(1, n), 2),
           'by_seat': {k: {'agree': v['agree'], 'total': v['total'],
                           'pct': round(100.0 * v['agree'] / max(1, v['total']), 2)} for k, v in by_seat.items()},
           'by_bakaze': {k: {'agree': v['agree'], 'total': v['total'],
                             'pct': round(100.0 * v['agree'] / max(1, v['total']), 2)} for k, v in by_kaze.items()},
           'by_day': {k: {'agree': v['agree'], 'total': v['total'], 'games': len(v['games']),
                          'pct': round(100.0 * v['agree'] / max(1, v['total']), 2)} for k, v in sorted(by_day.items())}}
    return out, uuids


def main():
    add_path = sys.argv[1]
    tag = sys.argv[2] if len(sys.argv) > 2 else '20261219'
    old_rows = load(TABLE)
    new_rows = load(add_path)
    old, old_ids = tally(old_rows)
    new, new_ids = tally(new_rows)
    dup = old_ids & new_ids
    if dup or not new_rows:
        print('ABORT overlap', len(dup), 'new_rows', len(new_rows))
        return
    shutil.copy2(TABLE, os.path.join(PAIPU, 'mortal_table_%d.bak.jsonl' % old['games']))
    shutil.copy2(SUMMARY, os.path.join(PAIPU, 'mortal_summary_%d.bak.json' % old['games']))
    with open(TABLE + '.tmp', 'wt', encoding='utf-8', newline='\n') as f:
        for r in old_rows + new_rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    os.replace(TABLE + '.tmp', TABLE)
    merged, mids = tally(old_rows + new_rows)
    try:
        old_sum = json.load(open(os.path.join(PAIPU, 'mortal_summary_%d.bak.json' % old['games']), encoding='utf-8'))
        old_elapsed = float(old_sum.get('elapsed_s') or 0.0)
    except Exception:
        old_elapsed = 0.0
    try:
        new_sum = json.load(open(os.path.join(PAIPU, 'mortal_summary_%s_add.json' % tag), encoding='utf-8'))
        new_elapsed = float(new_sum.get('elapsed_s') or 0.0)
    except Exception:
        new_elapsed = 0.0
    summary = {'games': merged['games'], 'decisions': merged['decisions'], 'agree': merged['agree'],
               'agree_pct': merged['agree_pct'], 'by_seat': merged['by_seat'],
               'elapsed_s': old_elapsed + new_elapsed,
               'merged': {'tag': tag, 'old': old, 'new': new, 'uuid_overlap': len(dup)}}
    tmp = SUMMARY + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    os.replace(tmp, SUMMARY)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
