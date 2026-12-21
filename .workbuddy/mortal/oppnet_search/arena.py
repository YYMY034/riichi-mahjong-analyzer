import glob
import gzip
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import base as B
from libriichi.arena import TwoVsTwo

PTS = [6.0, 4.0, 2.0, 0.0]
PTS_FM = [90.0, 45.0, 0.0, -135.0]
SPLIT_SEATS = {'a': (0, 2), 'b': (1, 3)}


def rank_of(scores):
    order = sorted(range(4), key=lambda i: (-scores[i], i))
    out = [0] * 4
    for pos, seat in enumerate(order):
        out[seat] = pos + 1
    return out


def read_game(path):
    evs = []
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                evs.append(json.loads(line))
    kyokus = []
    cur = None
    for e in evs:
        t = e.get('type')
        if t == 'start_kyoku':
            if cur is not None:
                kyokus.append(cur)
            cur = {'bakaze': e.get('bakaze'), 'kyoku': int(e.get('kyoku') or 1),
                   'honba': int(e.get('honba') or 0),
                   'start_scores': [int(x) for x in (e.get('scores') or [25000] * 4)],
                   'deltas': [0] * 4, 'riichi': [0] * 4, 'fuuro': [0] * 4, 'hora': [],
                   'ryukyoku': False}
        elif t == 'hora' and cur is not None:
            d = e.get('deltas')
            if d:
                cur['deltas'] = [a + b for a, b in zip(cur['deltas'], d)]
            cur['hora'].append({'actor': e.get('actor'), 'target': e.get('target'),
                                'deltas': [int(x) for x in (d or [0] * 4)]})
        elif t == 'ryukyoku' and cur is not None:
            d = e.get('deltas')
            if d:
                cur['deltas'] = [a + b for a, b in zip(cur['deltas'], d)]
            cur['ryukyoku'] = True
        elif t == 'reach' and cur is not None:
            a = e.get('actor')
            if a is not None:
                cur['riichi'][a] += 1
        elif t in ('pon', 'chi', 'daiminkan', 'ankan', 'kakan') and cur is not None:
            a = e.get('actor')
            if a is not None:
                cur['fuuro'][a] += 1
    if cur is not None:
        kyokus.append(cur)
    for k in kyokus:
        k['end_scores'] = [a + b for a, b in zip(k['start_scores'], k['deltas'])]
    final = kyokus[-1]['end_scores'] if kyokus else None
    if final is None:
        return None
    return {'kyokus': kyokus, 'final_scores': final, 'rank': rank_of(final)}


