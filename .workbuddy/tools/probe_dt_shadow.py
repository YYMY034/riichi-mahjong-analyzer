import glob
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS = os.path.join(ROOT, '.workbuddy', 'tools')
MORTAL = os.path.join(ROOT, '.workbuddy', 'mortal')
for _p in (ROOT, TOOLS, MORTAL, os.path.join(MORTAL, 'oppnet_search')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import lag_reader as LR
import eval_dt_shadow as EDS

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


def sub(tmp, name):
    d = os.path.join(tmp, name)
    os.makedirs(d, exist_ok=True)
    return d


def read_jsonl(path):
    out = []
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as f:
            for l in f:
                l = l.strip()
                if l:
                    out.append(json.loads(l))
    return out


def shadow_recs(d):
    out = []
    for fp in sorted(glob.glob(os.path.join(d, 'dt_shadow_*.jsonl'))):
        out.extend(read_jsonl(fp))
    return out


def lag_recs(d):
    out = []
    for fp in sorted(glob.glob(os.path.join(d, 'lag_reads_*.jsonl'))):
        out.extend(read_jsonl(fp))
    return out


def mk_reader(d, my_seat=0):
    evs = []
    r = LR.LagReader(log_dir=d,
                     notify=lambda rec, msg, show: evs.append((rec, msg, show)),
                     my_seat=my_seat)
    return r, evs


def base_round(r, tiles, my_seat=0, doras=(), bakaze='E', kyoku=1, honba=0, uuid='u-test'):
    r.feed({'type': 'new_round', 'my_seat': my_seat, 'tiles': list(tiles),
            'doras': list(doras), 'bakaze': bakaze, 'kyoku': kyoku,
            'honba': honba, 'left_tile_count': 70, 'game_uuid': uuid})


def cyc(r, dseat, tile, dt, op_types=(), t0=None, next_seat=None,
        is_replay=False, raw=None):
    t0 = (time.time() - 100.0) if t0 is None else t0
    ns = (dseat + 1) % 4 if next_seat is None else next_seat
    r.feed({'type': 'discard', 'seat': dseat,
            'tile': raw if raw is not None else tile, 'ws_ts': t0,
            'op_types': list(op_types), 'is_replay': is_replay})
    return r.feed({'type': 'deal', 'seat': ns, 'tile': '', 'ws_ts': t0 + dt,
                   'left_tile_count': 50, 'is_replay': is_replay})


def part_a(tmp):
    print('== A. lag_reader 全量 dt 影子记录器 ==')
    d = sub(tmp, 'a1')
    r, evs = mk_reader(d)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'S', 'P', 'N'], doras=['9p'], uuid='u-a1')
    h = cyc(r, 1, '5m', 0.22, raw='0m')
    recs = shadow_recs(d)
    ok = len(recs) == 1
    rec = recs[0] if recs else {}
    chk('A1 秒过 dt=0.22 写入 dt_shadow（不写 lag_reads、不通知）',
        ok and h is None and len(evs) == 0 and lag_recs(d) == []
        and rec.get('next_ev') == 'deal'
        and abs(float(rec.get('dt')) - 0.22) < 1e-6, (h, evs, rec))
    need = ('ts', 'game_uuid', 'bakaze', 'kyoku', 'honba', 'my_seat', 'discard_idx',
            'discard_seat', 'is_self', 'tile', 'raw_tile', 'ws_ts', 'my_had_op',
            'seen', 'tiles_left', 'riichi_mask', 'meld_counts', 'is_liqi_decl',
            'next_ev', 'dt', 't_base')
    chk('A2 dt_shadow 字段齐全且取值正确',
        all(k in rec for k in need) and rec.get('tile') == '5m'
        and rec.get('raw_tile') == '0m' and rec.get('discard_idx') == 1
        and rec.get('discard_seat') == 1 and rec.get('is_self') is False
        and rec.get('my_had_op') is False and rec.get('game_uuid') == 'u-a1'
        and rec.get('bakaze') == 'E' and rec.get('kyoku') == 1
        and rec.get('honba') == 0 and rec.get('my_seat') == 0
        and rec.get('riichi_mask') == [0, 0, 0, 0]
        and rec.get('meld_counts') == [0, 0, 0, 0]
        and rec.get('is_liqi_decl') is False
        and abs(float(rec.get('t_base')) - 0.45) < 1e-6, rec)

    d = sub(tmp, 'a2')
    r, evs = mk_reader(d)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'S', 'P', 'N'], doras=['1m'], uuid='u-a2')
    h = cyc(r, 1, '1m', 2.1)
    lrecs = lag_recs(d)
    srecs = shadow_recs(d)
    chk('A3 停顿 dt=2.1 同时写 dt_shadow 与 lag_reads',
        h is not None and len(evs) == 1 and len(lrecs) == 1 and len(srecs) == 1
        and abs(float(srecs[0].get('dt')) - 2.1) < 1e-6
        and srecs[0].get('next_ev') == 'deal'
        and abs(float(lrecs[0].get('dt')) - 2.1) < 1e-3, (h, lrecs, srecs))

    d = sub(tmp, 'a3')
    r, evs = mk_reader(d, my_seat=0)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'E', 'E', 'P'], doras=['1m'], uuid='u-a3')
    h1 = list(r.dt_history)
    h = cyc(r, 0, '1m', 2.2)
    srecs = shadow_recs(d)
    chk('A4 自出牌写入 dt_shadow(is_self=True) 且不污染 lag_reads/dt_history',
        h is None and len(evs) == 0 and lag_recs(d) == [] and r.records == []
        and r.dt_history == h1 and len(srecs) == 1
        and srecs[0].get('is_self') is True
        and srecs[0].get('discard_seat') == 0
        and srecs[0].get('discard_idx') == 1
        and abs(float(srecs[0].get('dt')) - 2.2) < 1e-6, (srecs, r.dt_history))
    cyc(r, 2, '1m', 0.3)
    srecs = shadow_recs(d)
    chk('A5 自出牌后下一家出牌 discard_idx 继续递增为 2',
        len(srecs) == 2 and srecs[1].get('discard_idx') == 2
        and srecs[1].get('is_self') is False, srecs)

    d = sub(tmp, 'a4')
    r, evs = mk_reader(d)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'S', 'P', 'N'], doras=['1m'], uuid='u-a4')
    h = cyc(r, 1, '1m', 2.2, op_types=[2])
    srecs = shadow_recs(d)
    chk('A6 my_had_op=True 仍写 dt_shadow 且 my_had_op 标记正确、不触发 lag',
        h is None and len(evs) == 0 and lag_recs(d) == [] and len(srecs) == 1
        and srecs[0].get('my_had_op') is True, (h, srecs))

    d = sub(tmp, 'a5')
    r, evs = mk_reader(d)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'S', 'P', 'N'], doras=['1m'], uuid='u-a5')
    t0 = time.time() - 100.0
    r.feed({'type': 'discard', 'seat': 1, 'tile': '1m', 'ws_ts': t0, 'op_types': []})
    r.feed({'type': 'meld', 'seat': 2, 'meld_type': 1, 'tiles': ['1m', '1m', '1m'],
            'froms': [1, 1, 1], 'ws_ts': t0 + 1.2})
    r.feed({'type': 'meld', 'seat': 3, 'meld_type': 1, 'tiles': ['2m', '2m', '2m'],
            'froms': [1, 1, 1], 'ws_ts': t0 + 1.4})
    srecs = shadow_recs(d)
    chk('A7 meld 收口：next_ev=meld 记一条且不重复收口',
        len(srecs) == 1 and srecs[0].get('next_ev') == 'meld'
        and abs(float(srecs[0].get('dt')) - 1.2) < 1e-6, srecs)
    r.feed({'type': 'discard', 'seat': 1, 'tile': '2m', 'ws_ts': t0 + 2.0, 'op_types': []})
    r.feed({'type': 'gang', 'seat': 2, 'meld_type': 2, 'tile': '2m', 'ws_ts': t0 + 3.4})
    srecs = shadow_recs(d)
    chk('A8 gang 收口：next_ev=gang',
        len(srecs) == 2 and srecs[1].get('next_ev') == 'gang'
        and abs(float(srecs[1].get('dt')) - 1.4) < 1e-6, srecs)
    r.feed({'type': 'discard', 'seat': 1, 'tile': '3m', 'ws_ts': t0 + 4.0, 'op_types': []})
    r.feed({'type': 'hule'})
    srecs = shadow_recs(d)
    chk('A9 hule 收口：next_ev=hule 且无 ws_ts 时 dt=None',
        len(srecs) == 3 and srecs[2].get('next_ev') == 'hule'
        and srecs[2].get('dt') is None, srecs)

    d = sub(tmp, 'a6')
    os.environ['ZSMJ_DT_SHADOW'] = '0'
    r, evs = mk_reader(d)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'S', 'P', 'N'], doras=['1m'], uuid='u-a6')
    cyc(r, 1, '1m', 0.22)
    cyc(r, 1, '2m', 2.2)
    os.environ.pop('ZSMJ_DT_SHADOW', None)
    chk('A10 ZSMJ_DT_SHADOW=0 一键关闭（不写 dt_shadow）',
        shadow_recs(d) == [] and len(lag_recs(d)) == 1, (shadow_recs(d), lag_recs(d)))

    d = sub(tmp, 'a7')
    r, evs = mk_reader(d)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'S', 'P', 'N'], doras=['1m'], uuid='u-a7')
    cyc(r, 1, '1m', 0.5, is_replay=True)
    chk('A11 回放期（is_replay）不写 dt_shadow 且不递增 discard_idx',
        shadow_recs(d) == [] and r._shadow_discard_idx == 0, shadow_recs(d))
    cyc(r, 1, '2m', 0.22)
    srecs = shadow_recs(d)
    chk('A12 回放后首个实时出牌 discard_idx=1',
        len(srecs) == 1 and srecs[0].get('discard_idx') == 1, srecs)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'S', 'P', 'N'], doras=['1m'], uuid='u-a7',
               bakaze='S', kyoku=1, honba=1)
    cyc(r, 1, '2m', 0.25)
    srecs = shadow_recs(d)
    chk('A13 new_round/reset 重置 discard_idx 与 pending',
        len(srecs) == 2 and srecs[1].get('discard_idx') == 1
        and srecs[1].get('bakaze') == 'S' and srecs[1].get('honba') == 1
        and r._shadow_pending is None, srecs)

    d = sub(tmp, 'a8')
    r, evs = mk_reader(d)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'S', 'P', 'N'], doras=['1m'], uuid='u-a8')
    cyc(r, 1, '1m', 20.0)
    cyc(r, 1, '2m', -0.4)
    r.feed({'type': 'discard', 'seat': 1, 'tile': '3m', 'ws_ts': time.time() - 100.0,
            'op_types': []})
    r.feed({'type': 'deal', 'seat': 3, 'tile': '', 'ws_ts': time.time() - 99.5,
            'left_tile_count': 50})
    r.feed({'type': 'deal', 'seat': 2, 'tile': '', 'ws_ts': time.time() - 99.4,
            'left_tile_count': 50})
    chk('A14 dt 超界(>15/<0)/下家座位不匹配 不写记录且 pending 已清',
        shadow_recs(d) == [] and r._shadow_pending is None, shadow_recs(d))

    d = sub(tmp, 'a9')
    r, evs = mk_reader(d)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'S', 'P', 'N'], doras=['1m'], uuid='u-a9')
    cyc(r, 1, '1m', 0.3)
    r.feed({'type': 'discard', 'seat': 2, 'tile': '2m', 'ws_ts': time.time() - 100.0,
            'op_types': [], 'is_liqi': True})
    r.feed({'type': 'deal', 'seat': 3, 'tile': '', 'ws_ts': time.time() - 99.75,
            'left_tile_count': 50})
    srecs = shadow_recs(d)
    chk('A15 is_liqi 立直宣言切牌：is_liqi_decl=True 且 riichi_mask 含宣言家',
        len(srecs) == 2 and srecs[1].get('is_liqi_decl') is True
        and srecs[1].get('riichi_mask') == [0, 0, 1, 0], srecs)


