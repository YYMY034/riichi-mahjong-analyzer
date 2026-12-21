# -*- coding: utf-8 -*-
"""Mortal 的「每张牌放铳概率」—— 一个被忽略的、47183 条的外部标签。

★★ 为什么转向这个 ★★

T5 检验发现：放铳那张牌的 Q 损失比同局其他步高 1.297（配对 t=+2.36, p=0.018），
且 38.9% 的情况下它就是该局最差的一步（随机基线 12.6%）。
但**整局平均** Q 损失看不出差异 —— 因为放铳是一局 6 步里的一步，被平均掉了。

结论：**「放铳」是唯一可归因的结果信号，但它藏在决策级，不在局级。**
这正好说明「用局结果（赢没赢）当奖励」为什么必然失败，也指出了真正的路：
**直接在决策级学「这张牌有多危险」。**

而 logs/engine_review_best.json 里，Mortal 对每个 dahai 候选都给了：

    total_houjuu_hai_prob_now   这张牌**现在打出去的点炮概率**
    total_houjuu_hai_value_now  这张牌点炮的期望损失（点数）

实测覆盖：47497 个 dahai 候选里 47183 个有该字段 = **99.3%**。
中位 0.0035、p95 0.1057、max 0.6981 —— 是有区分度的连续量，不是常数。

本脚本检验三件事：

  D1  自洽性：真的放铳的那张牌，当时 Mortal 估的概率是否显著更高？
              （若不显著，说明这个字段不可信，整条路作废）
  D2  我们的打法忽略危险吗：实际出牌 vs Mortal 最优牌的放铳概率
  D3  危险度与 Q 的关系：Q 里有多少是「避免放铳」贡献的

输出 logs/danger_signal.json
"""
import glob
import io
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(TOOLS))
MJAI_DIR = os.path.join(ROOT, 'logs', 'mjai')
REVIEW = os.path.join(ROOT, 'logs', 'engine_review_best.json')
OUT = os.path.join(ROOT, 'logs', 'danger_signal.json')

sys.path.insert(0, HERE)
from replay_export import detect_layout, iter_game_events  # noqa: E402


def mean(x):
    return sum(x) / len(x) if x else float('nan')


def paired_t(d):
    n = len(d)
    if n < 2:
        return float('nan'), float('nan')
    m = mean(d)
    sd = math.sqrt(sum((x - m) ** 2 for x in d) / (n - 1))
    if sd < 1e-12:
        return float('nan'), float('nan')
    t = m / (sd / math.sqrt(n))
    return t, math.erfc(abs(t) / math.sqrt(2.0))


def pearson(x, y):
    n = len(x)
    if n < 3:
        return float('nan')
    mx, my = mean(x), mean(y)
    sx = math.sqrt(sum((a - mx) ** 2 for a in x))
    sy = math.sqrt(sum((b - my) ** 2 for b in y))
    if sx < 1e-12 or sy < 1e-12:
        return float('nan')
    return sum((x[i] - mx) * (y[i] - my) for i in range(n)) / (sx * sy)