def summarize(files, chal_stats=None):
    rc = [0, 0, 0, 0]
    rh = [0, 0, 0, 0]
    chal_pt, champ_pt = [], []
    chal_fm, champ_fm = [], []
    per_seed = {}
    kyoku_n = 0
    c_ag = c_de = c_ri = c_fu = c_pts = 0
    h_ag = h_de = h_ri = h_fu = h_pts = 0
    c_score = 0
    c_neg_kyoku = 0
    for p in files:
        base = os.path.basename(p).split('.')[0]
        parts = base.split('_')
        if len(parts) < 3:
            continue
        seed, split = parts[0], parts[-1]
        cseats = SPLIT_SEATS.get(split)
        if cseats is None:
            continue
        hseats = tuple(s for s in range(4) if s not in cseats)
        g = read_game(p)
        if g is None or not g['kyokus']:
            continue
        fr = g['rank']
        for s in cseats:
            rc[fr[s] - 1] += 1
        for s in hseats:
            rh[fr[s] - 1] += 1
        pc = B.mean([PTS[fr[s] - 1] for s in cseats])
        ph = B.mean([PTS[fr[s] - 1] for s in hseats])
        chal_pt.append(pc)
        champ_pt.append(ph)
        chal_fm.append(B.mean([PTS_FM[fr[s] - 1] for s in cseats]))
        champ_fm.append(B.mean([PTS_FM[fr[s] - 1] for s in hseats]))
        c_score += B.mean([g['final_scores'][s] for s in cseats])
        per_seed.setdefault(seed, []).append(pc - ph)
        for k in g['kyokus']:
            kyoku_n += 1
            for s in cseats:
                c_ri += k['riichi'][s]
                c_fu += k['fuuro'][s]
            for s in hseats:
                h_ri += k['riichi'][s]
                h_fu += k['fuuro'][s]
            for h in k['hora']:
                a, t = h['actor'], h['target']
                if a in cseats:
                    c_ag += 1
                if t in cseats and a not in cseats:
                    c_de += 1
                    c_pts += -h['deltas'][t]
                if a in hseats:
                    h_ag += 1
                if t in hseats and a not in hseats:
                    h_de += 1
                    h_pts += -h['deltas'][t]
    diffs = [B.mean(v) for v in per_seed.values()]
    ps = B.paired_stats(diffs)
    nc = max(1, sum(rc))
    nh = max(1, sum(rh))
    res = {
        'games': sum(rc) // 2 + sum(rh) // 2, 'seeds': ps['n'],
        'challenger_rank_dist': rc, 'champion_rank_dist': rh,
        'challenger_rank_rates': [c / nc for c in rc],
        'champion_rank_rates': [c / nh for c in rh],
        'challenger_avg_rank': sum((i + 1) * c for i, c in enumerate(rc)) / nc,
        'champion_avg_rank': sum((i + 1) * c for i, c in enumerate(rh)) / nh,
        'fourth_avoid_rate': 1.0 - rc[3] / nc,
        'champion_fourth_avoid_rate': 1.0 - rh[3] / nh,
        'first_rate': rc[0] / nc, 'champion_first_rate': rh[0] / nh,
        'challenger_avg_pt': B.mean(chal_pt), 'champion_avg_pt': B.mean(champ_pt),
        'challenger_avg_pt_fm': B.mean(chal_fm), 'champion_avg_pt_fm': B.mean(champ_fm),
        'challenger_avg_score': c_score / max(1, len(chal_pt)),
        'pair_diff_pt': ps['mean'], 'pair_diff_ci95': ps['ci95'], 'pair_diff_z': ps['z'],
        'pair_diff_p': ps['p'], 'per_seed_diff': diffs,
        'kyoku': kyoku_n,
        'challenger_agari_rate': c_ag / max(1, kyoku_n * 2),
        'challenger_houjuu_rate': c_de / max(1, kyoku_n * 2),
        'challenger_riichi_rate': c_ri / max(1, kyoku_n * 2),
        'challenger_fuuro_rate': c_fu / max(1, kyoku_n * 2),
        'challenger_avg_houjuu_pts': c_pts / max(1, c_de),
        'champion_agari_rate': h_ag / max(1, kyoku_n * 2),
        'champion_houjuu_rate': h_de / max(1, kyoku_n * 2),
        'champion_riichi_rate': h_ri / max(1, kyoku_n * 2),
        'champion_fuuro_rate': h_fu / max(1, kyoku_n * 2),
        'champion_avg_houjuu_pts': h_pts / max(1, h_de),
    }
    if chal_stats:
        res['engine'] = chal_stats
    return res


def run_arena(challenger, champion, tag, seeds=200, length=8, seed_start=150000,
              seed_key=0xC0FFEE, keep_logs=False, out=None):
    log_dir = os.path.join(B.ROOT, '.workbuddy', 'tmp', 'oppnet_search_logs_' + tag)
    if os.path.isdir(log_dir):
        shutil.rmtree(log_dir)
    os.makedirs(log_dir, exist_ok=True)
    env = TwoVsTwo(disable_progress_bar=True, log_dir=log_dir, length=length)
    t0 = time.time()
    env.py_vs_py(challenger, champion, (seed_start, seed_key), seeds)
    elapsed = time.time() - t0
    if hasattr(challenger, 'dump_stats'):
        try:
            challenger.dump_stats()
        except Exception:
            pass
    files = sorted(glob.glob(os.path.join(log_dir, '*.json.gz')))
    res = summarize(files, getattr(challenger, 'stats', None))
    res['tag'] = tag
    res['config'] = {'seeds': seeds, 'length': length, 'seed_start': seed_start,
                     'seed_key': seed_key}
    res['elapsed_s'] = round(elapsed, 1)
    res['games_per_s'] = round(len(files) / max(1e-6, elapsed), 3)
    out = out or os.path.join(B.CACHE, 'arena_%s.json' % tag)
    B.dump_json(res, out)
    print(json.dumps({k: v for k, v in res.items() if k not in ('per_seed_diff', 'engine')},
                     ensure_ascii=False, indent=1), flush=True)
    print('saved', out, flush=True)
    if not keep_logs:
        shutil.rmtree(log_dir, ignore_errors=True)
    return res
