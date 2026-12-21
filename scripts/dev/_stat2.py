# -*- coding: utf-8 -*-
import os, json, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
LOGD = os.path.join(BASE, 'logs')
OUT = os.path.join(BASE, '_stat2.txt')
L = []


def w(s):
    L.append(str(s))


try:
    fs = []
    for fn in os.listdir(LOGD):
        p = os.path.join(LOGD, fn)
        if os.path.isfile(p):
            st = os.stat(p)
            fs.append((st.st_mtime, st.st_size, fn))
    fs.sort(reverse=True)
    w('== LOGS n=%d ==' % len(fs))
    for mt, sz, fn in fs[:20]:
        w('%s %10d %s' % (datetime.datetime.fromtimestamp(mt).strftime('%m-%d_%H:%M'), sz, fn))
except Exception as e:
    w('LOGDIR_ERR %s' % e)


def stat_jsonl(p, name):
    recs = []
    try:
        with open(p, 'r', encoding='utf-8', errors='ignore') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    recs.append(json.loads(line))
                except Exception:
                    pass
    except Exception as e:
        w('READ_ERR %s %s' % (name, e))
        return
    w('== %s recs=%d ==' % (name, len(recs)))
    if not recs:
        return
    w('keys=%s' % ','.join(sorted(str(k) for k in recs[0].keys())))
    n = len(recs)
    win = sum(1 for r in recs if r.get('win'))
    rii = sum(1 for r in recs if r.get('riichi'))
    dea = sum(1 for r in recs if r.get('dealin'))
    ten = sum(1 for r in recs if r.get('tenpai'))
    delta = sum(int(r.get('delta') or 0) for r in recs)
    w('seat_avg: win=%.1f%% riichi=%.1f%% dealin=%.1f%% tenpai=%.1f%% delta_avg=%.0f'
      % (100.0 * win / n, 100.0 * rii / n, 100.0 * dea / n,
         100.0 * ten / n, delta / float(n)))
    hans = [int(r.get('han') or 0) for r in recs if r.get('win')]
    if hans:
        hs = sorted(hans)
        w('HAN n=%d avg=%.2f max=%d' % (len(hs), sum(hs) / float(len(hs)), hs[-1]))
        d = {}
        for h in hs:
            d[h] = d.get(h, 0) + 1
        for k in sorted(d):
            w('  han%d = %d (%.1f%%)' % (k, d[k], 100.0 * d[k] / len(hs)))
        w('  han<=2 = %.1f%%   han>=3 = %.1f%%   han>=4 = %.1f%%'
          % (100.0 * sum(1 for h in hs if h <= 2) / len(hs),
             100.0 * sum(1 for h in hs if h >= 3) / len(hs),
             100.0 * sum(1 for h in hs if h >= 4) / len(hs)))
        wavg = [int(r.get('delta') or 0) for r in recs if r.get('win')]
        if wavg:
            w('  win_delta_avg = %.0f' % (sum(wavg) / float(len(wavg))))
    modes = {}
    for r in recs:
        m = str(r.get('mode') or '-')
        modes[m] = modes.get(m, 0) + 1
    w('modes=%s' % modes)
    seeds = {}
    for r in recs:
        seeds.setdefault(r.get('seed'), []).append(r)
    w('seeds=%d' % len(seeds))
    ranks = []
    for s, rs in seeds.items():
        rs2 = sorted(rs, key=lambda r: -int(r.get('delta') or 0))
        for i, r in enumerate(rs2):
            ranks.append(i + 1)
    if ranks:
        w('avg_rank=%.3f  first=%.1f%%  fourth=%.1f%%'
          % (sum(ranks) / float(len(ranks)),
             100.0 * sum(1 for x in ranks if x == 1) / len(ranks),
             100.0 * sum(1 for x in ranks if x == 4) / len(ranks)))
    cut = int(n * 0.75)
    recent = recs[cut:]
    if recent:
        rw = sum(1 for r in recent if r.get('win'))
        rr = sum(1 for r in recent if r.get('riichi'))
        rh = [int(r.get('han') or 0) for r in recent if r.get('win')]
        w('recent_quarter: win=%.1f%% riichi=%.1f%% avghan=%.2f'
          % (100.0 * rw / len(recent), 100.0 * rr / len(recent),
             (sum(rh) / float(len(rh))) if rh else 0))


for jn in ('selfplay_games.jsonl', 'hanchan_ab_games.jsonl'):
    p = os.path.join(LOGD, jn)
    if os.path.exists(p):
        stat_jsonl(p, jn)

print('\n'.join(L))
print('DONE')
