import argparse
import collections
import glob
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'mortal'))
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))
sys.path.insert(0, ROOT)

import eval_lag_reads as elr
import lag_reader as lr
import mahjong_analyzer_complete as mac

SUIT_CN = {'万': 'm', '筒': 'p', '条': 's'}
HON_CN = {'东': 'E', '南': 'S', '西': 'W', '北': 'N',
          '白': 'P', '发': 'F', '中': 'C'}
WIND_CH = {0: 'east', 1: 'south', 2: 'west', 3: 'north'}

RE_WAIT_ITEM = re.compile(
    r'(上家|对家|下家)(\[已立直\])?(?:听牌率(\d+)%)?要(?:\([^)]*\))?[:：]\s*([^｜｜]+)')
RE_WAIT_TILE = re.compile(r'(\d[万筒条]|[东南西北白发中])\s*(\d+)%')
RE_WAITFULL = re.compile(r'\[WAITFULL\] (上家|对家|下家)\s+全表(\d+)张\s+前\d+: (.+)')
RE_WAITFULL_ITEM = re.compile(r'(\d[万筒条]|[东南西北白发中])(\d+)')
RE_LAYOUT_PART = re.compile(
    r'(上家|对家|下家)\[(east|south|west|north)\].*?河\[([^\]]*)\]')
RE_LOG_LINE = re.compile(r'^\[(\d\d):(\d\d):(\d\d)\.\d+\]\s?(.*)$')

ALL_TILES = []
for _s in ('m', 'p', 's'):
    for _n in range(1, 10):
        ALL_TILES.append('%d%s' % (_n, _s))
ALL_TILES.extend(['E', 'S', 'W', 'N', 'P', 'F', 'C'])


def cn_to_code(tok):
    tok = tok.strip()
    if not tok:
        return ''
    if tok in HON_CN:
        return HON_CN[tok]
    if len(tok) == 2 and tok[0] in '123456789' and tok[1] in SUIT_CN:
        return tok[0] + SUIT_CN[tok[1]]
    return ''


def code_to_cn(code):
    t = lr.norm_tile(code)
    if t in ('E', 'S', 'W', 'N', 'P', 'F', 'C'):
        return {'E': '东', 'S': '南', 'W': '西', 'N': '北',
                'P': '白', 'F': '发', 'C': '中'}[t]
    if len(t) == 2:
        return t[0] + {'m': '万', 'p': '筒', 's': '条'}.get(t[1], t[1])
    return t


def parse_layout(body):
    rivers = {}
    winds = {}
    for m in RE_LAYOUT_PART.finditer(body):
        rel, wind, seg = m.group(1), m.group(2), m.group(3)
        toks = [x.strip() for x in seg.split('·') if x.strip()]
        codes = tuple(cn_to_code(x) for x in toks)
        if any(not c for c in codes):
            return None, None
        rivers[rel] = codes
        winds[rel] = wind
    if not all(k in rivers for k in ('上家', '对家', '下家')):
        return None, None
    return ((rivers['上家'], rivers['对家'], rivers['下家']),
            (winds['上家'], winds['对家'], winds['下家']))


