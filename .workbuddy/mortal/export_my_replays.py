import argparse
import glob
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, 'lib'))

OUR_TYPES = ('dahai', 'reach', 'pon', 'chi', 'daiminkan', 'ankan', 'kakan',
             'hora', 'ryukyoku')


def kyoku_rank(scores):
    order = sorted(range(4), key=lambda i: (-scores[i], i))
    return {seat: pos + 1 for pos, seat in enumerate(order)}


def our_actions(rec):
    out = []
    for i, e in enumerate(rec):
        if e.get('type') in OUR_TYPES and e.get('actor') == 0:
            out.append({'idx': i, 'type': e.get('type'),
                        'pai': e.get('pai'),
                        'tsumogiri': bool(e.get('tsumogiri', False)),
                        'consumed': e.get('consumed') or []})
    return out


def kyoku_result(rec):
    for e in rec:
        if e.get('type') == 'hora':
            return {'kind': 'hora', 'actor': e.get('actor'),
                    'target': e.get('target'), 'pai': e.get('pai')}
        if e.get('type') == 'ryukyoku':
            return {'kind': 'ryukyoku'}
    return {'kind': 'open'}


def feed_ok(rec):
    from libriichi.state import PlayerState
    st = PlayerState(0)
    try:
        st.update(json.dumps({'type': 'start_game'}))
        for e in rec:
            st.update(json.dumps(e))
    except Exception:
        return False
    return True


