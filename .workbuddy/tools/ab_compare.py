# -*- coding: utf-8 -*-
"""A/B 消融对比：同一批决策点，两版我方排序（基线 vs 摘掉某个后处理分区）

用途：回答「这份对比数据对算法到底有没有用」——
      有用的判据是能一键 A/B、3 分钟内看到分层指标怎么变，而不是那张排名表。

用法：
    python ab_compare.py --base .workbuddy/tmp/probe_b440.json \
        --alt .workbuddy/tmp/probe_b440_noguard.json \
        --ako logs/engine_review_best.json \
        --ako-st logs/engine_review_best_status.json \
        --mortal logs/mortal_review.json
"""
import argparse
import io
import json


def norm(t):
    return t[:-1] if t and t.endswith('r') else t


def load(p):
    with io.open(p, encoding='utf-8') as f:
        return json.load(f)


def rank_q(dec):
    c = [x for x in (dec.get('candidates') or []) if x.get('pai')]
    c.sort(key=lambda x: -(x.get('q') or 0.0))
    rank, q = [], {}
    for x in c:
        p = norm(x['pai'])
        if p in q:
            continue
        q[p] = x.get('q') or 0.0
        rank.append(p)
    return rank, q


def bk(j):
    return '1-6' if j <= 6 else ('7-12' if j <= 12 else ('13-18' if j <= 18 else '19+'))


def collect(probe, ako, st, mortal):
    """-> {(game, ordinal): dict}，只取对齐可信的局"""
    out = {}
    for g, prs in probe.items():
        if not isinstance(prs, list) or not prs:
            continue
        cov = ((st.get(g) or {}).get('coverage') or 0)
        if abs(cov - 1.0) > 1e-6:
            continue
        a = [d for d in (ako.get(g) or []) if d.get('trigger_type') == 'tsumo']
        m = [d for d in (mortal.get(g) or [])
             if isinstance(d, dict) and d.get('trigger_type') == 'tsumo']
        p = [r for r in prs if isinstance(r, dict) and not r.get('empty')]
        if not (len(a) == len(m) == len(p)):
            continue
        for i, (da, dm, r) in enumerate(zip(a, m, p)):
            if r.get('can_win') or not r.get('my_top1'):
                continue
            out[(g, i)] = {
                'junme': r.get('junme') or 0,
                'actual': norm(r.get('actual')),
                'my1': norm(r.get('my_top1')),
                'ako': rank_q(da), 'mo': rank_q(dm),
            }
    return out


def score(rec):
    """算出该点在各判官下的 regret 与命中"""
    a_rank, a_q = rec['ako']
    m_rank, m_q = rec['mo']
    d = {'m1_hit': rec['my1'] == rec['actual'], 'my1': rec['my1']}
    for name, q, rank in (('ako', a_q, a_rank), ('mo', m_q, m_rank)):
        if not q:
            continue
        best = max(q.values())
        d[name + '_my'] = (best - q[rec['my1']]) if rec['my1'] in q else None
        d[name + '_human'] = (best - q[rec['actual']]) if rec['actual'] in q else None
        d[name + '_my1_eq'] = rank and rank[0] == rec['my1']
    return d


def agg(rows, judge):
    v = [r[judge + '_my'] for r in rows if r.get(judge + '_my') is not None]
    h = [r[judge + '_human'] for r in rows if r.get(judge + '_human') is not None]
    if not v:
        return None
    return {
        'n': len(v),
        'my': sum(v) / len(v),
        'human': sum(h) / len(h) if h else None,
        'gap': (sum(h) / len(h) - sum(v) / len(v)) if h else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', required=True)
    ap.add_argument('--alt', required=True)
    ap.add_argument('--ako', required=True)
    ap.add_argument('--ako-st', required=True)
    ap.add_argument('--mortal', required=True)
    ap.add_argument('--label-base', default='基线')
    ap.add_argument('--label-alt', default='消融版')
    args = ap.parse_args()

    ako, st = load(args.ako), load(args.ako_st)
    mortal = load(args.mortal)
    try:
        mortal.update(load(args.mortal.replace('.json', '_part2.json')))
    except Exception:
        pass

    B = collect(load(args.base), ako, st, mortal)
    A = collect(load(args.alt), ako, st, mortal)
    keys = sorted(set(B) & set(A))
    print('可比决策点 %d（基线 %d / 消融 %d）' % (len(keys), len(B), len(A)))

    rb = [dict(score(B[k]), junme=B[k]['junme']) for k in keys]
    ra = [dict(score(A[k]), junme=A[k]['junme']) for k in keys]

    print()
    print('%-9s %-8s %6s %10s %10s %10s %10s' % (
        '巡目', '判官', 'n', '基线我方', '消融我方', '基线gap', '消融gap'))
    for band in ('1-6', '7-12', '13-18', '19+', 'ALL'):
        sel = (lambda r: True) if band == 'ALL' else (lambda r, b=band: bk(r['junme']) == b)
        bb = [r for r in rb if sel(r)]
        aa = [r for r in ra if sel(r)]
        for judge, jn in (('ako', 'akochan'), ('mo', 'Mortal')):
            g1, g2 = agg(bb, judge), agg(aa, judge)
            if not g1 or not g2:
                continue
            print('%-9s %-8s %6d %10.4f %10.4f %+10.4f %+10.4f' % (
                band, jn, g1['n'], g1['my'], g2['my'], g1['gap'], g2['gap']))

    # 命中实战 & 变化方向
    h1 = sum(1 for r in rb if r['m1_hit']) / len(rb)
    h2 = sum(1 for r in ra if r['m1_hit']) / len(ra)
    chg = sum(1 for x, y in zip(rb, ra) if x.get('my1') != y.get('my1'))
    print()
    print('Top1 == 实战：基线 %.1f%% → 消融 %.1f%%' % (h1 * 100, h2 * 100))
    print('Top1 发生改变的决策点：%d / %d = %.1f%%'
          % (chg, len(rb), chg / len(rb) * 100))

    # 只在"守门真的改过主意"的点上量化效果（配对 CI）
    import statistics as stt
    for band in ('1-6', '7-12', '13-18', 'ALL'):
        sel = (lambda r: True) if band == 'ALL' else (lambda r, b=band: bk(r['junme']) == b)
        bb = [r for r in rb if sel(r)]
        aa = [r for r in ra if sel(r)]
        idx_b = {(x['junme'], i): x for i, x in enumerate(bb)}
        idx_a = {(x['junme'], i): x for i, x in enumerate(aa)}
        for judge in ('ako', 'mo'):
            diffs = []
            for i, x in enumerate(bb):
                y = aa[i]
                if x.get('my1') == y.get('my1'):
                    continue
                a1, a2 = x.get(judge + '_my'), y.get(judge + '_my')
                if a1 is None or a2 is None:
                    continue
                diffs.append(a1 - a2)     # >0 ⇒ 消融版更好
            if not diffs:
                continue
            m = sum(diffs) / len(diffs)
            sd = stt.pstdev(diffs) if len(diffs) > 1 else 0
            se = sd / (len(diffs) ** 0.5) if diffs else 0
            print('  %-6s %-8s 变点 n=%4d  消融版改善 %+.4f  CI95[%+.4f,%+.4f]  更好 %d / 更差 %d'
                  % (band, judge, len(diffs), m, m - 1.96 * se, m + 1.96 * se,
                     sum(1 for d in diffs if d > 1e-9),
                     sum(1 for d in diffs if d < -1e-9)))


if __name__ == '__main__':
    main()