def _nearest(arr, x):
    if not arr:
        return None
    lo, hi = 0, len(arr)
    while lo < hi:
        mid = (lo + hi) // 2
        if arr[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    cand = []
    if lo < len(arr):
        cand.append(lo)
    if lo > 0:
        cand.append(lo - 1)
    return min(cand, key=lambda i: abs(arr[i] - x))


def parse_log(day_num, log_path):
    day_base = time.mktime((day_num // 10000, (day_num // 100) % 100,
                            day_num % 100, 0, 0, 0, 0, 0, -1))
    events = []
    tsec = 0
    prev = None
    for ln in open(log_path, encoding='utf-8', errors='replace'):
        m = RE_LOG_LINE.match(ln)
        if not m:
            continue
        h, mi, s, body = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
        t = h * 3600 + mi * 60 + s
        if prev is not None and t < prev - 3600:
            tsec += 86400
        prev = t
        ts = day_base + tsec + t
        if '[LAYOUT]' in body and '河[' in body:
            rv, ws = parse_layout(body)
            if rv is not None:
                events.append((ts, 'layout', rv, ws))
        elif '[WAIT]' in body and '要' in body:
            items = {}
            for it in RE_WAIT_ITEM.finditer(body):
                rel, rii, trate, tiles = it.groups()
                lst = []
                for t2, p2 in RE_WAIT_TILE.findall(tiles):
                    code = cn_to_code(t2)
                    if code:
                        lst.append((code, int(p2)))
                if lst:
                    items[rel] = {'riichi': bool(rii),
                                  'trate': int(trate) if trate else None,
                                  'tiles': lst}
            if items:
                events.append((ts, 'wait', items, None))
        elif '[WAITFULL]' in body:
            mw = RE_WAITFULL.search(body)
            if mw:
                tiles = [cn_to_code(x) for x, _ in
                         RE_WAITFULL_ITEM.findall(mw.group(3))]
                tiles = [x for x in tiles if x]
                if tiles:
                    events.append((ts, 'waitfull', (mw.group(1), tiles), None))
    layouts = [(i, e[0], e[2], e[3]) for i, e in enumerate(events)
               if e[1] == 'layout']
    if not layouts:
        return []
    lts = [x[1] for x in layouts]
    rows = []
    for i, e in enumerate(events):
        if e[1] != 'wait':
            continue
        ts = e[0]
        k = _nearest(lts, ts)
        if k is None or abs(lts[k] - ts) > 2.0:
            continue
        li, l_ts, rv, ws = layouts[k]
        wf = []
        for j in range(max(0, i - 10), min(len(events), i + 12)):
            if events[j][1] == 'waitfull' and abs(events[j][0] - ts) <= 2.0:
                wf.append(events[j][2])
        rows.append({'ts': ts, 'layout': rv, 'winds': ws, 'items': e[2],
                     'waitfull': wf})
    return rows


def load_index(paipu_dir):
    out = {}
    p = os.path.join(paipu_dir, 'index.jsonl')
    if not os.path.isfile(p):
        return out
    for l in open(p, encoding='utf-8'):
        l = l.strip()
        if not l:
            continue
        try:
            d = json.loads(l)
        except Exception:
            continue
        out[str(d.get('uuid') or '')] = d
    return out


def build_snapshots(evs):
    snaps = []
    hands = [[] for _ in range(4)]
    melds = [[] for _ in range(4)]
    discards = [[] for _ in range(4)]
    riichi = [False] * 4
    meta = {'bakaze': 'E', 'kyoku': 1, 'honba': 0, 'oya': 0}
    for idx, e in enumerate(evs):
        t = e.get('type')
        a = e.get('actor')
        if t == 'start_kyoku':
            hands = [[lr.norm_tile(x) for x in h] for h in e.get('tehais', [])]
            while len(hands) < 4:
                hands.append([])
            melds = [[] for _ in range(4)]
            discards = [[] for _ in range(4)]
            riichi = [False] * 4
            meta = {'bakaze': e.get('bakaze', 'E'),
                    'kyoku': int(e.get('kyoku', 1)),
                    'honba': int(e.get('honba', 0)),
                    'oya': int(e.get('oya', 0))}
            continue
        if t == 'tsumo':
            p = lr.norm_tile(e.get('pai'))
            if p and p != '?':
                hands[a].append(p)
        elif t == 'dahai':
            p = lr.norm_tile(e.get('pai'))
            if p in hands[a]:
                hands[a].remove(p)
            discards[a].append(p)
            nxt = None
            for j in range(idx + 1, len(evs)):
                nt = evs[j].get('type')
                if nt == 'reach_accepted':
                    continue
                nxt = evs[j]
                break
            next_tsumo_by = None
            if nxt is not None and nxt.get('type') == 'tsumo':
                try:
                    next_tsumo_by = int(nxt.get('actor'))
                except Exception:
                    next_tsumo_by = None
            snaps.append({
                'idx': idx, 'meta': dict(meta),
                'discard_seat': a, 'tile': p,
                'next_tsumo_by': next_tsumo_by,
                'hands': [list(h) for h in hands],
                'melds': [[dict(m) for m in ms] for ms in melds],
                'discards': [list(d) for d in discards],
                'riichi': list(riichi),
            })
        elif t in ('chi', 'pon'):
            cons = [lr.norm_tile(x) for x in (e.get('consumed') or [])]
            for x in cons:
                if x in hands[a]:
                    hands[a].remove(x)
            tile = lr.norm_tile(e.get('pai'))
            tgt = e.get('target')
            if tgt is not None:
                try:
                    tgt = int(tgt)
                    for k in range(len(discards[tgt]) - 1, -1, -1):
                        if discards[tgt][k] == tile:
                            del discards[tgt][k]
                            break
                except Exception:
                    pass
            melds[a].append({'tiles': cons + [tile], 'kind': t})
        elif t == 'daiminkan':
            cons = [lr.norm_tile(x) for x in (e.get('consumed') or [])]
            for x in cons:
                if x in hands[a]:
                    hands[a].remove(x)
            tile = lr.norm_tile(e.get('pai'))
            tgt = e.get('target')
            if tgt is not None:
                try:
                    tgt = int(tgt)
                    for k in range(len(discards[tgt]) - 1, -1, -1):
                        if discards[tgt][k] == tile:
                            del discards[tgt][k]
                            break
                except Exception:
                    pass
            melds[a].append({'tiles': cons + [tile], 'kind': 'minkan'})
        elif t == 'ankan':
            cons = [lr.norm_tile(x) for x in (e.get('consumed') or [])]
            for x in cons:
                if x in hands[a]:
                    hands[a].remove(x)
            melds[a].append({'tiles': cons, 'kind': 'ankan'})
        elif t == 'kakan':
            p = lr.norm_tile(e.get('pai'))
            if p in hands[a]:
                hands[a].remove(p)
            up = False
            for m in melds[a]:
                if m.get('kind') == 'pon' and lr.norm_tile((m.get('tiles') or [''])[0]) == p:
                    m['kind'] = 'kakan'
                    m['tiles'] = list(m.get('tiles')) + [p]
                    up = True
                    break
            if not up:
                melds[a].append({'tiles': [p, p, p, p], 'kind': 'kakan'})
        elif t == 'reach_accepted':
            riichi[a] = True
    return snaps


def load_day_snapshots(day_str, mjai_dir):
    snaps = []
    for fp in sorted(glob.glob(os.path.join(mjai_dir, day_str + '-*.mjson'))):
        try:
            evs = elr.load_mjson(fp)
            sn = build_snapshots(evs)
        except Exception:
            continue
        uuid = os.path.basename(fp)[:-6]
        for s in sn:
            snap = dict(s)
            snap['uuid'] = uuid
            snap['rivers'] = [tuple(x for x in d if x) for d in s['discards']]
            snaps.append(snap)
    return snaps


def fast_wait_set(snap, seat):
    hand = snap['hands'][seat]
    melds = snap['melds'][seat]
    equiv, _desc = elr.meld_equiv_and_desc(melds)
    base = list(hand) + list(equiv)
    if len(base) != 13:
        return None
    try:
        mt = [elr.to_mt(x) for x in base]
        if mac.WinProbabilityCalculator.calculate_shanten(mt) != 0:
            return set()
    except Exception:
        return None
    out = set()
    for tile in ALL_TILES:
        try:
            tiles = list(hand) + [tile] + list(equiv)
            if len(tiles) != 14:
                continue
            mt14 = [elr.to_mt(x) for x in tiles]
            if mac.WinProbabilityCalculator.calculate_shanten(mt14) != 0:
                continue
            if elr.is_wait_tile(seat, tile, snap):
                out.add(tile)
        except Exception:
            pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('days', nargs='*', default=['20261216'])
    ap.add_argument('--paipu-dir', default=os.path.join(ROOT, 'logs', 'paipu'))
    ap.add_argument('--mjai-dir', default=os.path.join(ROOT, 'logs', 'paipu', 'mjai'))
    ap.add_argument('--max-rows', type=int, default=0)
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    idx_map = load_index(args.paipu_dir)
    out_lines = []
    for day in args.days:
        day_num = int(day)
        day_str = day[2:]
        lpath = os.path.join(ROOT, 'logs', 'auto_debug_%s.log' % day)
        if not os.path.isfile(lpath):
            print('[%s] missing log' % day)
            continue
        snaps = load_day_snapshots(day_str, args.mjai_dir)
        if not snaps:
            print('[%s] no mjson' % day)
            continue
        key_idx = collections.defaultdict(list)
        for sn in snaps:
            rv = sn['rivers']
            for s in range(4):
                k = (rv[(s + 3) % 4], rv[(s + 2) % 4], rv[(s + 1) % 4])
                key_idx[k].append((sn, s))
        rows = parse_log(day_num, lpath)
        if args.max_rows and len(rows) > args.max_rows:
            rows = rows[:args.max_rows]
        print('[%s] snaps=%d keys=%d wait_rows=%d' % (
            day, len(snaps), len(key_idx), len(rows)))
        cache = {}
        stats = collections.Counter()
        buckets = collections.defaultdict(lambda: collections.Counter())
        examples = []
        t0 = time.time()
        for r in rows:
            cands = key_idx.get(r['layout'])
            if not cands:
                stats['no_match'] += 1
                continue
            ts = r['ts']
            pick = None
            amb = 0
            for sn, s in cands:
                _oya = int(sn['meta'].get('oya', 0) or 0)
                if r['winds'][0] != WIND_CH[(s + 3 - _oya) % 4]:
                    continue
                if r['winds'][1] != WIND_CH[(s + 2 - _oya) % 4]:
                    continue
                if r['winds'][2] != WIND_CH[(s + 1 - _oya) % 4]:
                    continue
                info = idx_map.get(sn['uuid']) or {}
                st = int(info.get('start_time', 0) or 0)
                et = int(info.get('end_time', 0) or 0)
                if st and et and not (st - 180 <= ts <= et + 180):
                    continue
                amb += 1
                if pick is None:
                    pick = (sn, s)
            if pick is None:
                stats['wind_or_time_miss'] += 1
                continue
            if amb > 1:
                stats['ambig'] += 1
            sn, my_s = pick
            stats['matched'] += 1
            wf_by_rel = {}
            for rel, tiles in r.get('waitfull') or []:
                wf_by_rel[rel] = tiles
            for rel, info in r['items'].items():
                d4 = {'下家': 1, '对家': 2, '上家': 3}[rel]
                opp = (my_s + d4) % 4
                ck = (sn['uuid'], sn['idx'], opp)
                if ck not in cache:
                    cache[ck] = fast_wait_set(sn, opp)
                W = cache[ck]
                if W is None:
                    stats['bad_wait'] += 1
                    continue
                preds = info['tiles']
                if not preds:
                    continue
                pred_codes = [c for c, _ in preds]
                grp = 'riichi' if (info['riichi'] or sn['riichi'][opp]) else 'normal'
                b = buckets[grp]
                b['rows'] += 1
                b['base'] += len(W) / 34.0
                if W:
                    b['tenpai_rows'] += 1
                    b['tenpai_tiles'] += len(pred_codes)
                    b['tenpai_base'] += len(W) / 34.0
                    hits = [c for c in pred_codes if c in W]
                    if hits:
                        b['hit_rows'] += 1
                    b['hit_tiles'] += len(hits)
                    if pred_codes[0] in W:
                        b['top1_hit'] += 1
                    b['recall_num'] += len(set(pred_codes) & W)
                    b['recall_den'] += len(W)
                    wf = wf_by_rel.get(rel)
                    if wf:
                        b['wf_rows'] += 1
                        if any(c in W for c in wf):
                            b['wf_hit'] += 1
                    if len(examples) < 10:
                        examples.append((day, rel, grp,
                                         [(c, code_to_cn(c)) for c in pred_codes],
                                         [code_to_cn(c) for c in sorted(W)],
                                         info.get('trate')))
                else:
                    b['nontenpai_rows'] += 1
        print('[%s] stats %s unique_wait=%d elapsed=%.1fs' % (
            day, dict(stats), len(cache), time.time() - t0))
        for grp in ('normal', 'riichi'):
            b = buckets.get(grp)
            if not b or not b['tenpai_rows']:
                continue
            n = b['tenpai_rows']
            base_pct = 100.0 * b['tenpai_base'] / n
            hit_pct = 100.0 * b['hit_rows'] / n
            lift = (hit_pct / base_pct) if base_pct else 0.0
            line = ('%s %s tenpai=%d hit=%d(%.1f%%) base=%.1f%% lift=%.2fx '
                    'top1=%.1f%% tile_prec=%.1f%% recall=%.1f%% nontenpai=%d' % (
                        day, grp, n, b['hit_rows'], hit_pct, base_pct, lift,
                        100.0 * b['top1_hit'] / n,
                        100.0 * b['hit_tiles'] / max(1, b['tenpai_tiles']),
                        100.0 * b['recall_num'] / max(1, b['recall_den']),
                        b['nontenpai_rows']))
            out_lines.append(line)
            print('  ' + line)
            if b.get('wf_rows'):
                line2 = '%s %s waitfull_top8 hit=%d/%d(%.1f%%)' % (
                    day, grp, b['wf_hit'], b['wf_rows'],
                    100.0 * b['wf_hit'] / b['wf_rows'])
                out_lines.append(line2)
                print('  ' + line2)
        for ex in examples:
            print('   ex', ex)
    if args.out:
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        with open(args.out, 'w', encoding='utf-8') as f:
            f.write('\n'.join(out_lines) + '\n')
        print('saved', args.out)


if __name__ == '__main__':
    main()