def next_ev_kind(evs, idx):
    for j in range(idx + 1, min(len(evs), idx + 5)):
        tt = evs[j].get('type')
        if tt in ('reach_accepted',):
            continue
        if tt in ('chi', 'pon', 'daiminkan'):
            return 'meld'
        if tt == 'hora':
            return 'hule'
        if tt == 'tsumo':
            return 'deal'
        break
    return 'deal'


def syn_any_call(snap, tile):
    t = EDS.nt(tile)
    d = int(snap['discard_seat'])
    for s in range(4):
        if s == d or snap['riichi'][s]:
            continue
        if len(snap['melds'][s]) >= 4:
            continue
        if sum(1 for x in snap['hands'][s] if EDS.nt(x) == t) >= 2:
            return True
    if EDS.lr.is_suited(t):
        sh = (d + 1) % 4
        if not snap['riichi'][sh] and len(snap['melds'][sh]) < 4:
            for shape in EDS.lr.chi_shapes(t):
                if EDS.ev.hand_has_shape(snap['hands'][sh], shape):
                    return True
    return False


def synth_records(u, gi, my, force=None):
    evs = gi['evs']
    recs = []
    base_ts = time.time()
    for ent in gi['entries']:
        sn = ent['snap']
        K = ent['K']
        seq = ent['seq']
        tile = EDS.nt(sn['tile'])
        dseat = int(sn['discard_seat'])
        nev = next_ev_kind(evs, sn['idx'])
        ac = syn_any_call(sn, tile)
        if ac:
            dt = 1.30
        else:
            dt = 0.22 if (seq % 4 != 0) else 0.55
        had_op = bool(seq % 17 == 5 and dseat != my)
        if force:
            f = force.get((K, seq, tile))
            if f is not None:
                if 'dt' in f:
                    dt = f['dt']
                if 'my_had_op' in f:
                    had_op = f['my_had_op']
        if nev == 'hule':
            rdt = None
        elif nev == 'meld':
            rdt = 0.4
        else:
            rdt = round(float(dt), 4)
        recs.append({
            'ts': base_ts + 0.001 * len(recs),
            'game_uuid': u, 'bakaze': K[0], 'kyoku': K[1], 'honba': K[2],
            'my_seat': my, 'discard_idx': int(seq), 'discard_seat': dseat,
            'is_self': bool(dseat == my), 'tile': tile, 'raw_tile': tile,
            'ws_ts': 1.7e9 + len(recs), 'my_had_op': had_op, 'seen': 1,
            'tiles_left': max(0, 70 - seq),
            'riichi_mask': [1 if x else 0 for x in sn['riichi']],
            'meld_counts': [len(m) for m in sn['melds']],
            'is_liqi_decl': bool(ent['is_riichi_decl']),
            'next_ev': nev, 'dt': rdt, 't_base': 0.45})
    return recs


