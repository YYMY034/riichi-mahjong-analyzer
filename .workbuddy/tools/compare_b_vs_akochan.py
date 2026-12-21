# -*- coding: utf-8 -*-
"""三方对比（口径 b）：我方算法真排序 × akochan × 实战切牌，同一批 tsumo 决策点

与 three_way_compare.py（口径 a，拿实战切牌当我方代理）并列，不替代它。

输入：
    --ako     akochan 决策表（ako_batch.json / engine_review.json）
    --probe   口径 (b) 探针产物（offline_discard_probe.py 输出）
    --ako-st  akochan 状态表（用于剔除对齐不可信的局）
输出：
    控制台表 + 可选 JSON（含逐点明细，供报告抽样引用）

口径纪律（报告里每个数字都要能追溯）：
  · 只统计 **tsumo 切牌**决策点；鸣牌决策不在此表
  · 配对：tsumo 决策 ↔ 其后我方第一条 dahai（**不是 trigger_pai**，那是摸到的牌）
  · 牌面归一化：'5mr' -> '5m'（赤五只多 1 番，牌型价值同 5；我方 is_red 也不参与比较）
  · 默认**只保留 coverage==1.0 的局**：outputs>triggers 的局（akochan 一个决策吐多条
    数组）会让 zip 对齐整体错位，那些局的 Top1 不可信 —— 宁可样本小，不要脏数据
  · q_regret = best_q − q(候选)。q 是 akochan 的期望得点，所以：
      - 单看它只能回答「我方离 akochan 最优有多远」，**不能**证明我方更强
      - 但可做**配对比较**：同一点上 regret(我方) vs regret(实战)，
        我方更低 ⇒ 在 akochan 的评价函数下，我方比人打得更接近最优
  · 我方 Top1 不在 akochan 候选表里 ⇒ 记 unrated（通常是明显劣手被 akochan 剪枝）
"""
import argparse
import io
import json
import statistics as st


def norm(t):
    if not t:
        return None
    return t[:-1] if t.endswith('r') else t


def load(p):
    with io.open(p, encoding='utf-8') as f:
        return json.load(f)


def analyse(ako, probe, ako_st, only_clean=True):
    pts = []
    skipped = {'no_clean': 0, 'no_ako': 0, 'no_my': 0, 'no_actual': 0,
               'empty_ako': 0, 'can_win': 0}
    for g, recs in probe.items():
        if not recs or recs[0].get('_error'):
            continue
        if only_clean:
            s = (ako_st or {}).get(g) or {}
            if abs((s.get('coverage') or 0) - 1.0) > 1e-6:
                skipped['no_clean'] += len(recs)
                continue
        ako_by_idx = {d.get('idx'): d for d in (ako.get(g) or [])}
        for r in recs:
            if r.get('empty'):
                skipped['no_my'] += 1
                continue
            if r.get('can_win'):
                skipped['can_win'] += 1
                continue
            a = ako_by_idx.get(r.get('idx'))
            if not a:
                skipped['no_ako'] += 1
                continue
            cands = [c for c in (a.get('candidates') or []) if c.get('pai')]
            if not cands:
                skipped['empty_ako'] += 1
                continue
            actual = norm(r.get('actual'))
            if not actual:
                skipped['no_actual'] += 1
                continue
            qmap = {}
            for c in cands:
                qmap.setdefault(norm(c['pai']), c.get('q') or 0.0)
            best_q = max(qmap.values())
            ako_rank = [norm(c['pai']) for c in cands]
            my1 = norm(r['my_top1'])
            my3 = [norm(x) for x in (r.get('my_top3') or [])]
            pts.append({
                'game': g, 'idx': r.get('idx'), 'kyoku': r.get('kyoku'),
                'junme': r.get('junme'),
                'actual': actual, 'my1': my1, 'my3': my3,
                'ako1': ako_rank[0], 'ako3': ako_rank[:3],
                'm1_hit': my1 == actual,
                'm3_hit': actual in my3,
                'a1_hit': ako_rank[0] == actual,
                'a3_hit': actual in ako_rank[:3],
                'agree1': my1 == ako_rank[0],
                'my_in_ako3': my1 in ako_rank[:3],
                'reg_my': (best_q - qmap[my1]) if my1 in qmap else None,
                'reg_actual': best_q - qmap.get(actual, best_q),
                'q_my': qmap.get(my1),
                'q_actual': qmap.get(actual),
                'best_q': best_q,
            })
    return pts, skipped


def rate(xs):
    return (sum(1 for x in xs if x) / len(xs)) if xs else 0.0