def dedupe_key(d):
    rec = d.get('record') or []
    head = json.dumps(rec[0], sort_keys=True, ensure_ascii=False)
    acts = json.dumps(rec[1:4], sort_keys=True, ensure_ascii=False)
    return hashlib.sha1((head + acts).encode('utf-8')).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', default=os.path.join(ROOT, 'logs', 'ako_record_202612*.jsonl'))
    ap.add_argument('--out', default=os.path.join(HERE, 'data', 'my_live_eval.jsonl'))
    ap.add_argument('--summary', default=os.path.join(HERE, 'data', 'my_live_eval.summary.json'))
    args = ap.parse_args()

    files = sorted(glob.glob(args.glob))
    rows = []
    for f in files:
        for line in open(f, encoding='utf-8'):
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            rec = d.get('record') or []
            if not rec or rec[0].get('type') != 'start_kyoku':
                continue
            rows.append((os.path.basename(f), d))
    rows.sort(key=lambda x: str(x[1].get('ts') or ''))

    seen = set()
    kept = []
    dropped_dup = 0
    dropped_broken = 0
    for src, d in rows:
        k = dedupe_key(d)
        if k in seen:
            dropped_dup += 1
            continue
        seen.add(k)
        rec = d['record']
        if not feed_ok(rec):
            dropped_broken += 1
            continue
        kept.append((src, d))

    games = []
    cur = None
    last_key = None
    for src, d in kept:
        rec = d['record']
        s = rec[0]
        starts = [int(x) for x in (s.get('scores') or [25000] * 4)]
        summary = [int(x) for x in (d.get('scores') or starts)]
        bakaze = str(s.get('bakaze') or 'E')
        kyoku = int(s.get('kyoku') or 1)
        honba = int(s.get('honba') or 0)
        new_game = True
        if cur is not None and last_key is not None:
            pb, pk, ph = last_key
            same_run = (bakaze == pb) and (kyoku == pk or kyoku == pk + 1)
            if same_run and not (bakaze == 'E' and kyoku == 1 and pk != 1):
                new_game = False
        last_key = (bakaze, kyoku, honba)
        if new_game:
            cur = {'id': 'g%04d' % (len(games) + 1),
                   'date': str(d.get('ts') or '')[:10],
                   'sources': [src],
                   'my_seat': [int(d.get('my_seat') or 0)],
                   'kyokus': [],
                   'notes': ''}
            games.append(cur)
        elif src not in cur['sources']:
            cur['sources'].append(src)
            cur['my_seat'].append(int(d.get('my_seat') or 0))
        k = {
            'bakaze': bakaze,
            'kyoku': kyoku,
            'honba': honba,
            'kyotaku': int(s.get('kyotaku') or 0),
            'oya': int(s.get('oya') or 0),
            'start_scores': starts,
            'end_scores': summary,
            'dora_marker': s.get('dora_marker'),
            'our_hand': list(s.get('tehais', [[]])[0]),
            'our_actions': our_actions(rec),
            'result': kyoku_result(rec),
            'rank_at_start': kyoku_rank(starts)[0],
            'rank_at_end': kyoku_rank(summary)[0],
            'record': rec,
        }
        cur['kyokus'].append(k)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        for g in games:
            g['final_scores'] = g['kyokus'][-1]['end_scores']
            g['final_rank'] = kyoku_rank(g['final_scores'])[0]
            g['reached_e4'] = any(k['bakaze'] == 'E' and k['kyoku'] >= 4
                                  for k in g['kyokus'])
            e4 = [k for k in g['kyokus'] if k['bakaze'] == 'E' and k['kyoku'] >= 4]
            g['e4_entry_rank'] = e4[0]['rank_at_start'] if e4 else None
            f.write(json.dumps(g, ensure_ascii=False) + '\n')

    kyokus = [k for g in games for k in g['kyokus']]
    dahai = [a for k in kyokus for a in k['our_actions'] if a['type'] == 'dahai']
    reach = [a for k in kyokus for a in k['our_actions'] if a['type'] == 'reach']
    calls = [a for k in kyokus for a in k['our_actions']
             if a['type'] in ('pon', 'chi', 'daiminkan', 'ankan', 'kakan')]
    our_agari = [k for k in kyokus if k['result'].get('kind') == 'hora'
                 and k['result'].get('actor') == 0]
    our_dealin = [k for k in kyokus if k['result'].get('kind') == 'hora'
                  and k['result'].get('target') == 0
                  and k['result'].get('actor') != 0]
    result_events = len(our_agari) + len(our_dealin) + len(
        [k for k in kyokus if k['result'].get('kind') == 'ryukyoku'])
    e4 = [k for k in kyokus if k['bakaze'] == 'E' and k['kyoku'] >= 4]
    e4_third = [k for k in e4 if k['rank_at_start'] == 3]
    e4_third_lost = [k for k in e4_third if k['rank_at_end'] == 4]
    games_e4_3rd = [g for g in games
                    if g['e4_entry_rank'] == 3]
    games_e4_3rd_last4 = [g for g in games_e4_3rd
                          if g['kyokus'][-1]['rank_at_end'] == 4]
    summary = {
        'files': len(files),
        'raw_kyoku_lines': len(rows),
        'dropped_duplicate': dropped_dup,
        'dropped_broken_feed': dropped_broken,
        'kyoku': len(kyokus),
        'games': len(games),
        'reached_e4_games': sum(1 for g in games if g['reached_e4']),
        'kyoku_by_bakaze_kyoku': {},
        'our_dahai': len(dahai),
        'our_riichi': len(reach),
        'our_calls': len(calls),
        'our_call_by_type': {},
        'result_events_present': result_events,
        'our_agari_kyoku': len(our_agari),
        'our_dealin_kyoku': len(our_dealin),
        'our_tsumogiri_rate': (sum(1 for a in dahai if a['tsumogiri']) / len(dahai)) if dahai else None,
        'e4_kyoku': len(e4),
        'e4_entered_as_3rd': len(e4_third),
        'e4_3rd_to_4th': len(e4_third_lost),
        'e4_games_entered_as_3rd': len(games_e4_3rd),
        'e4_games_3rd_to_4th': len(games_e4_3rd_last4),
        'final_rank_dist': {},
        'limitation': '对手暗手为 "?"，本文件只用于离线行为对比/回归检查，不作为监督训练集',
    }
    for k in kyokus:
        key = '%s%d' % (k['bakaze'], k['kyoku'])
        summary['kyoku_by_bakaze_kyoku'][key] = summary['kyoku_by_bakaze_kyoku'].get(key, 0) + 1
    for a in calls:
        summary['our_call_by_type'][a['type']] = summary['our_call_by_type'].get(a['type'], 0) + 1
    for g in games:
        r = str(g['final_rank'])
        summary['final_rank_dist'][r] = summary['final_rank_dist'].get(r, 0) + 1
    with open(args.summary, 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