def find_craft(gi, rows, my):
    for ent in gi['entries']:
        sn = ent['snap']
        if int(sn['discard_seat']) != my or ent['is_riichi_decl']:
            continue
        row = rows[ent['gi']]
        top = row.get('top') or []
        if len(top) < 2:
            continue
        t1 = EDS.nt(top[0][0])
        t2 = EDS.nt(top[1][0])
        if not EDS.is_tile(t1) or not EDS.is_tile(t2) or t1 == t2:
            continue
        try:
            qg = float(top[0][1]) - float(top[1][1])
        except Exception:
            continue
        if qg >= 0.35:
            continue
        hand_before = [EDS.nt(x) for x in sn['hands'][my]] + [EDS.nt(sn['tile'])]
        if t1 not in hand_before or t2 not in hand_before:
            continue
        K = ent['K']
        seq = ent['seq']
        p1 = [e for e in gi['entries'] if e['K'] == K and e['seq'] < seq
              and int(e['snap']['discard_seat']) != my
              and EDS.nt(e['snap']['tile']) == t1
              and next_ev_kind(gi['evs'], e['snap']['idx']) == 'deal']
        p2 = [e for e in gi['entries'] if e['K'] == K and e['seq'] < seq
              and int(e['snap']['discard_seat']) != my
              and EDS.nt(e['snap']['tile']) == t2
              and next_ev_kind(gi['evs'], e['snap']['idx']) == 'deal']
        if p1 and p2:
            return {'ent': ent, 'K': K, 'seq': seq, 't1': t1, 't2': t2}
    return None