def agg(pts):
    n = len(pts)
    if not n:
        return {'n': 0}
    reg_my = [p['reg_my'] for p in pts if p['reg_my'] is not None]
    reg_ac = [p['reg_actual'] for p in pts]
    both = [(p['reg_my'], p['reg_actual']) for p in pts if p['reg_my'] is not None]
    better = sum(1 for a, b in both if a < b - 1e-9)
    worse = sum(1 for a, b in both if a > b + 1e-9)
    tie = len(both) - better - worse
    srt = sorted(reg_my)
    return {
        'n': n,
        'my1_hit': rate([p['m1_hit'] for p in pts]),
        'my3_hit': rate([p['m3_hit'] for p in pts]),
        'ako1_hit': rate([p['a1_hit'] for p in pts]),
        'ako3_hit': rate([p['a3_hit'] for p in pts]),
        'agree_top1': rate([p['agree1'] for p in pts]),
        'my_in_ako3': rate([p['my_in_ako3'] for p in pts]),
        'unrated': sum(1 for p in pts if p['reg_my'] is None) / n,
        'reg_my_mean': (sum(reg_my) / len(reg_my)) if reg_my else None,
        'reg_my_median': st.median(reg_my) if reg_my else None,
        'reg_my_p90': srt[int(len(srt) * 0.9)] if srt else None,
        'reg_actual_mean': sum(reg_ac) / len(reg_ac),
        'reg_actual_median': st.median(reg_ac),
        'paired_n': len(both),
        'paired_my_better': better / len(both) if both else 0,
        'paired_my_worse': worse / len(both) if both else 0,
        'paired_tie': tie / len(both) if both else 0,
        'mean_gain_vs_actual': ((sum(b - a for a, b in both) / len(both))
                                if both else None),
    }


PCT_KEYS = ('hit', 'agree', 'in_ako', 'paired', 'unrated')


def fmt(k, v):
    if v is None:
        return '-'
    if any(x in k for x in PCT_KEYS):
        return '%.1f%%' % (v * 100)
    return '%.4f' % v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ako', required=True)
    ap.add_argument('--probe', required=True)
    ap.add_argument('--ako-st')
    ap.add_argument('--out', default='')
    ap.add_argument('--all', action='store_true', help='不剔除 coverage!=1 的局')
    args = ap.parse_args()

    ako, probe = load(args.ako), load(args.probe)
    ako_st = load(args.ako_st) if args.ako_st else None

    pts, skipped = analyse(ako, probe, ako_st, only_clean=not args.all)
    a = agg(pts)
    a_all = agg(analyse(ako, probe, ako_st, only_clean=False)[0])

    print('=' * 76)
    print('三方对比 · 口径(b)：我方算法真排序 × akochan × 实战切牌')
    print('=' * 76)
    print('样本：%d 个 tsumo 决策点（探针覆盖 %d 局；默认仅 coverage==1.0 的局）'
          % (a['n'], len(probe)))
    print('剔除：%s' % skipped)
    print()
    print('%-24s %12s %12s' % ('指标', '干净子样本', '全样本'))
    print('-' * 76)
    rows = [
        ('我方 Top1 == 实战', 'my1_hit'),
        ('我方 Top3 含实战', 'my3_hit'),
        ('akochan Top1 == 实战', 'ako1_hit'),
        ('akochan Top3 含实战', 'ako3_hit'),
        ('双方 Top1 一致', 'agree_top1'),
        ('我方Top1 ∈ ako Top3', 'my_in_ako3'),
        ('我方Top1 未入ako候选', 'unrated'),
        ('q-regret 我方 均值', 'reg_my_mean'),
        ('q-regret 我方 中位', 'reg_my_median'),
        ('q-regret 我方 p90', 'reg_my_p90'),
        ('q-regret 实战 均值', 'reg_actual_mean'),
        ('q-regret 实战 中位', 'reg_actual_median'),
        ('配对 我方更优', 'paired_my_better'),
        ('配对 实战更优', 'paired_my_worse'),
        ('配对 打平', 'paired_tie'),
    ]
    for label, k in rows:
        print('%-24s %12s %12s' % (label, fmt(k, a.get(k)), fmt(k, a_all.get(k))))
    if a.get('mean_gain_vs_actual') is not None:
        print('\n配对均值：同一决策点上，akochan 口径下我方推荐期望得点 − 实战切牌 = '
              '%+.4f（n=%d）' % (a['mean_gain_vs_actual'], a['paired_n']))

    if args.out:
        with io.open(args.out, 'w', encoding='utf-8') as f:
            json.dump({'summary': {'clean': a, 'all': a_all, 'skipped': skipped},
                       'points': pts}, f, ensure_ascii=False)
        print('\n-> %s（含 %d 个逐点明细）' % (args.out, len(pts)))


if __name__ == '__main__':
    main()
