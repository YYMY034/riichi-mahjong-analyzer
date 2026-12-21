import bisect
import collections
import glob
import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))


def load_ako_seats():
    rows = []
    for f in sorted(glob.glob(os.path.join(ROOT, 'logs', 'ako_record_2026121*.jsonl'))):
        for l in open(f, encoding='utf-8'):
            l = l.strip()
            if not l:
                continue
            try:
                d = json.loads(l)
            except Exception:
                continue
            ts = d.get('ts')
            if not ts:
                continue
            try:
                t = time.mktime(time.strptime(ts[:19], '%Y-%m-%d %H:%M:%S'))
            except Exception:
                continue
            rows.append((t, int(d.get('my_seat') or 0)))
    rows.sort()
    return rows


def my_seat_for(idx_rows, ako_rows, start, end):
    ts_list = [a[0] for a in ako_rows]
    lo = bisect.bisect_left(ts_list, start - 180)
    hi = bisect.bisect_right(ts_list, end + 180)
    if hi <= lo:
        return None
    c = collections.Counter(a[1] for a in ako_rows[lo:hi])
    return c.most_common(1)[0][0]


def final_scores(evs):
    scores = None
    for e in evs:
        if e['type'] == 'start_kyoku':
            scores = [int(x) for x in (e.get('scores') or [0] * 4)]
        elif e['type'] == 'hora':
            d = e.get('deltas')
            if d and scores is not None:
                scores = [a + int(b) for a, b in zip(scores, d)]
    return scores


def rank_of(scores):
    order = sorted(range(4), key=lambda i: (-scores[i], i))
    r = [0] * 4
    for pos, s in enumerate(order):
        r[s] = pos + 1
    return r


def main():
    idx = {}
    for l in open(os.path.join(ROOT, 'logs', 'paipu', 'index.jsonl'), encoding='utf-8'):
        r = json.loads(l)
        idx[r['uuid']] = r
    ako = load_ako_seats()
    files = sorted(glob.glob(os.path.join(ROOT, 'logs', 'paipu', 'mjai', '*.mjson')))
    games = []
    for fp in files:
        u = os.path.basename(fp)[:-6]
        evs = [json.loads(l) for l in open(fp, encoding='utf-8') if l.strip()]
        info = idx.get(u)
        if not info:
            continue
        seat = my_seat_for(None, ako, info['start_time'], info['end_time'])
        if seat is None:
            continue
        fs = final_scores(evs)
        if not fs:
            continue
        rk = rank_of(fs)
        kyoku = 0
        agari = 0
        dealin = 0
        tsumo_lost = 0
        other_agari = 0
        other_dealin = 0
        for e in evs:
            t = e['type']
            if t == 'start_kyoku':
                kyoku += 1
            elif t == 'hora':
                a = e.get('actor')
                tg = e.get('target', a)
                if a == seat:
                    agari += 1
                if tg == seat and a != seat:
                    dealin += 1
                if a != seat and tg == a:
                    tsumo_lost += 1
                if a != seat:
                    other_agari += 1
                if tg != a and tg != seat:
                    other_dealin += 1
        games.append({'uuid': u, 'seat': seat, 'rank': rk[seat], 'score': fs[seat],
                      'scores': fs, 'kyoku': kyoku, 'agari': agari, 'dealin': dealin,
                      'tsumo_lost': tsumo_lost, 'other_agari': other_agari,
                      'other_dealin': other_dealin, 'date': time.strftime('%m-%d %H:%M', time.localtime(info['start_time']))})
    n = len(games)
    if not n:
        print('no games matched')
        return
    rd = collections.Counter(g['rank'] for g in games)
    print('games', n)
    print('rank dist', {k: rd[k] for k in (1, 2, 3, 4)})
    print('avg rank %.3f' % (sum(g['rank'] for g in games) / n))
    print('avg score %.0f' % (sum(g['score'] for g in games) / n))
    k = sum(g['kyoku'] for g in games)
    print('kyoku', k)
    print('my agari rate %.3f (%d), my dealin rate %.3f (%d), tsumo-lost %.3f (%d)' % (
        sum(g['agari'] for g in games) / k, sum(g['agari'] for g in games),
        sum(g['dealin'] for g in games) / k, sum(g['dealin'] for g in games),
        sum(g['tsumo_lost'] for g in games) / k, sum(g['tsumo_lost'] for g in games)))
    print('other agari rate %.3f, other dealin rate %.3f' % (
        sum(g['other_agari'] for g in games) / (3 * k), sum(g['other_dealin'] for g in games) / (3 * k)))
    for r in (1, 2, 3, 4):
        gs = [g for g in games if g['rank'] == r]
        if not gs:
            continue
        kk = sum(g['kyoku'] for g in gs)
        print('rank%d n=%d avg_score=%.0f agari=%.3f dealin=%.3f tsumo_lost=%.3f' % (
            r, len(gs), sum(g['score'] for g in gs) / len(gs),
            sum(g['agari'] for g in gs) / max(1, kk), sum(g['dealin'] for g in gs) / max(1, kk),
            sum(g['tsumo_lost'] for g in gs) / max(1, kk)))
    json.dump(games, open(os.path.join(ROOT, 'logs', 'paipu', 'my_200_games.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