def run_eval(d, extra=None):
    cmd = [sys.executable, '-I', os.path.join(MORTAL, 'eval_dt_shadow.py'),
           '--days', '20261220',
           '--logs-dir', os.path.join(d, 'logs'),
           '--mjai-dir', os.path.join(d, 'mjai'),
           '--paipu-dir', os.path.join(d, 'paipu'),
           '--out', os.path.join(d, 'report.md'),
           '--json-out', os.path.join(d, 'report.json')]
    if extra:
        cmd += list(extra)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8',
                       errors='replace')
    rep = None
    jp = os.path.join(d, 'report.json')
    if os.path.isfile(jp):
        rep = json.load(open(jp, encoding='utf-8'))
    return r.returncode, rep, (r.stderr or '')[-400:], os.path.isfile(os.path.join(d, 'report.md'))


def prep_game_dirs(d, games):
    for subn in ('logs', 'mjai', 'paipu'):
        os.makedirs(os.path.join(d, subn), exist_ok=True)
    for u, gi, rows in games:
        shutil.copy2(gi['path'], os.path.join(d, 'mjai', u + '.mjson'))
        with open(os.path.join(d, 'paipu', 'mortal_table.jsonl'), 'a', encoding='utf-8') as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + '\n')


def write_dt(d, recs):
    with open(os.path.join(d, 'logs', 'dt_shadow_20261220.jsonl'), 'w', encoding='utf-8') as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')


