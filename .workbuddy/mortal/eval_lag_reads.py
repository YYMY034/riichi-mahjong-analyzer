import argparse
import collections
import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

import mahjong_analyzer_complete as mac
import lag_reader as lr

HONORS = 'ESWNPFC'
HONOR_MT = {'E': 1, 'S': 2, 'W': 3, 'N': 4, 'P': 5, 'F': 6, 'C': 7}
SUIT_MT = {'m': 'man', 'p': 'pin', 's': 'sou'}


def to_mt(t):
    t = lr.norm_tile(t)
    if t in HONOR_MT:
        return mac.MahjongTile('honor', HONOR_MT[t])
    return mac.MahjongTile(SUIT_MT[t[-1]], int(t[0]))


def meld_equiv_and_desc(melds):
    out = []
    desc = []
    for m in melds:
        tiles = list(m.get('tiles') or [])
        kind = m.get('kind') or ''
        out.extend(tiles[:3])
        if kind in ('ankan', 'minkan', 'kakan'):
            desc.append({'tiles': list(tiles), 'type': 'kan',
                         'is_ankan': kind == 'ankan'})
        elif kind == 'pon':
            desc.append({'tiles': list(tiles), 'type': 'pon'})
        else:
            desc.append({'tiles': list(tiles), 'type': 'chi'})
    return out, desc


def is_menzen(melds):
    return all((m.get('kind') == 'ankan') for m in melds)


def rw_num(bakaze):
    return {'E': 1, 'S': 2, 'W': 3, 'N': 4}.get(bakaze, 1)


def sw_num(seat, oya):
    return ((int(seat) - int(oya)) % 4) + 1


def build_discard_snapshots(evs):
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
            melds[a].append({'tiles': cons + [tile], 'kind': t})
        elif t == 'daiminkan':
            cons = [lr.norm_tile(x) for x in (e.get('consumed') or [])]
            for x in cons:
                if x in hands[a]:
                    hands[a].remove(x)
            melds[a].append({'tiles': cons + [lr.norm_tile(e.get('pai'))],
                             'kind': 'minkan'})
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


def hand_has_shape(hand, shape):
    c = collections.Counter(lr.norm_tile(x) for x in hand)
    need = collections.Counter(lr.norm_tile(x) for x in shape)
    return all(c[k] >= v for k, v in need.items())


def is_wait_tile(seat, tile, snap):
    hand = snap['hands'][seat]
    melds = snap['melds'][seat]
    equiv, desc = meld_equiv_and_desc(melds)
    tiles = list(hand) + [tile] + equiv
    if len(tiles) != 14:
        return False
    try:
        detail = mac.YakuAnalyzer.analyze_yaku_detail(
            [to_mt(x) for x in tiles], winning_tile=to_mt(tile),
            is_menzen=is_menzen(melds),
            is_richi=bool(snap['riichi'][seat]),
            is_tsumo=False,
            round_wind=rw_num(snap['meta'].get('bakaze')),
            seat_wind=sw_num(seat, snap['meta'].get('oya', 0)),
            melds=desc)
    except Exception:
        return False
    if not detail.get('is_win_form'):
        return False
    if bool(snap['riichi'][seat]):
        return True
    return int(detail.get('total_han') or 0) > 0 or int(detail.get('yakuman') or 0) > 0


def load_mjson(path):
    return [json.loads(l) for l in open(path, encoding='utf-8') if l.strip()]


def verify_record(rec, snap):
    tile = lr.norm_tile(rec.get('tile'))
    kind = rec.get('kind')
    dseat = rec.get('discard_seat')
    my_seat = rec.get('my_seat')
    opps = [s for s in range(4) if s != dseat and s != my_seat]
    if kind == 'A':
        tgt = rec.get('target_seat')
        if tgt is None:
            tgt = (int(dseat) + 1) % 4
        shapes = rec.get('inferred_shapes') or lr.analyze_discard(
            tile, int(rec.get('seen') or 0), dseat).get('inferred_shapes')
        hand = snap['hands'][int(tgt)]
        for sh in shapes:
            if hand_has_shape(hand, sh):
                return True
        return False
    if kind.startswith('B'):
        for s in opps:
            if sum(1 for x in snap['hands'][s] if x == tile) >= 2:
                return True
        return False
    if kind == 'C':
        for s in opps:
            if is_wait_tile(s, tile, snap):
                return True
        return False
    return None


