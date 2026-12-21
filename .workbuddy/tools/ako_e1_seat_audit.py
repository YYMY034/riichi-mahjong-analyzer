import collections
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
LOGS = sys.argv[1]
DAYS = sys.argv[2].split(',') if len(sys.argv) > 2 else sorted(
    os.path.basename(p)[11:19] for p in glob.glob(os.path.join(LOGS, 'ako_record_*.jsonl')))
TSP = re.compile(r'^\[(?:\d{4}-\d{2}-\d{2} )?(\d{2}:\d{2}:\d{2})')


def load_log(day):
    p = os.path.join(LOGS, 'auto_debug_%s.log' % day)
    out = []
    if not os.path.exists(p):
        return out
    with open(p, encoding='utf-8', errors='replace') as f:
        for line in f:
            m = TSP.match(line)
            if m and '[AKO]' in line:
                out.append((m.group(1), line))
    return out


total = collections.Counter()
for day in DAYS:
    p = os.path.join(LOGS, 'ako_record_%s.jsonl' % day)
    if not os.path.exists(p):
        continue
    log = load_log(day)
    agg = collections.Counter()
    rows = []
    with open(p, encoding='utf-8') as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if line:
                rows.append((i, json.loads(line)))
    prev_ts = None
    for i, d in rows:
        rec = d.get('record') or []
        h = rec[0] if rec else {}
        if len(rec) >= 2 and h.get('type') == 'start_kyoku' and h.get('bakaze') == 'E' \
                and h.get('kyoku') == 1 and d.get('my_seat') is not None:
            own_t = sum(1 for e in rec[1:] if e.get('type') == 'tsumo' and e.get('actor') == 0)
            own_d = sum(1 for e in rec[1:] if e.get('type') == 'dahai' and e.get('actor') == 0)
            stale = h.get('oya') != (-int(d['my_seat'])) % 4
            kind = 'stale' if stale else 'ok'
            if prev_ts and d.get('ts'):
                t0, t1 = prev_ts[11:], d['ts'][11:]
                take = sum(1 for (t, l) in log if t0 < t <= t1 and '接管出牌' in l)
                agree = sum(1 for (t, l) in log if t0 < t <= t1 and '同意' in l)
            else:
                take = agree = -1
            agg[(kind, 'hands')] += 1
            agg[(kind, 'own_tsumo')] += own_t
            agg[(kind, 'own_dahai')] += own_d
            agg[(kind, 'take')] += max(0, take)
            agg[(kind, 'agree')] += max(0, agree)
            if take < 0:
                agg[(kind, 'nolog')] += 1
        prev_ts = d.get('ts') or prev_ts
    n_ok, n_st = agg[('ok', 'hands')], agg[('stale', 'hands')]
    print('%s  东1局 %d 局：座位正常 %d / 残留 %d (%.0f%%)' % (
        day, n_ok + n_st, n_ok, n_st, 100.0 * n_st / max(1, n_ok + n_st)))
    for kind, name in (('ok', '正常'), ('stale', '残留')):
        n = max(1, agg[(kind, 'hands')])
        print('    座位%s：%d 局  我方摸牌入记录 %.1f 张/局  akochan 接管 %d 次  同意 %d 次  （无日志窗 %d 局）' % (
            name, agg[(kind, 'hands')], agg[(kind, 'own_tsumo')] / n, agg[(kind, 'take')],
            agg[(kind, 'agree')], agg[(kind, 'nolog')]))
    for k, v in agg.items():
        total[k] += v
n_ok, n_st = total[('ok', 'hands')], total[('stale', 'hands')]
print('合计 东1局 %d 局：座位正常 %d / 残留 %d (%.0f%%)   接管 正常 %d / 残留 %d' % (
    n_ok + n_st, n_ok, n_st, 100.0 * n_st / max(1, n_ok + n_st),
    total[('ok', 'take')], total[('stale', 'take')]))