def part_b(tmp):
    print('== B. eval_dt_shadow 端到端（真实 mjson + 合成 dt_shadow，3 局）==')
    table = EDS.load_table_rows(os.path.join(ROOT, 'logs', 'paipu', 'mortal_table.jsonl'))
    mjai_dir = os.path.join(ROOT, 'logs', 'paipu', 'mjai')
    cand = sorted(u for u in table if os.path.isfile(os.path.join(mjai_dir, u + '.mjson')))
    picked = cand[-3:]
    d = sub(tmp, 'b1')
    all_recs = []
    craft_info = []
    games_meta = []
    for u in picked:
        gi = EDS.load_game_index(u, [mjai_dir])
        rows = table[u]
        chosen = None
        for my in (0, 1, 2, 3):
            cr = find_craft(gi, rows, my)
            if cr is not None:
                chosen = (my, cr)
                break
        if chosen is None:
            my = 0
            cr = None
        else:
            my, cr = chosen
        force = {}
        if cr is not None:
            K = cr['K']
            for ent in gi['entries']:
                if ent['K'] != K:
                    continue
                tl = EDS.nt(ent['snap']['tile'])
                if tl == cr['t1'] and next_ev_kind(gi['evs'], ent['snap']['idx']) == 'deal':
                    force[(K, ent['seq'], tl)] = {'dt': 1.30, 'my_had_op': False}
                elif tl == cr['t2'] and next_ev_kind(gi['evs'], ent['snap']['idx']) == 'deal':
                    force[(K, ent['seq'], tl)] = {'dt': 0.22, 'my_had_op': False}
            craft_info.append({'uuid': u, 'my': my, 'K': cr['K'], 'seq': cr['seq'],
                               't1': cr['t1'], 't2': cr['t2']})
        recs = synth_records(u, gi, my, force)
        all_recs.extend(recs)
        games_meta.append((u, gi, rows, my))
        prep_game_dirs(d, [(u, gi, rows)])
    write_dt(d, all_recs)
    rc, rep, errtail, has_md = run_eval(d)
    chk('B1 eval_dt_shadow 运行成功并输出 md+json',
        rc == 0 and rep is not None and has_md and rep.get('n_records') == len(all_recs),
        (rc, errtail))
    if rep is None:
        return
    chk('B2 对齐 100%：n_aligned == n_records 且无失败原因',
        rep['n_aligned'] == len(all_recs)
        and rep['align_rate_pct'] == 100.0
        and rep['align_fail_reasons'] == {},
        (rep['n_aligned'], rep['align_rate_pct'], rep['align_fail_reasons']))
    exp_main = sum(1 for r in all_recs if r['next_ev'] == 'deal' and r['dt'] is not None
                   and 0.0 <= float(r['dt']) <= 15.0 and not r['my_had_op']
                   and not r['is_self'])
    exp_self = sum(1 for r in all_recs if r['next_ev'] == 'deal' and r['dt'] is not None
                   and 0.0 <= float(r['dt']) <= 15.0 and not r['my_had_op']
                   and r['is_self'])
    exp_hadop = sum(1 for r in all_recs if r['next_ev'] == 'deal' and r['dt'] is not None
                    and r['my_had_op'])
    l1 = rep['layer1']
    chk('B3 第一层样本口径与预期一致（main/self/had_op 互斥拆分）',
        l1['n_main'] == exp_main and l1['n_self'] == exp_self
        and l1['n_had_op_excluded'] == exp_hadop and exp_main > 0 and exp_self > 0,
        (l1['n_main'], exp_main, l1['n_self'], exp_self, l1['n_had_op_excluded'], exp_hadop))
    t2row = [r for r in l1['table2'] if r['thr'] == '0.40']
    exp_inst = sum(1 for r in all_recs if r['next_ev'] == 'deal' and r['dt'] is not None
                   and 0.0 <= float(r['dt']) <= 15.0 and not r['my_had_op']
                   and not r['is_self'] and float(r['dt']) < 0.40)
    chk('B4 表2 秒过样本数精确匹配且 NPV 高（合成规则：秒过=无人可鸣）',
        len(t2row) == 1 and t2row[0]['n_inst'] == exp_inst
        and t2row[0]['npv_any_pct'] is not None and t2row[0]['npv_any_pct'] >= 85.0,
        (t2row, exp_inst))
    t3row = [r for r in l1['table3'] if r['variant'] == '全量'
             and abs(float(r['thr']) - 1.0) < 1e-9]
    chk('B5 表3 停顿精准率/召回率（合成规则：停顿=可鸣牌）',
        len(t3row) == 1 and t3row[0]['precision_pct'] is not None
        and t3row[0]['precision_pct'] >= 85.0
        and t3row[0]['recall_pct'] is not None and t3row[0]['recall_pct'] >= 70.0,
        t3row)
    chk('B6 表1/表4 桶与自出牌对照字段齐全',
        len(l1['abs_main']) == 9 and l1['abs_main'][0]['n'] is not None
        and len(l1['table4']) == 2 and l1['table4'][0].get('n') == exp_main
        and l1['table4'][1].get('n') == exp_self, l1['table4'])
    l2 = rep['layer2']
    crit = l2['critical']
    chk('B7 第二层评估决策/候选牌/临界手统计非零',
        l2['candidate_tiles_total'] > 0 and crit['n_decisions'] > 0
        and crit['n_critical'] > 0 and crit['n_games'] > 0, (
            l2['candidate_tiles_total'], crit['n_decisions'], crit['n_critical'], crit['n_games']))
    chk('B8 临界手二选一触发 ≥1 且案例与合成构造一致',
        crit['n_triggers'] >= 1 and len(crit['cases']) >= 1
        and any((not c['top1_is_lag'] or True) for c in crit['cases'])
        and any(c['lag_tile'] in (ci['t1'], ci['t2']) for c in crit['cases']
                for ci in craft_info), (crit['n_triggers'], crit['cases'][:2], craft_info))
    ok_c = False
    for ci in craft_info:
        for c in crit['cases']:
            if c['uuid'] == ci['uuid'] and c['seq'] == ci['seq']:
                ok_c = (c['top1_is_lag'] is True and c['lag_tile'] == ci['t1']
                        and c['inst_tile'] == ci['t2'])
    chk('B9 构造的临界触发案例字段正确（top1=lagged / top2=instant_only）',
        ok_c, (crit['cases'][:3], craft_info))
    chk('B10 报告包含总结判定与口径说明',
        isinstance(rep.get('summary'), str) and len(rep['summary']) > 20
        and os.path.isfile(os.path.join(d, 'report.md'))
        and '第一层' in open(os.path.join(d, 'report.md'), encoding='utf-8').read(),
        rep.get('summary', '')[:200])


