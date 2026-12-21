# -*- coding: utf-8 -*-
import io
import os
import sys
import random
import time
import math

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
_w = sys.stdout
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.chdir(ROOT)
os.environ.setdefault('ZSMJ_NO_LOCK', '1')

import bb_sim2

mod = bb_sim2.load_mod(None)
app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app
T = mod.MahjongTile
SEATS = bb_sim2.SEATS
KINDS = bb_sim2.KINDS

N_EVENTS = int(os.environ.get('FLOW_EVAL_N', '200'))
SEED0 = int(os.environ.get('FLOW_EVAL_SEED', '47000'))


def drop_kind(hand, idx):
    for j, t in enumerate(hand):
        if bb_sim2.t2i(t) == idx:
            return hand.pop(j)
    return hand.pop()


def play(rng):
    wall = bb_sim2.build_wall(rng, T)
    hands = [wall[13 * i:13 * i + 13] for i in range(4)]
    dead = wall[52:66]
    live = wall[66:]
    discs = [[] for _ in range(4)]
    rich = [False] * 4
    events = []
    turn = 0
    while live:
        s = turn % 4
        turn += 1
        t = live.pop(0)
        hands[s].append(t)
        if rich[s]:
            hands[s].pop()
            discs[s].append(t)
            continue
        idx = bb_sim2.eff_discard_index(hands[s], [])
        disc = drop_kind(hands[s], idx)
        discs[s].append(disc)
        c = bb_sim2.counts_of(hands[s])
        if bb_sim2.shanten(c, 0) == 0:
            waits = bb_sim2.wait_tiles(list(hands[s]), 0)
            own = set(bb_sim2.t2i(x) for x in discs[s])
            seen = list(c)
            for q in range(4):
                seen = [a + b for a, b in zip(seen, bb_sim2.counts_of(discs[q]))]
            lv = sum(max(0, 4 - seen[i]) for i in waits)
            if waits and lv > 0 and not (waits & own):
                rich[s] = True
                events.append(dict(seat=s, hand=list(hands[s]), all_hands=[list(h) for h in hands],
                                   all_discs=[list(d) for d in discs], dora=dead[0], left=len(live)))
    return events


def tables_for(ev, me, flow):
    names = {i: SEATS[i] for i in range(4)}
    disc = {names[i]: list(ev['all_discs'][i]) for i in range(4)}
    rich = [names[ev['seat']]]
    app._setup_seat(names[me], list(ev['all_hands'][me]), disc, {s: [] for s in SEATS},
                    ev['dora'], rich, False)
    a = app.app
    a._riichi_turn = {names[ev['seat']]: len(ev['all_discs'][ev['seat']]) - 1}
    a.tiles_left = ev['left']
    mod.MC_FLOW_ON = bool(flow)
    data = a._mc_get_tables(force=True)
    return (data.get('tables') or {}).get(names[ev['seat']])


def danger(p, kind):
    pe = min(0.32, p.get(kind, 0.0) * GUI._mc_bias(T(*kind)))
    return max(0, min(10, int(round(pe * 33.0))))


def evaluate(ev, me, rng):
    W = set(KINDS[i] for i in bb_sim2.wait_tiles(list(ev['hand']), 0))
    safe = set((t.suit, t.value) for t in ev['all_discs'][ev['seat']])
    mine = set((t.suit, t.value) for t in ev['all_hands'][me])
    off = tables_for(ev, me, False)
    on = tables_for(ev, me, True)
    if not off or not on or not off.get('p_ron') or not on.get('p_ron'):
        return None
    po, pn = off['p_ron'], on['p_ron']
    rest = [k for k in KINDS if k not in safe and k not in W]
    ws = [k for k in KINDS if k in W]
    out = dict(n=len(safe), nw=len(W))
    for tag, p in (('off', po), ('on', pn)):
        win = 0.0
        tot = 0
        for w in ws:
            for x in rest:
                tot += 1
                win += 1.0 if p.get(w, 0.0) > p.get(x, 0.0) else (0.5 if p.get(w, 0.0) == p.get(x, 0.0) else 0.0)
        out['auc_' + tag] = win / tot if tot else None
        top = sorted(KINDS, key=lambda k: (-p.get(k, 0.0), k))
        top = [k for k in top if k not in safe][:3]
        out['top3_' + tag] = 1 if any(k in W for k in top) else 0
        out['pw_' + tag] = sum(p.get(w, 0.0) for w in ws) / max(1, len(ws))
    cands = sorted(mine - safe)
    if not cands:
        return None
    for tag, p in (('off', po), ('on', pn)):
        ds = sorted((danger(p, k), rng.random(), k) for k in cands)
        out['pick_' + tag] = 1 if ds[0][2] in W else 0
        out['min_' + tag] = ds[0][0]
    return out


if __name__ == '__main__':
    t0 = time.time()
    rng = random.Random(SEED0)
    rows = []
    games = 0
    while len(rows) < N_EVENTS and games < 4000:
        games += 1
        for ev in play(rng):
            me = rng.choice([q for q in range(4) if q != ev['seat']])
            r = evaluate(ev, me, rng)
            if r:
                rows.append(r)
            if len(rows) >= N_EVENTS:
                break
    n = len(rows)
    print('样本 %d 个立直局面（%d 局）| 立直家平均牌河 %.1f 张，平均待牌 %.2f 种 | 用时 %.0fs' % (
        n, games, sum(r['n'] for r in rows) / max(1, n), sum(r['nw'] for r in rows) / max(1, n),
        time.time() - t0))


def mean(rs, key):
    v = [r[key] for r in rs if r.get(key) is not None]
    return sum(v) / len(v) if v else float('nan')


if __name__ == '__main__':
    print('待牌排序 AUC（真待牌概率高于非待牌的概率）: 关 %.4f → 开 %.4f' % (mean(rows, 'auc_off'), mean(rows, 'auc_on')))
    print('真待牌进前 3 的比例:                      关 %.3f → 开 %.3f' % (mean(rows, 'top3_off'), mean(rows, 'top3_on')))
    print('真待牌的平均估计概率:                     关 %.4f → 开 %.4f' % (mean(rows, 'pw_off'), mean(rows, 'pw_on')))
    both = [r for r in rows if 'pick_off' in r]
    print('「打手里最安全的一张」正好打到真待牌上（=必点炮）: %d 个局面 关 %.3f → 开 %.3f' % (
        len(both), mean(both, 'pick_off'), mean(both, 'pick_on')))
    hard = [r for r in both if r['min_off'] >= 4]
    print('  其中旧模型判定"全手危4+"的 %d 个局面: 关 %.3f → 开 %.3f' % (
        len(hard), mean(hard, 'pick_off'), mean(hard, 'pick_on')))
    mid = [r for r in both if 1 <= r['min_off'] <= 3]
    print('  其中旧模型最安全牌 危1-3 的 %d 个局面: 关 %.3f → 开 %.3f' % (
        len(mid), mean(mid, 'pick_off'), mean(mid, 'pick_on')))
    g = [r for r in both if r['min_on'] > r['min_off']]
    b = [r for r in both if r['min_on'] < r['min_off']]
    print('  开启后"手里最安全牌" 危险分变高的 %d 个、变低的 %d 个' % (len(g), len(b)))
    nb = sum(1 for r in both if r['pick_off'] != r['pick_on'])
    print('  开启后换牌的 %d 个局面里：关打中 %d → 开打中 %d' % (
        nb, sum(r['pick_off'] for r in both if r['pick_off'] != r['pick_on']),
        sum(r['pick_on'] for r in both if r['pick_off'] != r['pick_on'])))