def duration_bucket(dt):
    if dt < 2.0:
        return '1.5-2.0s'
    if dt < 2.5:
        return '2.0-2.5s'
    if dt < 3.5:
        return '2.5-3.5s'
    return '3.5-7.0s'

def is_low_conf(r):
    if 'conf' in r:
        return r.get('conf') == 'low_conf'
    if 'low_conf' in r:
        return bool(r.get('low_conf'))
    kind = str(r.get('kind') or '')
    dt = float(r.get('dt') or 0.0)
    return (2.5 <= dt < 3.5) or kind in ('B1_pon', 'B2_pon', 'C')


def conf_group(r):
    try:
        if int(r.get('discard_seat')) == int(r.get('my_seat')):
            return 'self'
    except Exception:
        pass
    return 'low' if is_low_conf(r) else 'high'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--logs-dir', default=os.path.join(ROOT, 'logs'))
    ap.add_argument('--paipu-dir', default=os.path.join(ROOT, 'logs', 'paipu'))
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    recs = []
    for fp in sorted(glob.glob(os.path.join(args.logs_dir, 'lag_reads_*.jsonl'))):
        for l in open(fp, encoding='utf-8'):
            l = l.strip()
            if not l:
                continue
            try:
                recs.append(json.loads(l))
            except Exception:
                pass
    print('loaded lag records:', len(recs))
    by_game = collections.defaultdict(list)
    for i, r in enumerate(recs):
        by_game[str(r.get('game_uuid') or '')].append((i, r))
    results = {}
    n_unmatched = 0
    for u, items in by_game.items():
        if not u:
            for i, r in items:
                results[i] = None
            n_unmatched += len(items)
            continue
        mp = os.path.join(args.paipu_dir, u + '.mjson')
        if not os.path.isfile(mp):
            mp = os.path.join(args.paipu_dir, 'mjai', u + '.mjson')
        if not os.path.isfile(mp):
            for i, r in items:
                results[i] = None
            n_unmatched += len(items)
            continue
        try:
            evs = load_mjson(mp)
            snaps = build_discard_snapshots(evs)
        except Exception:
            for i, r in items:
                results[i] = None
            n_unmatched += len(items)
            continue
        key_snaps = collections.defaultdict(list)
        for sn in snaps:
            k = (str(sn['meta']['bakaze']), int(sn['meta']['kyoku']),
                 int(sn['meta']['honba']), int(sn['discard_seat']), sn['tile'])
            key_snaps[k].append(sn)
        used = set()
        for i, r in sorted(items, key=lambda x: float(x[1].get('ts') or 0)):
            _ds = r.get('discard_seat')
            _ds = -1 if _ds is None or _ds == '' else int(_ds)
            k = (str(r.get('bakaze')), int(r.get('kyoku') or 0),
                 int(r.get('honba') or 0), _ds,
                 lr.norm_tile(r.get('tile')))
            cands = [sn for sn in key_snaps.get(k, []) if sn['idx'] not in used]
            if not cands:
                results[i] = None
                continue
            pick = None
            for sn in cands:
                if sn.get('next_tsumo_by') is not None and \
                        int(sn['next_tsumo_by']) != (int(r.get('discard_seat')) + 1) % 4:
                    continue
                pick = sn
                break
            if pick is None:
                pick = cands[0]
            used.add(pick['idx'])
            try:
                hit = verify_record(r, pick)
            except Exception:
                hit = None
            res = {'matched': True, 'hit': hit, 'snap': pick['idx']}
            _kind = str(r.get('kind') or '')
            if _kind.startswith('B'):
                _t = lr.norm_tile(r.get('tile'))
                _opps = [s for s in range(4)
                         if s != int(r.get('discard_seat'))
                         and s != int(r.get('my_seat'))]
                _maxc = 0
                for _s in _opps:
                    _c = sum(1 for x in pick['hands'][_s] if x == _t)
                    if _c > _maxc:
                        _maxc = _c
                res['b_max'] = _maxc
                res['b_pair'] = (_maxc == 2)
                res['b_triple'] = (_maxc >= 3)
            results[i] = res
    agg_kind = collections.defaultdict(lambda: {'n': 0, 'matched': 0, 'hit': 0})
    agg_bucket = collections.defaultdict(lambda: {'n': 0, 'matched': 0, 'hit': 0})
    agg_conf = collections.defaultdict(lambda: {'n': 0, 'matched': 0, 'hit': 0})
    agg_conf_kind = collections.defaultdict(lambda: {'n': 0, 'matched': 0, 'hit': 0})
    for i, r in enumerate(recs):
        kind = str(r.get('kind') or '?')
        res = results.get(i)
        a = agg_kind[kind]
        a['n'] += 1
        bkey = (duration_bucket(float(r.get('dt') or 0.0)), kind)
        b = agg_bucket[bkey]
        b['n'] += 1
        cg = conf_group(r)
        c = agg_conf[cg]
        c['n'] += 1
        ck = (cg, kind)
        c2 = agg_conf_kind[ck]
        c2['n'] += 1
        if res and res.get('matched'):
            a['matched'] += 1
            b['matched'] += 1
            c['matched'] += 1
            c2['matched'] += 1
            if res.get('hit') is True:
                a['hit'] += 1
                b['hit'] += 1
                c['hit'] += 1
                c2['hit'] += 1
    lines = []
    kind_order = ('A', 'B1_pon_or_kan', 'B1_pon', 'B2_pon_or_kan',
                  'B2_pon', 'C', 'D')
    lines.append('## 按类别（A/B1/B2/C/D）真实命中率')
    lines.append('')
    lines.append('| 类别 | 条数 | 已匹配mjson | 真值命中 | Precision |')
    lines.append('|---|---|---|---|---|')
    for kind in kind_order:
        a = agg_kind.get(kind)
        if not a:
            continue
        prec = ('%.1f%%' % (100.0 * a['hit'] / a['matched'])) if a['matched'] else '—'
        lines.append('| %s | %d | %d | %d | %s |' % (
            kind, a['n'], a['matched'], a['hit'], prec))
    lines.append('')
    lines.append('## 高置信 / 低置信 / 自出牌（显示口径）')
    lines.append('')
    lines.append('| 分组 | 条数 | 已匹配 | 真值命中 | Precision |')
    lines.append('|---|---|---|---|---|')
    for cg in ('high', 'low', 'self'):
        c = agg_conf.get(cg)
        if not c:
            continue
        prec = ('%.1f%%' % (100.0 * c['hit'] / c['matched'])) if c['matched'] else '—'
        lines.append('| %s | %d | %d | %d | %s |' % (
            cg, c['n'], c['matched'], c['hit'], prec))
    hn = hm = hh = 0
    for kind in kind_order:
        if kind == 'D':
            continue
        c = agg_conf_kind.get(('high', kind))
        if c:
            hn += c['n']; hm += c['matched']; hh += c['hit']
    prec = ('%.1f%%' % (100.0 * hh / hm)) if hm else '—'
    lines.append('| high(非D，显示口径) | %d | %d | %d | %s |' % (hn, hm, hh, prec))
    lines.append('')
    lines.append('| 高置信类别 | 条数 | 已匹配 | 命中 | Precision |')
    lines.append('|---|---:|---:|---:|---:|')
    for kind in kind_order:
        c = agg_conf_kind.get(('high', kind))
        if not c:
            continue
        prec = ('%.1f%%' % (100.0 * c['hit'] / c['matched'])) if c['matched'] else '—'
        lines.append('| %s | %d | %d | %d | %s |' % (
            kind, c['n'], c['matched'], c['hit'], prec))
    lines.append('')
    lines.append('## B1/B2 精确命中率（全明牌校验对手暗手 ≥2 张）')
    lines.append('')
    lines.append('| 类别 | 条数 | 已匹配 | 暗手≥2张命中 | Precision | seen=1命中:2张碰 | seen=1命中:3张暗刻 | 暗刻占比 |')
    lines.append('|---|---|---|---|---|---|---|---|')
    for kind in ('B1_pon_or_kan', 'B1_pon', 'B2_pon_or_kan', 'B2_pon'):
        a = agg_kind.get(kind)
        if not a:
            continue
        n_pair = n_triple = 0
        for i, r in enumerate(recs):
            if str(r.get('kind') or '') != kind:
                continue
            if int(r.get('seen') or 0) != 1:
                continue
            res = results.get(i)
            if not res or not res.get('matched') or not res.get('hit'):
                continue
            if res.get('b_triple'):
                n_triple += 1
            elif res.get('b_pair'):
                n_pair += 1
        _tot = n_pair + n_triple
        ratio = ('%.1f%%' % (100.0 * n_triple / _tot)) if _tot else '—'
        prec = ('%.1f%%' % (100.0 * a['hit'] / a['matched'])) if a['matched'] else '—'
        lines.append('| %s | %d | %d | %d | %s | %d | %d | %s |' % (
            kind, a['n'], a['matched'], a['hit'], prec,
            n_pair, n_triple, ratio))
    lines.append('')
    lines.append('## 按停顿时长分桶')
    lines.append('')
    lines.append('| 时长桶 | 类别 | 条数 | 已匹配 | 命中 | Precision |')
    lines.append('|---|---|---|---|---|---|')
    for bk in ('1.5-2.0s', '2.0-2.5s', '2.5-3.5s', '3.5-7.0s'):
        for kind in kind_order:
            b = agg_bucket.get((bk, kind))
            if not b:
                continue
            prec = ('%.1f%%' % (100.0 * b['hit'] / b['matched'])) if b['matched'] else '—'
            lines.append('| %s | %s | %d | %d | %d | %s |' % (
                bk, kind, b['n'], b['matched'], b['hit'], prec))
    lines.append('')
    lines.append('## 候选 LAG_MIN_S 阈值（仅 A/B1/B2/C 非 D）')
    lines.append('')
    lines.append('| 阈值 | 条数 | 命中 | Precision |')
    lines.append('|---|---|---|---|')
    for thr in (1.5, 1.8, 2.0, 2.2, 2.5, 3.0):
        n = h = 0
        for i, r in enumerate(recs):
            _k = str(r.get('kind') or '')
            if not (_k == 'A' or _k == 'C' or _k.startswith('B')):
                continue
            if float(r.get('dt') or 0.0) < thr:
                continue
            res = results.get(i)
            if not res or not res.get('matched'):
                continue
            n += 1
            if res.get('hit') is True:
                h += 1
        prec = ('%.1f%%' % (100.0 * h / n)) if n else '—'
        lines.append('| >=%.1fs | %d | %d | %s |' % (thr, n, h, prec))
    lines.append('')
    lines.append('- 未匹配到牌谱的 lag 记录数: %d（缺 mjson 或缺 game_uuid）' % n_unmatched)
    txt = '\n'.join(lines) + '\n'
    print(txt)
    if args.out:
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        with open(args.out, 'w', encoding='utf-8') as f:
            f.write('# 线上读卡顿（Lag Reading）真值校准\n\n')
            f.write('- 生成时间: %s\n- 记录数: %d\n\n' % (
                time.strftime('%Y-%m-%d %H:%M:%S'), len(recs)))
            f.write(txt)
        print('saved', args.out)


if __name__ == '__main__':
    main()