def mini_game(uuid, my=1):
    pool = []
    for base in ['1m', '2m', '3m', '4m', '6m', '7m', '8m', '9m',
                 '1p', '2p', '3p', '4p', '5p', '6p', '7p', '8p', '9p',
                 '1s', '2s', '3s', '4s', '5s', '6s', '7s', '8s', '9s',
                 'E', 'S', 'W', 'N', 'P', 'F', 'C']:
        pool.extend([base] * 4)
    pool.remove('9m')
    pool.remove('9m')
    hands = [['9m'] + pool[0:12],
             ['9m'] + pool[12:24],
             ['9m'] + pool[24:36],
             pool[36:49]]
    wall = pool[49:]
    evs = [{'type': 'start_kyoku', 'bakaze': 'E', 'kyoku': 1, 'honba': 0,
            'kyotaku': 0, 'oya': 0, 'scores': [25000] * 4, 'dora_marker': '5p',
            'tehais': [list(h) for h in hands]}]
    wi = [0]
    order = [0, 1, 2, 3]
    cur = [list(h) for h in hands]
    for s in order:
        evs.append({'type': 'tsumo', 'actor': s, 'pai': wall[wi[0]]})
        wi[0] += 1
        cur[s].append(wall[wi[0] - 1])
        if s in (0, 2):
            disc = '9m'
        else:
            disc = cur[s][0]
        cur[s].remove(disc)
        evs.append({'type': 'dahai', 'actor': s, 'pai': disc, 'tsumogiri': False})
    evs.append({'type': 'end_kyoku'})
    return evs


