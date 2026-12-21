import argparse
import collections
import glob
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for _p in (ROOT, HERE, os.path.join(ROOT, '.workbuddy', 'tools'),
           os.path.join(HERE, 'oppnet_search')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import eval_lag_reads as ev
import lag_reader as lr
import mahjong_analyzer_complete as mac
import shanten as SH

TILE_SET = set([str(n) + s for s in 'mps' for n in range(1, 10)]) | set('ESWNPFC')
HONOR_SET = set('ESWNPFC')
SUIT_BASE = {'m': 0, 'p': 9, 's': 18}
ABS_EDGES = [0.0, 0.25, 0.40, 0.60, 0.90, 1.30, 1.80, 2.50, 3.50, 1e9]
ABS_LABELS = ['<0.25', '0.25-0.40', '0.40-0.60', '0.60-0.90', '0.90-1.30',
              '1.30-1.80', '1.80-2.50', '2.50-3.50', '>=3.50']
REL_EDGES = [-1e9, -0.25, 0.0, 0.15, 0.35, 0.60, 1.00, 1.60, 2.60, 1e9]
REL_LABELS = ['<-0.25', '-0.25-0.00', '0.00-0.15', '0.15-0.35', '0.35-0.60',
              '0.60-1.00', '1.00-1.60', '1.60-2.60', '>=2.60']
THR_INST_GRID = (0.30, 0.40, 0.50, 0.60)
THR_LAG_GRID = (0.80, 1.00, 1.20, 1.50, 1.80)
CRIT_GAP = 0.35


def nt(t):
    return lr.norm_tile(t)


def is_tile(x):
    return nt(x) in TILE_SET


def is_honor_tile(t):
    return nt(t) in HONOR_SET


def pct(a, n):
    if not n:
        return None
    return round(100.0 * a / n, 2)


def ratio(a, n):
    if not n:
        return None
    return round(float(a) / n, 6)


def quantile(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    k = (len(s) - 1) * q
    f = int(math.floor(k))
    c = int(math.ceil(k))
    if f == c:
        return round(float(s[f]), 4)
    return round(float(s[f] + (s[c] - s[f]) * (k - f)), 4)


def counts34(tiles):
    c = [0] * 34
    for x in tiles:
        t = nt(x)
        if t in HONOR_SET:
            c[27 + 'ESWNPFC'.index(t)] += 1
        elif len(t) == 2 and t[1] in SUIT_BASE and t[0] in '123456789':
            c[SUIT_BASE[t[1]] + int(t[0]) - 1] += 1
    return c


def rec_key(r):
    try:
        k = int(r.get('kyoku') or 0)
    except Exception:
        k = 0
    try:
        h = int(r.get('honba') or 0)
    except Exception:
        h = 0
    return (str(r.get('bakaze') or ''), k, h)


def snap_key(sn):
    m = sn['meta']
    return (str(m.get('bakaze') or ''), int(m.get('kyoku') or 0),
            int(m.get('honba') or 0))


def ron_detail(snap, seat, tile):
    hand = list(snap['hands'][seat])
    melds = list(snap['melds'][seat])
    equiv, desc = ev.meld_equiv_and_desc(melds)
    tiles = list(hand) + [nt(tile)] + list(equiv)
    if len(tiles) != 14:
        return (False, 0)
    try:
        detail = mac.YakuAnalyzer.analyze_yaku_detail(
            [ev.to_mt(x) for x in tiles], winning_tile=ev.to_mt(tile),
            is_menzen=ev.is_menzen(melds),
            is_richi=bool(snap['riichi'][seat]),
            is_tsumo=False,
            round_wind=ev.rw_num(snap['meta'].get('bakaze')),
            seat_wind=ev.sw_num(seat, snap['meta'].get('oya', 0)),
            melds=desc)
    except Exception:
        return (False, 0)
    if not detail.get('is_win_form'):
        return (False, 0)
    if not snap['riichi'][seat]:
        if int(detail.get('total_han') or 0) <= 0 and int(detail.get('yakuman') or 0) <= 0:
            return (False, 0)
    sc = detail.get('score') or {}
    try:
        val = int(sc.get('ron') or 0)
    except Exception:
        val = 0
    return (True, val)


def ron_any(snap, actor_seat, tile, cache=None):
    t = nt(tile)
    key = (int(snap['idx']), int(actor_seat), t)
    if cache is not None and key in cache:
        return cache[key]
    res = (False, 0, -1)
    for s in range(4):
        if s == actor_seat:
            continue
        if t in snap['discards'][s]:
            continue
        ok, val = ron_detail(snap, s, t)
        if ok:
            res = (True, val, s)
            break
    if cache is not None:
        cache[key] = res
    return res


def truth_calls(snap, tile, cache=None):
    t = nt(tile)
    d = int(snap['discard_seat'])
    pon_kan = False
    for s in range(4):
        if s == d or snap['riichi'][s]:
            continue
        if len(snap['melds'][s]) >= 4:
            continue
        if sum(1 for x in snap['hands'][s] if nt(x) == t) >= 2:
            pon_kan = True
            break
    shimo_chi = False
    if lr.is_suited(t):
        sh = (d + 1) % 4
        if not snap['riichi'][sh] and len(snap['melds'][sh]) < 4:
            for shape in lr.chi_shapes(t):
                if ev.hand_has_shape(snap['hands'][sh], shape):
                    shimo_chi = True
                    break
    any_call = pon_kan or shimo_chi
    return {'any_call': any_call, 'pon_kan': pon_kan,
            'shimo_chi': shimo_chi,
            'opp_ron': ron_any(snap, d, t, cache)[0]}


def load_game_index(u, mjai_dirs):
    path = None
    for d in mjai_dirs:
        if not d:
            continue
        p = os.path.join(d, u + '.mjson')
        if os.path.isfile(p):
            path = p
            break
    if path is None:
        return None
    try:
        evs = ev.load_mjson(path)
        snaps = ev.build_discard_snapshots(evs)
    except Exception:
        return None
    counters = collections.defaultdict(int)
    entries = []
    by_key = {}
    for gi, sn in enumerate(snaps):
        K = snap_key(sn)
        counters[K] += 1
        seq = counters[K]
        e = {'gi': gi, 'snap': sn, 'K': K, 'seq': seq, 'is_riichi_decl': False}
        entries.append(e)
        by_key[(K, seq)] = e
    ev_idx_gi = {}
    for gi, sn in enumerate(snaps):
        ev_idx_gi[sn['idx']] = gi
    decl_seq = {}
    for i, e in enumerate(evs):
        if e.get('type') == 'reach':
            try:
                a = int(e.get('actor', -1))
            except Exception:
                a = -1
            for j in range(i + 1, min(i + 4, len(evs))):
                if evs[j].get('type') == 'dahai' and int(evs[j].get('actor', -1)) == a:
                    gi = ev_idx_gi.get(j)
                    if gi is not None:
                        ent = entries[gi]
                        ent['is_riichi_decl'] = True
                        decl_seq[(ent['K'], a)] = ent['seq']
                    break
    return {'uuid': u, 'path': path, 'evs': evs, 'entries': entries,
            'by_key': by_key, 'K_set': set(counters.keys()),
            'decl_seq': decl_seq, 'ev_idx_gi': ev_idx_gi,
            'entries_by_K': {K: [e for e in entries if e['K'] == K] for K in counters}}


def align_records(recs, mjai_dirs):
    loaded = {}
    miss = set()
    out = []
    reasons = collections.Counter()
    for r in recs:
        u = str(r.get('game_uuid') or '')
        if not u:
            reasons['empty_uuid'] += 1
            out.append({'rec': r, 'game': None, 'entry': None, 'fail': 'empty_uuid'})
            continue
        if u not in loaded and u not in miss:
            gi = load_game_index(u, mjai_dirs)
            if gi is None:
                miss.add(u)
            else:
                loaded[u] = gi
        gi = loaded.get(u)
        if gi is None:
            reasons['no_mjson_game'] += 1
            out.append({'rec': r, 'game': None, 'entry': None, 'fail': 'no_mjson_game'})
            continue
        K = rec_key(r)
        try:
            seq = int(r.get('discard_idx') or 0)
        except Exception:
            seq = 0
        if K not in gi['K_set']:
            reasons['no_kyoku'] += 1
            out.append({'rec': r, 'game': gi, 'entry': None, 'fail': 'no_kyoku'})
            continue
        if seq <= 0:
            reasons['bad_idx'] += 1
            out.append({'rec': r, 'game': gi, 'entry': None, 'fail': 'bad_idx'})
            continue
        ent = gi['by_key'].get((K, seq))
        if ent is None:
            reasons['seq_out_of_range'] += 1
            out.append({'rec': r, 'game': gi, 'entry': None, 'fail': 'seq_out_of_range'})
            continue
        try:
            dseat = int(r.get('discard_seat'))
        except Exception:
            dseat = -1
        if int(ent['snap']['discard_seat']) != dseat:
            reasons['seat_mismatch'] += 1
            out.append({'rec': r, 'game': gi, 'entry': None, 'fail': 'seat_mismatch'})
            continue
        if nt(ent['snap']['tile']) != nt(r.get('tile')):
            reasons['tile_mismatch'] += 1
            out.append({'rec': r, 'game': gi, 'entry': None, 'fail': 'tile_mismatch'})
            continue
        out.append({'rec': r, 'game': gi, 'entry': ent, 'fail': None})
    return out, dict(reasons), loaded


def valid_deal_dt(r):
    if r.get('next_ev') != 'deal':
        return None
    dt = r.get('dt')
    if dt is None:
        return None
    try:
        dt = float(dt)
    except Exception:
        return None
    if not (0.0 <= dt <= 15.0):
        return None
    if bool(r.get('my_had_op')):
        return None
    return dt


def bucket_index(x, edges):
    for i in range(len(edges) - 1):
        if edges[i] <= x < edges[i + 1]:
            return i
    return len(edges) - 2


def _sub_stats(S):
    n = len(S)
    return {'n': n,
            'any_call': sum(1 for x in S if x['any_call']),
            'pon_kan': sum(1 for x in S if x['pon_kan']),
            'shimo_chi': sum(1 for x in S if x['shimo_chi']),
            'opp_ron': sum(1 for x in S if x['opp_ron'])}


def bucket_rows(items, edges, labels, key_fn):
    rows = []
    for b in range(len(labels)):
        S = [x for x in items if bucket_index(key_fn(x), edges) == b]
        st = _sub_stats(S)
        hon = [x for x in S if x['honor']]
        sui = [x for x in S if not x['honor']]
        sh = _sub_stats(hon)
        ss = _sub_stats(sui)
        rows.append({
            'bucket': labels[b], 'n': st['n'],
            'any_call_pct': pct(st['any_call'], st['n']),
            'pon_kan_pct': pct(st['pon_kan'], st['n']),
            'shimo_chi_pct': pct(st['shimo_chi'], st['n']),
            'opp_ron_pct': pct(st['opp_ron'], st['n']),
            'honor_n': sh['n'],
            'honor_npv_pct': pct(sh['n'] - sh['any_call'], sh['n']),
            'honor_pon_kan_pct': pct(sh['pon_kan'], sh['n']),
            'suited_n': ss['n'],
            'suited_any_call_pct': pct(ss['any_call'], ss['n']),
            'suited_pon_kan_pct': pct(ss['pon_kan'], ss['n']),
            'suited_shimo_chi_pct': pct(ss['shimo_chi'], ss['n']),
            '_raw': {'all': st, 'honor': sh, 'suited': ss},
        })
    return rows


def table2_rows(items):
    rows = []
    specs = [(('%0.2f' % thr), (lambda x, t=thr: x['dt'] < t)) for thr in THR_INST_GRID]
    specs.append(('t_base+0.15', lambda x: x['rel'] < 0.15))
    for name, cond in specs:
        inst = [x for x in items if cond(x)]
        n = len(inst)
        hon = [x for x in inst if x['honor']]
        sui = [x for x in inst if not x['honor']]
        pos = [x for x in items if x['any_call']]
        row = {
            'thr': name, 'n_inst': n,
            'npv_any_pct': pct(sum(1 for x in inst if not x['any_call']), n),
            'honor_n': len(hon),
            'honor_npv_pct': pct(sum(1 for x in hon if not x['any_call']), len(hon)),
            'honor_no_pair_pct': pct(sum(1 for x in hon if not x['pon_kan']), len(hon)),
            'suited_n': len(sui),
            'suited_npv_pct': pct(sum(1 for x in sui if not x['any_call']), len(sui)),
            'n_any_call': len(pos),
            'miss_any_pct': pct(sum(1 for x in pos if cond(x)), len(pos)),
        }
        for cname, cfn in (
                ('pon_honor', lambda x: x['honor'] and x['pon_kan']),
                ('pon_suited', lambda x: (not x['honor']) and x['pon_kan']),
                ('chi_suited', lambda x: (not x['honor']) and x['shimo_chi'])):
            sub = [x for x in items if cfn(x)]
            row['n_' + cname] = len(sub)
            row['miss_' + cname + '_pct'] = pct(sum(1 for x in sub if cond(x)), len(sub))
        rows.append(row)
    return rows


def table3_rows(items):
    rows = []
    variants = [('全量', items),
                ('排除2.5-3.5s噪声带', [x for x in items if not (2.5 <= x['dt'] < 3.5)])]
    for vname, pop in variants:
        pos = [x for x in pop if x['any_call']]
        for thr in THR_LAG_GRID:
            pred = [x for x in pop if x['dt'] >= thr]
            tp = sum(1 for x in pred if x['any_call'])
            pr = float(tp) / len(pred) if pred else None
            rc = float(tp) / len(pos) if pos else None
            f1 = (2 * pr * rc / (pr + rc)) if (pr is not None and rc is not None and (pr + rc) > 0) else None
            rows.append({
                'variant': vname, 'thr': thr, 'n_pop': len(pop), 'n_pos': len(pos),
                'n_pred': len(pred), 'tp': tp,
                'precision_pct': round(100.0 * pr, 2) if pr is not None else None,
                'recall_pct': round(100.0 * rc, 2) if rc is not None else None,
                'f1': round(f1, 4) if f1 is not None else None,
            })
    return rows


def pop_metrics(pop, inst_thr, lag_thr):
    n = len(pop)
    if not n:
        return {'n': 0}
    ds = [x['dt'] for x in pop]
    pred = [x for x in pop if x['dt'] >= lag_thr]
    inst = [x for x in pop if x['dt'] < inst_thr]
    pos = [x for x in pop if x['any_call']]
    tp = sum(1 for x in pred if x['any_call'])
    return {
        'n': n, 'mean': round(sum(ds) / n, 4),
        'p10': quantile(ds, 0.10), 'p25': quantile(ds, 0.25),
        'p50': quantile(ds, 0.50), 'p75': quantile(ds, 0.75),
        'p90': quantile(ds, 0.90),
        'instant_rate_pct': pct(len(inst), n),
        'lag_rate_pct': pct(len(pred), n),
        'p_any_call_pct': pct(len(pos), n),
        'npv_inst_pct': pct(sum(1 for x in inst if not x['any_call']), len(inst)),
        'n_inst': len(inst),
        'n_pred': len(pred),
        'precision_lag_pct': pct(tp, len(pred)),
        'recall_lag_pct': pct(tp, len(pos)),
    }


def pick_thresholds(t2, t3):
    lag_thr = None
    best_f1 = -1.0
    for r in t3:
        if r['variant'] != '全量':
            continue
        if r['n_pop'] == 0 or r['f1'] is None:
            continue
        if r['f1'] > best_f1:
            best_f1 = r['f1']
            lag_thr = float(r['thr'])
    inst_thr = None
    cands = []
    for r in t2:
        if r['thr'] == 't_base+0.15' or r['n_inst'] == 0 or r['npv_any_pct'] is None:
            continue
        cands.append(r)
    if cands:
        mx = max(r['npv_any_pct'] for r in cands)
        near = [r for r in cands if r['npv_any_pct'] >= mx - 3.0]
        inst_thr = float(max(near, key=lambda r: float(r['thr']))['thr'])
    return (inst_thr if inst_thr is not None else 0.40,
            lag_thr if lag_thr is not None else 1.00)


def classify_tile(tile, prior, lag_thr, inst_thr):
    t = nt(tile)
    has_inst = False
    for r in prior:
        if r['t'] == t:
            if r['dt'] >= lag_thr:
                return 'lagged'
            if r['dt'] < inst_thr:
                has_inst = True
    return 'instant_only' if has_inst else 'unseen'


def load_mortal_runtime(weights):
    import torch
    for _p in (os.path.join(HERE, 'lib'), os.path.join(HERE, 'vendored'),
               os.path.join(HERE, 'lab')):
        if _p not in sys.path:
            sys.path.insert(0, _p)
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import mortal_table as MT
    torch.set_num_threads(4)
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    eng = MT.load_engine(weights, device)
    return MT, eng


def run_mortal_rows(MT, eng, evs, my):
    from libriichi.mjai import Bot
    rows = {}
    bot = Bot(eng, my)
    pending = None
    for idx, e in enumerate(evs):
        t = e.get('type')
        if t == 'start_game':
            try:
                bot.react(json.dumps({'type': 'start_game'}))
            except Exception:
                pass
            continue
        if t in ('hora', 'ryukyoku'):
            continue
        try:
            r = bot.react(json.dumps(e, ensure_ascii=False))
        except Exception:
            r = None
        if r:
            try:
                pending = json.loads(r)
            except Exception:
                pending = None
        if t == 'dahai' and int(e.get('actor', -1)) == my:
            actual = nt(e.get('pai'))
            top = MT.top_moves((pending or {}).get('meta'))
            rows[idx] = {'seat': my, 'actual': actual, 'top': top,
                         'mortal_type': (pending or {}).get('type')}
            pending = None
    return rows


def load_table_rows(path):
    by = collections.defaultdict(list)
    if path and os.path.isfile(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                by[str(r.get('uuid') or '')].append(r)
    return by


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', default='')
    ap.add_argument('--out', default=os.path.join(HERE, 'eval', 'dt_shadow_report.md'))
    ap.add_argument('--json-out', default='')
    ap.add_argument('--logs-dir', default=os.path.join(ROOT, 'logs'))
    ap.add_argument('--mjai-dir', default='')
    ap.add_argument('--paipu-dir', default=os.path.join(ROOT, 'logs', 'paipu'))
    ap.add_argument('--mortal-table', default='')
    ap.add_argument('--run-mortal', action='store_true')
    ap.add_argument('--weights', default=os.path.join(HERE, 'weights', 's42-inference.pth'))
    ap.add_argument('--lag-thr', type=float, default=None)
    ap.add_argument('--inst-thr', type=float, default=None)
    ap.add_argument('--crit-gap', type=float, default=CRIT_GAP)
    ap.add_argument('--top', type=int, default=10)
    args = ap.parse_args()
    t0 = time.time()
    days = [x.strip() for x in str(args.days or '').split(',') if x.strip()]
    if days:
        files = [os.path.join(args.logs_dir, 'dt_shadow_%s.jsonl' % d) for d in days]
        files = [p for p in files if os.path.isfile(p)]
    else:
        files = sorted(glob.glob(os.path.join(args.logs_dir, 'dt_shadow_*.jsonl')))
    recs = []
    for fp in files:
        with open(fp, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    recs.append(json.loads(line))
                except Exception:
                    pass
    mjai_dirs = [d for d in (args.mjai_dir, args.paipu_dir) if d]
    table_path = args.mortal_table or os.path.join(args.paipu_dir, 'mortal_table.jsonl')
    table_rows = load_table_rows(table_path)
    aligned, reasons, games = align_records(recs, mjai_dirs)
    n_aligned = sum(1 for a in aligned if a['fail'] is None)
    by_next = collections.Counter(str(r.get('next_ev')) for r in recs)
    ron_cache = {}
    main_items = []
    self_items = []
    had_op_n = 0
    for a in aligned:
        if a['fail'] is not None:
            continue
        r = a['rec']
        dt = valid_deal_dt(r)
        if dt is None:
            continue
        if bool(r.get('is_self')):
            bucket = self_items
        else:
            bucket = main_items
        snap = a['entry']['snap']
        tile = nt(r.get('tile'))
        tr = truth_calls(snap, tile, ron_cache)
        try:
            tb = float(r.get('t_base')) if r.get('t_base') is not None else None
        except Exception:
            tb = None
        item = {'dt': dt, 't_base': tb, 'rel': (dt - tb) if tb is not None else 0.0,
                'honor': is_honor_tile(tile), 'tile': tile, 'uuid': a['game']['uuid'],
                'any_call': tr['any_call'], 'pon_kan': tr['pon_kan'],
                'shimo_chi': tr['shimo_chi'], 'opp_ron': tr['opp_ron']}
        bucket.append(item)
    had_op_n = sum(1 for r in recs if r.get('next_ev') == 'deal'
                   and r.get('dt') is not None and bool(r.get('my_had_op')))
    b_abs_main = bucket_rows(main_items, ABS_EDGES, ABS_LABELS, lambda x: x['dt'])
    b_rel_main = bucket_rows(main_items, REL_EDGES, REL_LABELS, lambda x: x['rel'])
    b_abs_self = bucket_rows(self_items, ABS_EDGES, ABS_LABELS, lambda x: x['dt'])
    b_rel_self = bucket_rows(self_items, REL_EDGES, REL_LABELS, lambda x: x['rel'])
    t2 = table2_rows(main_items)
    t3 = table3_rows(main_items)
    auto_inst, auto_lag = pick_thresholds(t2, t3)
    inst_thr = args.inst_thr if args.inst_thr is not None else auto_inst
    lag_thr = args.lag_thr if args.lag_thr is not None else auto_lag
    t4 = [dict(pop_metrics(main_items, inst_thr, lag_thr), pop='对手出牌(主)'),
          dict(pop_metrics(self_items, inst_thr, lag_thr), pop='自出牌(对照)')]
    layer1 = {'n_main': len(main_items), 'n_self': len(self_items),
              'n_had_op_excluded': had_op_n,
              'abs_main': b_abs_main, 'rel_main': b_rel_main,
              'abs_self': b_abs_self, 'rel_self': b_rel_self,
              'table2': t2, 'table3': t3, 'table4': t4,
              'inst_thr': inst_thr, 'lag_thr': lag_thr,
              'inst_thr_auto': auto_inst, 'lag_thr_auto': auto_lag}
    layer2 = run_layer2(aligned, table_rows, args, ron_cache, inst_thr, lag_thr)
    report = {
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'days': days, 'dt_shadow_files': [os.path.basename(x) for x in files],
        'n_records': len(recs), 'by_next_ev': dict(by_next),
        'n_aligned': n_aligned,
        'align_rate_pct': pct(n_aligned, len(recs)),
        'align_fail_reasons': reasons,
        'n_games_in_records': len(set(str(r.get('game_uuid') or '') for r in recs)),
        'n_games_matched': len(games),
        'args': {'logs_dir': args.logs_dir, 'mjai_dirs': mjai_dirs,
                 'mortal_table': table_path, 'run_mortal': bool(args.run_mortal),
                 'crit_gap': args.crit_gap,
                 'inst_thr_cli': args.inst_thr, 'lag_thr_cli': args.lag_thr},
        'layer1': layer1, 'layer2': layer2,
        'elapsed_s': round(time.time() - t0, 1),
    }
    report['summary'] = build_summary(report)
    json_out = args.json_out
    if not json_out:
        json_out = (args.out[:-3] + '.json') if args.out.lower().endswith('.md') else (args.out + '.json')
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(json_out, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    md = render_md(report, args.top)
    with open(args.out, 'w', encoding='utf-8') as f:
        f.write(md)
    sys.stderr.write('[dt_shadow] records=%d aligned=%d main=%d self=%d md=%s json=%s\n' % (
        len(recs), n_aligned, len(main_items), len(self_items), args.out, json_out))


def run_layer2(aligned, table_rows, args, ron_cache, inst_thr, lag_thr):
    my_seat_by_game = {}
    sig_by_game_K = collections.defaultdict(lambda: collections.defaultdict(list))
    game_by_u = {}
    for a in aligned:
        if a['fail'] is not None:
            continue
        r = a['rec']
        u = a['game']['uuid']
        game_by_u[u] = a['game']
        try:
            ms = int(r.get('my_seat'))
        except Exception:
            ms = -1
        if ms >= 0:
            my_seat_by_game.setdefault(u, ms)
        if not bool(r.get('is_self')) and not bool(r.get('my_had_op')) \
                and r.get('next_ev') == 'deal' and r.get('dt') is not None:
            try:
                dtv = float(r.get('dt'))
            except Exception:
                dtv = None
            if dtv is not None and 0.0 <= dtv <= 15.0:
                try:
                    idx = int(r.get('discard_idx') or 0)
                except Exception:
                    idx = 0
                sig_by_game_K[u][rec_key(r)].append(
                    {'idx': idx, 't': nt(r.get('tile')), 'dt': dtv})
    for u in sig_by_game_K:
        for K in sig_by_game_K[u]:
            sig_by_game_K[u][K].sort(key=lambda x: x['idx'])
    eng = None
    MT = None
    if args.run_mortal:
        MT, eng = load_mortal_runtime(args.weights)
    class_risk = {c: {'n': 0, 'n_risky': 0, 'n_riichi': 0, 'n_risky_riichi': 0,
                      'n_tenpai': 0, 'n_risky_tenpai': 0}
                  for c in ('lagged', 'instant_only', 'unseen')}
    all_tiles = {'n': 0, 'n_risky': 0}
    rslice = {'riichi_lag_before_decl': {'n': 0, 'n_risky': 0},
              'instant_only': {'n': 0, 'n_risky': 0},
              'lagged_other': {'n': 0, 'n_risky': 0}}
    crit = {'n_decisions': 0, 'n_games': 0, 'n_critical': 0, 'n_triggers': 0,
            'n_lag_top1': 0, 'n_inst_top1': 0, 'n_agree_top1': 0,
            'n_actual_lag': 0, 'n_actual_inst': 0,
            'ron_lag_true': 0, 'ron_inst_true': 0, 'both_true': 0, 'neither_true': 0,
            'n_switch': 0, 'sw_ron_lag_true': 0, 'sw_ron_inst_true': 0,
            'avoid_dealin': 0, 'saved_points': 0, 'new_dealin': 0,
            'new_loss_points': 0, 'shanten_worse': 0, 'tenpai_break': 0,
            'shanten_delta_sum': 0, 'q_loss_sum': 0.0,
            'top_not_in_hand': 0, 'non_tile_top': 0, 'row_mismatch': 0,
            'games_from_table': 0, 'games_from_mortal': 0, 'cases': []}
    n_dec_games = set()
    for u, gi in game_by_u.items():
        my = my_seat_by_game.get(u)
        if my is None:
            continue
        entries = gi['entries']
        my_rows = None
        rows_u = table_rows.get(u)
        if rows_u is not None and len(rows_u) == len(entries):
            my_rows = {}
            for ent in entries:
                row = rows_u[ent['gi']]
                if int(row.get('seat', -1)) == my:
                    my_rows[ent['gi']] = row
            crit['games_from_table'] += 1
        elif args.run_mortal and eng is not None:
            mrows = run_mortal_rows(MT, eng, gi['evs'], my)
            my_rows = {}
            for ev_idx, row in mrows.items():
                gidx = gi['ev_idx_gi'].get(ev_idx)
                if gidx is not None:
                    my_rows[gidx] = row
            crit['games_from_mortal'] += 1
        sigK = sig_by_game_K.get(u, {})
        for ent in entries:
            snap = ent['snap']
            if int(snap['discard_seat']) != my:
                continue
            if ent['is_riichi_decl']:
                continue
            K = ent['K']
            seq = ent['seq']
            hand_before = [nt(x) for x in snap['hands'][my]] + [nt(snap['tile'])]
            cands = []
            seen_c = set()
            for x in hand_before:
                if x not in seen_c:
                    seen_c.add(x)
                    cands.append(x)
            if not cands:
                continue
            prior = [x for x in sigK.get(K, []) if x['idx'] < seq]
            classes = {t: classify_tile(t, prior, lag_thr, inst_thr) for t in cands}
            risky = {t: ron_any(snap, my, t, ron_cache)[0] for t in cands}
            opp_riichi = any(snap['riichi'][s] for s in range(4) if s != my)
            opp_tenpai = False
            for s in range(4):
                if s == my:
                    continue
                if SH.shanten(counts34(snap['hands'][s]), len(snap['melds'][s])) == 0:
                    opp_tenpai = True
                    break
            for t in cands:
                c = classes[t]
                rk = risky[t]
                cr = class_risk[c]
                cr['n'] += 1
                all_tiles['n'] += 1
                if rk:
                    cr['n_risky'] += 1
                    all_tiles['n_risky'] += 1
                if opp_riichi:
                    cr['n_riichi'] += 1
                    if rk:
                        cr['n_risky_riichi'] += 1
                if opp_tenpai:
                    cr['n_tenpai'] += 1
                    if rk:
                        cr['n_risky_tenpai'] += 1
            if opp_riichi:
                riichi_seats = [s for s in range(4) if s != my and snap['riichi'][s]]
                entriesK = gi['entries_by_K'].get(K, [])
                for t in cands:
                    c = classes[t]
                    if c == 'instant_only':
                        rslice['instant_only']['n'] += 1
                        if risky[t]:
                            rslice['instant_only']['n_risky'] += 1
                    elif c == 'lagged':
                        rslice['lagged_other']['n'] += 1
                        if risky[t]:
                            rslice['lagged_other']['n_risky'] += 1
                    inA = False
                    for s in riichi_seats:
                        ds = gi['decl_seq'].get((K, s))
                        if ds is None:
                            continue
                        has_lag_before = any(x['t'] == t and x['dt'] >= lag_thr and x['idx'] < ds
                                             for x in sigK.get(K, []))
                        if not has_lag_before:
                            continue
                        discarded_after = any(
                            int(e2['snap']['discard_seat']) == s and e2['seq'] > ds
                            and nt(e2['snap']['tile']) == t for e2 in entriesK)
                        if not discarded_after:
                            inA = True
                            break
                    if inA:
                        rslice['riichi_lag_before_decl']['n'] += 1
                        if risky[t]:
                            rslice['riichi_lag_before_decl']['n_risky'] += 1
            row = my_rows.get(ent['gi']) if my_rows is not None else None
            if row is None:
                continue
            n_dec_games.add(u)
            crit['n_decisions'] += 1
            if int(row.get('seat', -1)) != my or nt(row.get('actual')) != snap['tile']:
                crit['row_mismatch'] += 1
                continue
            top = row.get('top') or []
            if len(top) < 2:
                continue
            t1 = nt(top[0][0])
            t2t = nt(top[1][0])
            if not is_tile(t1) or not is_tile(t2t):
                crit['non_tile_top'] += 1
                continue
            try:
                q1 = float(top[0][1])
                q2 = float(top[1][1])
            except Exception:
                continue
            qg = q1 - q2
            if qg >= args.crit_gap:
                continue
            crit['n_critical'] += 1
            if t1 == t2t:
                continue
            if t1 not in classes or t2t not in classes:
                crit['top_not_in_hand'] += 1
                continue
            c1 = classes[t1]
            c2 = classes[t2t]
            if c1 == 'lagged' and c2 == 'instant_only':
                lag_t, inst_t = t1, t2t
            elif c1 == 'instant_only' and c2 == 'lagged':
                lag_t, inst_t = t2t, t1
            else:
                continue
            crit['n_triggers'] += 1
            rl = ron_any(snap, my, lag_t, ron_cache)
            ri = ron_any(snap, my, inst_t, ron_cache)
            if rl[0]:
                crit['ron_lag_true'] += 1
            if ri[0]:
                crit['ron_inst_true'] += 1
            if rl[0] and ri[0]:
                crit['both_true'] += 1
            if not rl[0] and not ri[0]:
                crit['neither_true'] += 1
            actual = nt(row.get('actual'))
            ag = (actual == t1)
            if ag:
                crit['n_agree_top1'] += 1
            if actual == lag_t:
                crit['n_actual_lag'] += 1
            if actual == inst_t:
                crit['n_actual_inst'] += 1
            top1_is_lag = (t1 == lag_t)
            if top1_is_lag:
                crit['n_lag_top1'] += 1
            else:
                crit['n_inst_top1'] += 1
            hb = list(hand_before)
            hb.remove(lag_t)
            sh_lag = SH.shanten(counts34(hb), len(snap['melds'][my]))
            hb2 = list(hand_before)
            hb2.remove(inst_t)
            sh_inst = SH.shanten(counts34(hb2), len(snap['melds'][my]))
            if top1_is_lag:
                crit['n_switch'] += 1
                crit['q_loss_sum'] += qg
                if rl[0]:
                    crit['sw_ron_lag_true'] += 1
                if ri[0]:
                    crit['sw_ron_inst_true'] += 1
                if rl[0] and not ri[0]:
                    crit['avoid_dealin'] += 1
                    crit['saved_points'] += int(rl[1])
                if (not rl[0]) and ri[0]:
                    crit['new_dealin'] += 1
                    crit['new_loss_points'] += int(ri[1])
                if sh_inst > sh_lag:
                    crit['shanten_worse'] += 1
                if sh_lag == 0 and sh_inst > 0:
                    crit['tenpai_break'] += 1
                crit['shanten_delta_sum'] += (sh_inst - sh_lag)
            if len(crit['cases']) < 30:
                crit['cases'].append({
                    'uuid': u, 'kyoku': list(K), 'seq': seq,
                    'lag_tile': lag_t, 'inst_tile': inst_t, 'top1': t1,
                    'q_gap': round(qg, 4), 'top1_is_lag': bool(top1_is_lag),
                    'actual': actual, 'agree_top1': bool(ag),
                    'ron_lag': bool(rl[0]), 'ron_lag_pts': int(rl[1]),
                    'ron_inst': bool(ri[0]), 'ron_inst_pts': int(ri[1]),
                    'sh_lag': int(sh_lag), 'sh_inst': int(sh_inst)})
    crit['n_games'] = len(n_dec_games)
    crit['q_loss_sum'] = round(float(crit['q_loss_sum']), 4)
    crit['net_saved_points'] = int(crit['saved_points'] - crit['new_loss_points'])
    crit['triggers_per_hanchan'] = round(float(crit['n_triggers']) / crit['n_games'], 4) if crit['n_games'] else None
    crit['trigger_pct_of_decisions'] = pct(crit['n_triggers'], crit['n_decisions'])
    crit['agree_top1_pct'] = pct(crit['n_agree_top1'], crit['n_triggers'])
    cr_out = {}
    for c, v in class_risk.items():
        cr_out[c] = {
            'n': v['n'], 'n_risky': v['n_risky'],
            'p_risky_pct': pct(v['n_risky'], v['n']),
            'n_riichi_tiles': v['n_riichi'], 'p_risky_riichi_pct': pct(v['n_risky_riichi'], v['n_riichi']),
            'n_tenpai_tiles': v['n_tenpai'], 'p_risky_tenpai_pct': pct(v['n_risky_tenpai'], v['n_tenpai'])}
    rs_out = {}
    for k, v in rslice.items():
        rs_out[k] = {'n': v['n'], 'n_risky': v['n_risky'], 'p_risky_pct': pct(v['n_risky'], v['n'])}
    return {
        'inst_thr': inst_thr, 'lag_thr': lag_thr,
        'n_games_with_signal': len(sig_by_game_K),
        'candidate_tiles_total': all_tiles['n'], 'p_risky_all_pct': pct(all_tiles['n_risky'], all_tiles['n']),
        'class_risk': cr_out, 'riichi_slice': rs_out, 'critical': crit}


def build_summary(rep):
    l1 = rep['layer1']
    l2 = rep['layer2']
    crit = l2['critical']
    parts = []
    if rep['n_records'] == 0:
        parts.append('本次运行未发现 dt_shadow 记录（日志目录无 dt_shadow_*.jsonl）：无法评估物理通道，'
                     '需主程序重启后启用全量 dt 影子采集再运行本脚本；保持 ZSMJ_LAG_ASSIST=0。')
        return '\n'.join(parts)
    if l1['n_main'] == 0:
        parts.append('dt_shadow 记录 %d 条、对齐 %d 条，但主样本（对手出牌+无我方操作+next_ev=deal）为 0：'
                     '物理通道无法评估（检查对齐失败原因分布与 my_had_op 比例）。' % (
                         rep['n_records'], rep['n_aligned']))
        return '\n'.join(parts)
    it = l1['inst_thr']
    lt = l1['lag_thr']
    t2row = None
    for r in l1['table2']:
        if r['thr'] == '%0.2f' % it:
            t2row = r
    t3row = None
    for r in l1['table3']:
        if r['variant'] == '全量' and abs(float(r['thr']) - lt) < 1e-9:
            t3row = r
    if t2row is not None:
        parts.append('(a) 物理通道：主样本 n=%d；dt<%.2fs 秒过纯度 NPV(无人可鸣牌)=%s%%（字牌专表 P(无人有对子)=%s%%，n=%d），'
                     'dt>=%.2fs 停顿对「可鸣牌」的精准率=%s%%、召回率=%s%%（n_pred=%d）。' % (
                         l1['n_main'], it, t2row['npv_any_pct'], t2row['honor_no_pair_pct'], t2row['honor_n'],
                         lt, t3row['precision_pct'] if t3row else 'NA',
                         t3row['recall_pct'] if t3row else 'NA',
                         t3row['n_pred'] if t3row else 0))
    if t2row is not None:
        parts.append('(b) 实测「不鸣牌」漏报率：真值可鸣牌样本中 dt<%.2fs 的占比 = %s%%（可碰字牌 %s%%、可碰数牌 %s%%、可吃数牌 %s%%；各组 n=%d/%d/%d）。' % (
            it, t2row['miss_any_pct'], t2row['miss_pon_honor_pct'], t2row['miss_pon_suited_pct'],
            t2row['miss_chi_suited_pct'], t2row['n_pon_honor'], t2row['n_pon_suited'],
            t2row['n_chi_suited']))
    t4m = l1['table4'][0] if l1['table4'] else {}
    t4s = l1['table4'][1] if len(l1['table4']) > 1 else {}
    if t4m.get('n') and t4s.get('n'):
        parts.append('(c) 自出牌对照：对手出牌 p50=%ss、秒过率=%s%%、NPV=%s%%；自出牌 p50=%ss、秒过率=%s%%、NPV=%s%%（n=%d）。' % (
            t4m.get('p50'), t4m.get('instant_rate_pct'), t4m.get('npv_inst_pct'),
            t4s.get('p50'), t4s.get('instant_rate_pct'), t4s.get('npv_inst_pct'), t4s.get('n')))
    if crit['n_triggers'] > 0:
        parts.append('(d) Mortal 临界手二选一（q_gap<%.2f 且 Top1/Top2 恰为一 lagged 一 instant_only）：'
                     '触发 %d 次 / %d 局（%.3f 次每半庄，占评估决策 %s%%）；假设弃 lagged 选 instant_only：'
                     'lagged 会放铳 %d 次、instant_only 会放铳 %d 次，改选账本：避炮 %d 次（%d 点）、新放铳 %d 次（%d 点）、'
                     '净避炮 %+d 点、丢听（向听变差）%d 次、拆听 %d 次；S42 原判一致率 %s%%。' % (
                         rep['args']['crit_gap'], crit['n_triggers'], crit['n_games'],
                         crit['triggers_per_hanchan'] or 0, crit['trigger_pct_of_decisions'] or 0,
                         crit['ron_lag_true'], crit['ron_inst_true'],
                         crit['avoid_dealin'], crit['saved_points'], crit['new_dealin'], crit['new_loss_points'],
                         crit['net_saved_points'], crit['shanten_worse'], crit['tenpai_break'],
                         crit['agree_top1_pct'] or 0))
    else:
        parts.append('(d) Mortal 临界手二选一：触发 0 次（评估决策 %d，临界 %d；需更多对局或检查阈值/对齐）。' % (
            crit['n_decisions'], crit['n_critical']))
    if crit['n_triggers'] > 0:
        if crit['triggers_per_hanchan'] is not None and crit['triggers_per_hanchan'] >= 0.3 \
                and crit['net_saved_points'] > 0 and crit['tenpai_break'] == 0:
            parts.append('结论：物理信号与临界手触发频率/收益均具备下一步接入讨论的候选条件（仍须独立留出验证；当前 ZSMJ_LAG_ASSIST 保持关闭）。')
        else:
            parts.append('结论：当前频率/收益不足以支撑改牌接入（触发 %.3f 次每半庄、净避炮 %+d 点、拆听 %d 次），'
                         '建议仅保留浮窗展示，维持 ZSMJ_LAG_ASSIST=0。' % (
                             crit['triggers_per_hanchan'] or 0, crit['net_saved_points'], crit['tenpai_break']))
    else:
        parts.append('结论：暂无临界手触发证据，维持仅记录与浮窗展示（ZSMJ_LAG_ASSIST=0）。')
    return '\n'.join(parts)


def _fmt(v, pct_col=False):
    if v is None:
        return '—'
    return str(v)


def _md_table(headers, rows):
    out = ['| ' + ' | '.join(headers) + ' |',
           '|' + '|'.join(['---'] * len(headers)) + '|']
    for r in rows:
        out.append('| ' + ' | '.join('—' if x is None else str(x) for x in r) + ' |')
    return '\n'.join(out)


def _bucket_table_md(rows):
    headers = ['桶', 'n', 'P(any_call)%', 'P(pon_kan)%', 'P(shimo_chi)%', 'P(opp_ron)%',
               '字牌 n', '字牌 无人可鸣%', '字牌 P(pon_kan)%',
               '数牌 n', '数牌 P(any_call)%', '数牌 P(pon_kan)%', '数牌 P(shimo_chi)%']
    body = []
    for r in rows:
        body.append([r['bucket'], r['n'], r['any_call_pct'], r['pon_kan_pct'],
                     r['shimo_chi_pct'], r['opp_ron_pct'], r['honor_n'], r['honor_npv_pct'],
                     r['honor_pon_kan_pct'], r['suited_n'], r['suited_any_call_pct'],
                     r['suited_pon_kan_pct'], r['suited_shimo_chi_pct']])
    return _md_table(headers, body)


def render_md(rep, topn=10):
    L = []
    A = L.append
    l1 = rep['layer1']
    l2 = rep['layer2']
    crit = l2['critical']
    A('# 全量出牌间隔 dt 影子采集：全明牌物理真值 + Mortal S42 决策级校验报告')
    A('')
    A('- 生成时间：%s（耗时 %.1fs）；days=%s；dt_shadow 文件：%s' % (
        rep['generated_at'], rep['elapsed_s'], rep['days'] or 'ALL',
        ', '.join(rep['dt_shadow_files']) or '（无）'))
    A('- 记录总数 %d；next_ev 分布 %s；对齐成功 %d（%s%%）；命中 mjson 局数 %d / %d' % (
        rep['n_records'], json.dumps(rep['by_next_ev'], ensure_ascii=False),
        rep['n_aligned'], rep['align_rate_pct'] or 0, rep['n_games_matched'], rep['n_games_in_records']))
    A('- 对齐失败原因分布：%s' % (json.dumps(rep['align_fail_reasons'], ensure_ascii=False) if rep['align_fail_reasons'] else '无'))
    A('- 选定阈值：best_inst_thr = %.2fs（自动 %s / CLI %s），best_lag_thr = %.2fs（自动 %s / CLI %s）；crit_gap = %.2f' % (
        l1['inst_thr'], l1['inst_thr_auto'], rep['args']['inst_thr_cli'],
        l1['lag_thr'], l1['lag_thr_auto'], rep['args']['lag_thr_cli'], rep['args']['crit_gap']))
    A('')
    A('## 第一层：全明牌物理真值校验')
    A('')
    A('- 样本口径：主样本 = 对齐成功 + next_ev=deal + dt∈[0,15] + my_had_op=False + is_self=False（n=%d）；自出牌对照 = 同条件 is_self=True（n=%d）；my_had_op=True 被排除 %d 条。' % (
        l1['n_main'], l1['n_self'], l1['n_had_op_excluded']))
    A('- 真值定义：`true_opp_pon_kan` = 除出牌者外存在未立直、副露<4 的对手手持 ≥2 张同种基础牌；`true_shimo_chi` = 数牌且出牌者下家未立直、副露<4 且手中含合法吃搭；`true_any_call` = 两者或；`true_opp_ron` = 对手凭当前手牌+役种可合法荣和（排除其已打出过同牌的永久振听；未建模过水/立直振听）。truth 取自全明牌 mjson 对出牌瞬间的快照。')
    A('')
    A('### 表 1a：主样本（对手出牌、无我方吃碰杠和按钮）按 dt 分桶')
    A('')
    A(_bucket_table_md(l1['abs_main']))
    A('')
    A('### 表 1b：主样本按相对基线 dt - t_base 分桶')
    A('')
    A(_bucket_table_md(l1['rel_main']))
    A('')
    A('### 表 1c：自出牌对照（is_self=True）按 dt 分桶')
    A('')
    A(_bucket_table_md(l1['abs_self']))
    A('')
    A('### 表 1d：自出牌对照按相对基线 dt - t_base 分桶')
    A('')
    A(_bucket_table_md(l1['rel_self']))
    A('')
    A('### 表 2：秒过负信号纯度 NPV & 玉间实测「不鸣牌」漏报率')
    A('')
    h2 = ['阈值', '秒过 n', 'NPV P(any_call=0)%', '字牌 n', '字牌 P(无人有对子)%', '数牌 n',
          '数牌 NPV%', '可鸣牌 n', '漏报 P(dt<thr|any_call)%',
          '可碰字牌 n', '可碰字牌 漏报%', '可碰数牌 n', '可碰数牌 漏报%', '可吃数牌 n', '可吃数牌 漏报%']
    b2 = []
    for r in l1['table2']:
        b2.append([r['thr'], r['n_inst'], r['npv_any_pct'], r['honor_n'], r['honor_no_pair_pct'],
                   r['suited_n'], r['suited_npv_pct'], r['n_any_call'], r['miss_any_pct'],
                   r['n_pon_honor'], r['miss_pon_honor_pct'], r['n_pon_suited'],
                   r['miss_pon_suited_pct'], r['n_chi_suited'], r['miss_chi_suited_pct']])
    A(_md_table(h2, b2))
    A('')
    A('- 注：漏报率分母为该类「真值可鸣牌」样本数；`t_base+0.15` 行使用相对基线条件 dt − t_base < 0.15。')
    A('')
    A('### 表 3：停顿正信号精准率 / 召回率 / F1（预测正例 = dt >= thr）')
    A('')
    h3 = ['口径', '阈值 thr', 'n_pop', '真值可鸣牌 n', '预测停顿 n', 'TP', 'Precision%', 'Recall%', 'F1']
    b3 = []
    for r in l1['table3']:
        b3.append([r['variant'], r['thr'], r['n_pop'], r['n_pos'], r['n_pred'], r['tp'],
                   r['precision_pct'], r['recall_pct'], r['f1']])
    A(_md_table(h3, b3))
    A('')
    A('### 表 4：自出牌专项核验（is_self=True vs 对手出牌）')
    A('')
    h4 = ['样本', 'n', 'mean', 'p25', 'p50', 'p75', 'p90', '秒过率%', '停顿率%', 'P(any_call)%',
          'NPV@inst%', 'Precision@lag%', 'Recall@lag%']
    b4 = []
    for r in l1['table4']:
        if not r.get('n'):
            b4.append([r.get('pop'), 0])
            continue
        b4.append([r['pop'], r['n'], r['mean'], r['p25'], r['p50'], r['p75'], r['p90'],
                   r['instant_rate_pct'], r['lag_rate_pct'], r['p_any_call_pct'],
                   r['npv_inst_pct'], r['precision_lag_pct'], r['recall_lag_pct']])
    A(_md_table(h4, b4))
    A('')
    A('## 第二层：对照 Mortal S42 的决策级校验（纯因果历史）')
    A('')
    A('- 因果分类定义（仅用同一小局内 discard_idx < 当前决策出牌序号的 dt_shadow 记录，且 is_self=False、my_had_op=False、next_ev=deal、dt∈[0,15]）：`lagged` = 存在该牌 dt>=%.2fs 记录；`instant_only` = 无停顿且存在该牌 dt<%.2fs 记录；`unseen` = 其余。' % (
        l2['lag_thr'], l2['inst_thr']))
    A('- 决策点：我方普通切牌（排除立直宣言切牌与被鸣牌后的强制切牌归入普通切牌）；样本：含 dt_shadow 且有 mjson 的局，my_seat 取自 dt_shadow 记录。候选牌 = 切牌前手牌中每张不同的牌。')
    A('- 覆盖：有信号局 %d；候选牌实例 %d（全样本放铳风险率 %s%%）；评估决策 %d（%d 局；来自 mortal_table %d 局、--run-mortal 现场计算 %d 局）。' % (
        l2['n_games_with_signal'], l2['candidate_tiles_total'], l2['p_risky_all_pct'],
        crit['n_decisions'], crit['n_games'], crit['games_from_table'], crit['games_from_mortal']))
    A('')
    A('### 2.1 三类牌的对手真实可荣和张概率对比')
    A('')
    hc = ['类别', '候选牌 n', '放铳 n', 'P(放铳)%', '对手立直切片 n', '立直切片 P(放铳)%',
          '对手听牌切片 n', '听牌切片 P(放铳)%']
    bc = []
    for c in ('lagged', 'instant_only', 'unseen'):
        v = l2['class_risk'][c]
        bc.append([c, v['n'], v['n_risky'], v['p_risky_pct'], v['n_riichi_tiles'],
                   v['p_risky_riichi_pct'], v['n_tenpai_tiles'], v['p_risky_tenpai_pct']])
    A(_md_table(hc, bc))
    A('')
    A('### 2.2 立直家切片：立直前曾停顿且立直后未切出 vs 之前秒过')
    A('')
    hr = ['集合', '候选牌 n', '放铳 n', 'P(放铳)%']
    br = []
    for k, lab in (('riichi_lag_before_decl', '立直前曾停顿且立直后未切出'),
                   ('instant_only', '之前秒过且从未停顿(instant_only)'),
                   ('lagged_other', '其它 lagged 牌')):
        v = l2['riichi_slice'][k]
        br.append([lab, v['n'], v['n_risky'], v['p_risky_pct']])
    A(_md_table(hr, br))
    A('')
    A('### 2.3 Mortal 临界手（q_gap < %.2f）二选一对账' % rep['args']['crit_gap'])
    A('')
    A('- 评估决策 %d；临界决策（q_gap<%.2f 且 Top1/Top2 均为手牌内普通切牌）%d；触发（Top1/Top2 恰为一 lagged 一 instant_only）%d 次 / %d 局 = %.3f 次每半庄、占评估决策 %s%%。' % (
        crit['n_decisions'], rep['args']['crit_gap'], crit['n_critical'], crit['n_triggers'],
        crit['n_games'], crit['triggers_per_hanchan'] or 0, crit['trigger_pct_of_decisions']))
    A('- 触发中 S42 Top-1 为 lagged 的占 %d 次（可改选 instantaneous）、为 instant_only 的 %d 次；实打与 S42 原判(Top1)一致率 %s%%（实打 lagged %d / instant_only %d）。' % (
        crit['n_lag_top1'], crit['n_inst_top1'], crit['agree_top1_pct'],
        crit['n_actual_lag'], crit['n_actual_inst']))
    A('- 真实荣和放铳对比（全触发）：lagged 牌会被荣和 %d 次、instant_only 牌会被荣和 %d 次（双中 %d、双不中 %d）。' % (
        crit['ron_lag_true'], crit['ron_inst_true'], crit['both_true'], crit['neither_true']))
    A('- 改选账本（仅对 S42 原判为 lagged 的 %d 次触发改选 instant_only）：避炮 %d 次 / 挽回 %d 点；新放铳 %d 次 / 损失 %d 点；净避炮 %+d 点；向听变差 %d 次（其中拆听 %d 次）；Q 差之和 %.3f。' % (
        crit['n_switch'], crit['avoid_dealin'], crit['saved_points'], crit['new_dealin'],
        crit['new_loss_points'], crit['net_saved_points'], crit['shanten_worse'],
        crit['tenpai_break'], crit['q_loss_sum']))
    if crit['cases']:
        A('')
        A('| # | uuid | 局 | seq | lag 牌 | instant 牌 | top1 | q_gap | top1=lag | 实打 | 荣 lag | 荣 inst | 向听 lag/inst |')
        A('|---|---|---|---|---|---|---|---|---|---|---|---|---|')
        for i, c in enumerate(crit['cases'][:topn]):
            A('| %d | %s | %s | %d | %s | %s | %s | %.3f | %s | %s | %s | %s | %d/%d |' % (
                i + 1, c['uuid'], '%s%s' % (c['kyoku'][0], c['kyoku'][1]), c['seq'],
                c['lag_tile'], c['inst_tile'], c['top1'], c['q_gap'], 'Y' if c['top1_is_lag'] else 'N',
                c['actual'], ('%d(%d)' % (c['ron_lag'], c['ron_lag_pts'])) if c['ron_lag'] else 'N',
                ('%d(%d)' % (c['ron_inst'], c['ron_inst_pts'])) if c['ron_inst'] else 'N',
                c['sh_lag'], c['sh_inst']))
    A('')
    A('## 总结判定')
    A('')
    for line in rep['summary'].split('\n'):
        A('- ' + line if not line.startswith('(') else '- ' + line)
    A('')
    A('## 附：口径与局限')
    A('')
    A('- 对齐键 = (game_uuid, bakaze, kyoku, honba, discard_idx) + 校验 (discard_seat, tile)；全明牌快照来自 `.mjson` 的 dahai 序列，mortal_table 行与 mjson 快照按出牌全局顺序一一对应。')
    A('- 真值可鸣牌未建模「食替」「四副露」「同一巡多人可鸣」的先后顺序（按静态持有判定）；true_opp_ron 未建模过水/立直振听。')
    A('- 第二层分类严格因果：仅用同小局内序号严格小于当前决策的记录；未来记录不参与任何特征。')
    A('- `--run-mortal` 使用冻结 S42（s42-inference.pth）现场计算未入表对局的每步 Q/Top-1/Top-2/q_gap。')
    return '\n'.join(L) + '\n'


if __name__ == '__main__':
    main()
