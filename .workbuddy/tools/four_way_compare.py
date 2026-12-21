# -*- coding: utf-8 -*-
"""四方对比：我方算法（口径 b）× akochan × Mortal × 实战切牌

为什么必须两把尺子：每个引擎的 q 是自己的评价函数，用它评自己永远最优。
真正的交叉检验是**互相评**：Mortal 给我方/akochan/实战的推荐打分，
akochan 给 Mortal 的推荐打分 —— 这才叫"谁的推荐更好"。

口径纪律：
  · 只统计 tsumo 切牌决策点；三份数据都按「该局 tsumo 决策的事件序」**序位配对**
    （★不能用 idx★：akochan 的 idx 数全部 trigger，Mortal 的 idx 只数它自己
      真出招的决策，两者不同源；实测 425 局 tsumo 计数 425/425 完全一致，
      序位配对是安全的）
  · 只用 akochan coverage==1.0 的局（对齐可信），且 Mortal tsumo 决策数与之一致
  · 牌面归一化 5mr -> 5m
  · q 只在**同一判官内部**比较，绝不跨引擎比较绝对数值

用法：
    python four_way_compare.py --ako logs/engine_review_best.json \
        --ako-st logs/engine_review_best_status.json \
        --mortal logs/mortal_review.json \
        --probe .workbuddy/tmp/probe_b440.json --out .workbuddy/tmp/four_way.json
"""
import argparse
import io
import json
import statistics as st


def norm(t):
    return t[:-1] if t and t.endswith('r') else t


def load(p):
    with io.open(p, encoding='utf-8') as f:
        return json.load(f)


def rank_of(dec):
    """-> (rank列表, {pai: q})；按 q 降序，缺 q 视为 0"""
    cands = [c for c in (dec.get('candidates') or []) if c.get('pai')]
    cands.sort(key=lambda c: -(c.get('q') or 0.0))
    rank, qmap = [], {}
    for c in cands:
        p = norm(c['pai'])
        if p in qmap:
            continue
        qmap[p] = c.get('q') or 0.0
        rank.append(p)
    return rank, qmap


def build(ako, ako_st, mortal, probe):
    pts = []
    skip = {'no_clean': 0, 'no_mortal': 0, 'count_mismatch': 0, 'no_actual': 0,
            'can_win': 0}
    for g, prs in probe.items():
        if not isinstance(prs, list) or not prs or prs[0].get('_error'):
            continue
        cov = ((ako_st or {}).get(g) or {}).get('coverage')
        if cov is None or abs(cov - 1.0) > 1e-6:
            skip['no_clean'] += 1
            continue
        a_all = ako.get(g)
        m_all = mortal.get(g)
        if not isinstance(a_all, list) or not isinstance(m_all, list):
            skip['no_mortal'] += 1
            continue
        a_tsu = [d for d in a_all if d.get('trigger_type') == 'tsumo']
        m_tsu = [d for d in m_all if d.get('trigger_type') == 'tsumo']
        pr = [r for r in prs if not r.get('empty')]
        if not (len(a_tsu) == len(m_tsu) == len(pr)):
            skip['count_mismatch'] += 1
            continue
        for a, m, r in zip(a_tsu, m_tsu, pr):
            if r.get('can_win'):
                skip['can_win'] += 1
                continue
            actual = norm(r.get('actual'))
            if not actual:
                skip['no_actual'] += 1
                continue
            a_rank, a_q = rank_of(a)
            m_rank, m_q = rank_of(m)
            if not a_rank or not m_rank:
                continue
            my1 = norm(r.get('my_top1'))
            my3 = [norm(x) for x in (r.get('my_top3') or [])]
            strat = {'MY': my1, 'HUMAN': actual,
                     'AKO': a_rank[0], 'MORTAL': m_rank[0]}
            rec = {
                'game': g, 'junme': r.get('junme'), 'actual': actual,
                'my1': my1, 'my3': my3,
                'ako1': a_rank[0], 'ako3': a_rank[:3],
                'mo1': m_rank[0], 'mo3': m_rank[:3],
                'm1_hit': my1 == actual, 'm3_hit': actual in my3,
                'a1_hit': a_rank[0] == actual, 'a3_hit': actual in a_rank[:3],
                'o1_hit': m_rank[0] == actual, 'o3_hit': actual in m_rank[:3],
                'agree_ma': my1 == a_rank[0], 'agree_mm': my1 == m_rank[0],
                'agree_ao': a_rank[0] == m_rank[0],
                'all3': my1 == a_rank[0] == m_rank[0],
                'my_in_ako3': my1 in a_rank[:3], 'my_in_mo3': my1 in m_rank[:3],
                'reg': {},
            }
            for jname, qmap in (('ako', a_q), ('mortal', m_q)):
                if not qmap:
                    continue
                best = max(qmap.values())
                for sname, pai in strat.items():
                    rec['reg']['%s|%s' % (jname, sname)] = (
                        best - qmap[pai]) if pai in qmap else None
            pts.append(rec)
    return pts, skip


def rate(xs):
    return sum(1 for x in xs if x) / len(xs) if xs else 0.0