def rankdata(v):
    n = len(v)
    order = sorted(range(n), key=lambda i: v[i])
    r = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and v[order[j + 1]] == v[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def spearman(x, y):
    return pearson(rankdata(x), rankdata(y))


def load_review():
    with io.open(REVIEW, encoding='utf-8') as f:
        return json.load(f)


def scan(path, rec):
    """返回 (decisions, lab)。

    decisions: [{'ev','actual','q_actual','q_best','hz_actual','hz_best',
                 'hz_max','hz_min','n_cand','q_regret'}]
    """
    pos_map, my = detect_layout(path, rec)
    per_ev = {}
    for r in rec:
        if r.get('seat') is None:
            continue
        if int(r['trigger_actor']) != int(r['seat']):
            continue
        cs = [c for c in (r.get('candidates') or [])
              if c.get('type') == 'dahai' and c.get('pai')]
        if len(cs) < 2:
            continue
        ev_i = pos_map.get(int(r['idx']))
        if ev_i is None:
            continue
        cand = {}
        for c in cs:
            rv = c.get('review') or {}
            cand[c['pai']] = {
                'q': float(c.get('q') or 0.0),
                'hz': float(rv.get('total_houjuu_hai_prob_now', float('nan'))),
                'hv': float(rv.get('total_houjuu_hai_value_now', float('nan'))),
            }
        per_ev[ev_i] = cand

    decs = []
    lab = {'my_ron': False, 'houjuu_ev': None}
    dahai_i = -1
    last_ev = None
    for ev in iter_game_events(path):
        t = ev.get('type')
        if t == 'start_kyoku':
            dahai_i = -1
            continue
        if t == 'dahai':
            dahai_i += 1
            act = int(ev.get('actor', -1))
            pai = ev.get('pai')
            if act == my and pai:
                last_ev = dahai_i
                cand = per_ev.get(dahai_i)
                if cand and pai in cand:
                    hzs = [v['hz'] for v in cand.values() if v['hz'] == v['hz']]
                    qs = [v['q'] for v in cand.values()]
                    bq = max(cand.values(), key=lambda v: v['q'])
                    decs.append({
                        'ev': dahai_i, 'actual': pai,
                        'q_actual': cand[pai]['q'],
                        'q_best': bq['q'],
                        'q_regret': bq['q'] - cand[pai]['q'],
                        'hz_actual': cand[pai]['hz'],
                        'hz_best': bq['hz'],           # Q 最优牌的危险度
                        'hz_max': max(hzs) if hzs else float('nan'),
                        'hz_min': min(hzs) if hzs else float('nan'),
                        'n_cand': len(cand),
                    })
            continue
        if t == 'hora':
            a, tg = int(ev.get('actor', -1)), int(ev.get('target', -1))
            if tg == my and a != my:
                lab['my_ron'] = True
                lab['houjuu_ev'] = last_ev
            break
        if t == 'ryukyoku':
            break
    return decs, lab


def main():
    rev = load_review()
    files = sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson')))
    games = []
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        rec = rev.get(name)
        if not rec:
            continue
        try:
            decs, lab = scan(path, rec)
        except Exception:
            continue
        if decs:
            games.append({'name': name, 'decs': decs, 'lab': lab})

    n_dec = sum(len(g['decs']) for g in games)
    print('可用 %d 局 / %d 个决策（每决策都带 Mortal 放铳概率）' % (len(games), n_dec))
    res = {'n_games': len(games), 'n_dec': n_dec}

    # ---------------- D1 自洽性 ----------------
    print('\n' + '=' * 62)
    print('D1  自洽性：真放铳的那张牌，Mortal 当时估的概率更高吗？')
    print('=' * 62)
    hz_hit, hz_other_mean, hz_other_max, diff_mean, rank_pct = [], [], [], [], []
    for g in games:
        if not g['lab']['my_ron']:
            continue
        hev = g['lab']['houjuu_ev']
        d = [x for x in g['decs'] if x['ev'] == hev]
        if not d:
            continue
        h = d[0]
        if h['hz_actual'] != h['hz_actual']:
            continue
        others = [x for x in g['decs'] if x['ev'] != hev
                  and x['hz_actual'] == x['hz_actual']]
        hz_hit.append(h['hz_actual'])
        if others:
            om = mean([x['hz_actual'] for x in others])
            hz_other_mean.append(om)
            hz_other_max.append(max(x['hz_actual'] for x in others))
            diff_mean.append(h['hz_actual'] - om)
        # 该牌在**同一决策**的所有候选里的危险度分位
        cand_hz = [h['hz_max'], h['hz_min']]
        rank_pct.append(1.0 if h['hz_actual'] >= h['hz_max'] - 1e-12 else 0.0)

    if hz_hit:
        t, p = paired_t(diff_mean)
        print('\n  放铳牌  n=%d' % len(hz_hit))
        print('    当时估的放铳概率   均值 %.4f  中位 %.4f'
              % (mean(hz_hit), sorted(hz_hit)[len(hz_hit) // 2]))
        print('    同局其他步         均值 %.4f'
              % mean(hz_other_mean))
        print('    配对差 %+.4f   配对 t=%+.2f  p=%.4g  %s'
              % (mean(diff_mean), t, p, '★显著★' if p < 0.05 else '不显著'))
        print('    放铳牌是「该步最危险的候选」比例：%.1f%%'
              % (100 * mean(rank_pct)))
        res['D1'] = {'n': len(hz_hit), 'mean_hit': mean(hz_hit),
                     'mean_other': mean(hz_other_mean),
                     'diff': mean(diff_mean), 't': t, 'p': p,
                     'is_max_ratio': mean(rank_pct)}
    else:
        print('  放铳样本不足')

    # ---------------- D2 我们忽略危险吗 ----------------
    print('\n' + '=' * 62)
    print('D2  我们的打法忽略危险吗：实际出牌 vs Mortal Q 最优牌')
    print('=' * 62)
    da, db = [], []
    worse_than_best = 0
    tot = 0
    for g in games:
        for d in g['decs']:
            if d['hz_actual'] != d['hz_actual'] or d['hz_best'] != d['hz_best']:
                continue
            da.append(d['hz_actual'])
            db.append(d['hz_best'])
            tot += 1
            if d['hz_actual'] > d['hz_best'] + 1e-9:
                worse_than_best += 1
    diffs = [da[i] - db[i] for i in range(tot)]
    t2, p2 = paired_t(diffs)
    print('\n  n=%d 个决策' % tot)
    print('    实际出牌的放铳概率      均值 %.4f' % mean(da))
    print('    Mortal Q 最优牌的放铳概率 均值 %.4f' % mean(db))
    print('    配对差 %+.4f   t=%+.2f  p=%.4g  %s'
          % (mean(diffs), t2, p2, '显著' if p2 < 0.05 else '不显著'))
    print('    实际牌比最优牌更危险的比例：%.1f%%' % (100 * worse_than_best / tot))
    res['D2'] = {'n': tot, 'mean_actual': mean(da), 'mean_best': mean(db),
                 'diff': mean(diffs), 't': t2, 'p': p2,
                 'worse_ratio': worse_than_best / tot}

    # ---------------- D3 危险度 vs Q ----------------
    print('\n' + '=' * 62)
    print('D3  危险度与 Q 的关系')
    print('=' * 62)
    hz, q, hv = [], [], []
    for g in games:
        for d in g['decs']:
            if d['hz_actual'] == d['hz_actual']:
                hz.append(d['hz_actual'])
                q.append(d['q_actual'])
    r_sp = spearman(hz, q)
    r_pe = pearson(hz, q)
    print('\n  候选级 n=%d' % len(hz))
    print('    Spearman(放铳概率, Q) = %+.4f' % r_sp)
    print('    Pearson (放铳概率, Q) = %+.4f' % r_pe)
    print('    → Q 越高越安全：%s' % ('成立' if r_sp < 0 else '不成立'))
    res['D3'] = {'n': len(hz), 'spearman': r_sp, 'pearson': r_pe}

    # 放铳概率的方差贡献：Q 损失里有多少来自危险度差
    print('\n  放铳概率本身的离散度（同一决策内）：')
    spreads = []
    for g in games:
        for d in g['decs']:
            if d['hz_max'] == d['hz_max'] and d['hz_min'] == d['hz_min']:
                spreads.append(d['hz_max'] - d['hz_min'])
    if spreads:
        spreads.sort()
        print('    决策内 max−min 的放铳概率差：中位 %.4f  p90 %.4f  均值 %.4f'
              % (spreads[len(spreads) // 2],
                 spreads[int(len(spreads) * 0.9)], mean(spreads)))
        res['D3']['spread_median'] = spreads[len(spreads) // 2]

    with io.open(OUT, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