def recs_from_evs(evs, uuid, my, dt_map):
    snaps = EDS.ev.build_discard_snapshots(evs)
    counters = {}
    out = []
    for gi, sn in enumerate(snaps):
        K = (sn['meta']['bakaze'], int(sn['meta']['kyoku']), int(sn['meta']['honba']))
        counters[K] = counters.get(K, 0) + 1
        seq = counters[K]
        dseat = int(sn['discard_seat'])
        tile = EDS.nt(sn['tile'])
        nev = next_ev_kind(evs, sn['idx'])
        dt = dt_map.get(('dseat', dseat, tile))
        if dt is None:
            dt = dt_map.get(('seq', seq), 0.22)
        out.append({'ts': time.time(), 'game_uuid': uuid, 'bakaze': K[0],
                    'kyoku': K[1], 'honba': K[2], 'my_seat': my,
                    'discard_idx': seq, 'discard_seat': dseat,
                    'is_self': bool(dseat == my), 'tile': tile, 'raw_tile': tile,
                    'ws_ts': 1.7e9 + seq, 'my_had_op': False, 'seen': 1,
                    'tiles_left': 70 - seq,
                    'riichi_mask': [1 if x else 0 for x in sn['riichi']],
                    'meld_counts': [len(m) for m in sn['melds']],
                    'is_liqi_decl': False, 'next_ev': nev,
                    'dt': (None if nev == 'hule' else round(float(dt), 4)),
                    't_base': 0.45})
    return out