def summarise(pts):
    n = len(pts)
    out = {'n': n}
    for k in ('m1_hit', 'm3_hit', 'a1_hit', 'a3_hit', 'o1_hit', 'o3_hit',
              'agree_ma', 'agree_mm', 'agree_ao', 'all3',
              'my_in_ako3', 'my_in_mo3'):
        out[k] = rate([p[k] for p in pts])
    # 判官 × 策略 的 regret 表
    reg = {}
    for judge in ('ako', 'mortal'):
        for s in ('MY', 'HUMAN', 'AKO', 'MORTAL'):
            v = [p['reg'].get('%s|%s' % (judge, s)) for p in pts]
            v = [x for x in v if x is not None]
            if v:
                reg['%s|%s' % (judge, s)] = {
                    'n': len(v), 'mean': sum(v) / len(v), 'median': st.median(v)}
    out['regret'] = reg
    # 配对：同一判官下两个策略谁更优
    pair = {}
    for judge in ('ako', 'mortal'):
        for x, y in (('MY', 'HUMAN'), ('MY', 'AKO'), ('MY', 'MORTAL'),
                     ('AKO', 'MORTAL'), ('HUMAN', 'MORTAL')):
            diffs = []
            for p in pts:
                a = p['reg'].get('%s|%s' % (judge, x))
                b = p['reg'].get('%s|%s' % (judge, y))
                if a is None or b is None:
                    continue
                diffs.append(b - a)      # >0 ⇒ x 更优（y 的 regret 更大）
            if not diffs:
                continue
            m = sum(diffs) / len(diffs)
            sd = st.pstdev(diffs)
            se = sd / (len(diffs) ** 0.5) if len(diffs) > 1 else 0.0
            pair['%s|%s_vs_%s' % (judge, x, y)] = {
                'n': len(diffs), 'mean_gain': m,
                'ci95': [m - 1.96 * se, m + 1.96 * se],
                'x_win': rate([d > 1e-9 for d in diffs]),
                'y_win': rate([d < -1e-9 for d in diffs]),
                'tie': rate([abs(d) <= 1e-9 for d in diffs]),
            }
    out['paired'] = pair
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ako', required=True)
    ap.add_argument('--ako-st', required=True)
    ap.add_argument('--mortal', required=True)
    ap.add_argument('--probe', required=True)
    ap.add_argument('--out', default='')
    args = ap.parse_args()

    ako = load(args.ako)
    ako_st = load(args.ako_st)
    mortal = load(args.mortal)
    probe = load(args.probe)
    # part2 补丁（如果有）
    try:
        p2 = load(args.mortal.replace('.json', '_part2.json'))
        mortal.update(p2)
    except Exception:
        pass

    pts, skip = build(ako, ako_st, mortal, probe)
    s = summarise(pts)

    print('=' * 84)
    print('四方对比 · 口径(b)：我方算法 × akochan × Mortal × 实战切牌')
    print('=' * 84)
    print('样本 %d 个 tsumo 决策点；剔除 %s' % (s['n'], skip))
    print()
    print('【一】各引擎 Top1/Top3 命中实战')
    print('  我方      Top1 %5.1f%%  Top3 %5.1f%%' % (s['m1_hit'] * 100, s['m3_hit'] * 100))
    print('  akochan   Top1 %5.1f%%  Top3 %5.1f%%' % (s['a1_hit'] * 100, s['a3_hit'] * 100))
    print('  Mortal    Top1 %5.1f%%  Top3 %5.1f%%' % (s['o1_hit'] * 100, s['o3_hit'] * 100))
    print()
    print('【二】两两 Top1 一致率')
    print('  我方 vs akochan %.1f%%   我方 vs Mortal %.1f%%   akochan vs Mortal %.1f%%'
          % (s['agree_ma'] * 100, s['agree_mm'] * 100, s['agree_ao'] * 100))
    print('  三方 Top1 全一致 %.1f%%' % (s['all3'] * 100))
    print('  我方 Top1 ∈ akochan Top3 %.1f%%   ∈ Mortal Top3 %.1f%%'
          % (s['my_in_ako3'] * 100, s['my_in_mo3'] * 100))
    print()
    print('【三】交叉评判：每个判官眼里各策略的平均 regret（越小越好）')
    hdr = '  %-8s %10s %10s %10s %10s' % ('判官', '我方', '实战', 'akochan', 'Mortal')
    print(hdr)
    for judge, label in (('ako', 'akochan'), ('mortal', 'Mortal')):
        cells = []
        for sname in ('MY', 'HUMAN', 'AKO', 'MORTAL'):
            v = s['regret'].get('%s|%s' % (judge, sname))
            cells.append('%.4f' % v['mean'] if v else '-')
        print('  %-8s %10s %10s %10s %10s' % (label, *cells))
    print()
    print('【四】配对显著性（同一判官、同一决策点，正=前者更优）')
    for k, v in s['paired'].items():
        print('  %-26s Δ=%+.4f  CI95[%+.4f,%+.4f]  n=%d  胜 %.1f%% / 负 %.1f%% / 平 %.1f%%'
              % (k, v['mean_gain'], v['ci95'][0], v['ci95'][1], v['n'],
                 v['x_win'] * 100, v['y_win'] * 100, v['tie'] * 100))

    if args.out:
        with io.open(args.out, 'w', encoding='utf-8') as f:
            json.dump({'summary': s, 'skipped': skip, 'points': pts}, f,
                      ensure_ascii=False)
        print('\n-> %s（含 %d 个逐点明细）' % (args.out, len(pts)))


if __name__ == '__main__':
    main()