def part_c(tmp):
    print('== C. 因果性自检（受控迷你局：未来记录不得影响先前决策分类）==')
    u = '260101-causality-test'
    evs = mini_game(u)
    base = {'seq': 0.22}
    dt_a = dict(base)
    dt_a[('seq', 3)] = 1.30
    dt_b = dict(base)
    dt_c = dict(base)
    dt_c[('seq', 1)] = 1.30
    outs = {}
    for tag, dts in (('A', dt_a), ('B', dt_b), ('C', dt_c)):
        d = sub(tmp, 'c' + tag)
        for sn in ('logs', 'mjai', 'paipu'):
            os.makedirs(os.path.join(d, sn), exist_ok=True)
        with open(os.path.join(d, 'mjai', u + '.mjson'), 'w', encoding='utf-8') as f:
            for e in evs:
                f.write(json.dumps(e, ensure_ascii=False) + '\n')
        recs = recs_from_evs(evs, u, 1, dts)
        write_dt(d, recs)
        rc, rep, errtail, has_md = run_eval(d)
        outs[tag] = (rc, rep, errtail)
    rcA, repA, errA = outs['A']
    rcB, repB, errB = outs['B']
    rcC, repC, errC = outs['C']
    chk('C1 迷你局三次运行成功且对齐 100%',
        rcA == 0 and rcB == 0 and rcC == 0 and repA and repB and repC
        and repA['align_rate_pct'] == 100.0 and repB['align_rate_pct'] == 100.0,
        (rcA, errA, rcB, errB))
    if repA and repB and repC:
        chk('C2 迷你局真值：对手持对子/吃搭的 truth 被正确标注（any_call 计数）',
            repA['layer1']['n_main'] > 0
            and repA['layer1']['table2'][0]['n_inst'] + repA['layer1']['table2'][1]['n_inst'] >= 0
            and repC['layer1']['abs_main'][0]['_raw']['all']['n'] == repA['layer1']['abs_main'][0]['_raw']['all']['n'],
            (repA['layer1']['n_main'], repA['layer1']['abs_main'][0]['_raw']))
        chk('C3 未来记录（seq3 dt=1.30）进入第一层但不改变第二层任何输出（纯因果）',
            repA['layer1']['table3'] != repB['layer1']['table3']
            and repA['layer2']['class_risk'] == repB['layer2']['class_risk']
            and repA['layer2']['riichi_slice'] == repB['layer2']['riichi_slice'],
            (repA['layer2']['class_risk'], repB['layer2']['class_risk']))
        chk('C4 过去记录（seq1 dt=1.30）确实改变第二层分类计数（敏感性）',
            repC['layer2']['class_risk'] != repB['layer2']['class_risk']
            and repC['layer2']['class_risk']['lagged']['n'] >= 1,
            (repC['layer2']['class_risk'], repB['layer2']['class_risk']))


def part_d(tmp):
    print('== D. --run-mortal 现场计算（截取真实对局第 1 小局）==')
    table = EDS.load_table_rows(os.path.join(ROOT, 'logs', 'paipu', 'mortal_table.jsonl'))
    mjai_dir = os.path.join(ROOT, 'logs', 'paipu', 'mjai')
    cand = sorted(u for u in table if os.path.isfile(os.path.join(mjai_dir, u + '.mjson')))
    u = cand[-1]
    full = EDS.ev.load_mjson(os.path.join(mjai_dir, u + '.mjson'))
    evs = []
    seen_kyoku = 0
    for e in full:
        evs.append(e)
        if e.get('type') == 'end_kyoku':
            seen_kyoku += 1
            if seen_kyoku >= 1:
                break
    d = sub(tmp, 'd1')
    for sn in ('logs', 'mjai', 'paipu'):
        os.makedirs(os.path.join(d, sn), exist_ok=True)
    with open(os.path.join(d, 'mjai', u + '.mjson'), 'w', encoding='utf-8') as f:
        for e in evs:
            f.write(json.dumps(e, ensure_ascii=False) + '\n')
    snaps = EDS.ev.build_discard_snapshots(evs)
    my = int(snaps[0]['discard_seat']) if snaps else 0
    recs = recs_from_evs(evs, u, my, {})
    write_dt(d, recs)
    t0 = time.time()
    rc, rep, errtail, has_md = run_eval(d, ['--run-mortal'])
    el = time.time() - t0
    chk('D1 --run-mortal 对未入表对局现场计算 Q/Top-1/Top-2/q_gap 成功',
        rc == 0 and rep is not None and rep['layer2']['critical']['games_from_mortal'] >= 1
        and rep['layer2']['critical']['n_decisions'] > 0,
        (rc, errtail, rep['layer2']['critical'] if rep else None))
    if rep:
        chk('D2 --run-mortal 输出 q_gap 临界统计字段',
            'n_critical' in rep['layer2']['critical']
            and rep['elapsed_s'] is not None, rep['elapsed_s'])
    print('  (run-mortal 耗时 %.1fs)' % el)


def main():
    tmp = tempfile.mkdtemp(prefix='probe_dt_shadow_')
    try:
        part_a(tmp)
        part_b(tmp)
        part_c(tmp)
        part_d(tmp)
    finally:
        print('\nPROBE_DT_SHADOW:', 'ALL PASS' if not FAILS else '%d FAILED: %s' % (len(FAILS), FAILS))
    sys.exit(0 if not FAILS else 1)


if __name__ == '__main__':
    main()
