# -*- coding: utf-8 -*-
"""把「放铳概率差」折算成点数 —— 判断防守蒸馏值不值得做。

D2 已测出：我方实际出牌的放铳概率比 Mortal 最优牌高 0.0057/决策（t=12.29）。
但 0.0057 这个数不能直接判断值不值得做，要折成「每局多少点」。

折算方法：
    每局预期放铳损失 = Σ_我方决策 (该决策出牌的放铳概率 × 该牌的期望损失)
    对比「实际」与「Mortal 最优」两条线，差就是可回收的点数。

注意口径：Mortal 的 total_houjuu_hai_value_now 已经是「点炮的期望损失」，
所以 prob × value 是**该次出牌的放铳期望损失**（负值）。
"""
import glob
import io
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
MJAI_DIR = os.path.join(ROOT, 'logs', 'mjai')
REVIEW = os.path.join(ROOT, 'logs', 'engine_review_best.json')
OUT = os.path.join(ROOT, 'logs', 'danger_ev.json')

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


def main():
    rev = json.load(io.open(REVIEW, encoding='utf-8'))
    files = sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson')))

    per_game = []          # (ev_actual, ev_best, n_dec)
    all_hv, all_hz_act, all_hz_best = [], [], []
    # 按「本局是否放铳」拆开，看风险集中在哪
    ron_g, nron_g = [], []

    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        rec = rev.get(name)
        if not rec:
            continue
        try:
            pos_map, my = detect_layout(path, rec)
        except Exception:
            continue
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
            m = {}
            for c in cs:
                rv = c.get('review') or {}
                m[c['pai']] = (float(c.get('q') or 0.0),
                               float(rv.get('total_houjuu_hai_prob_now',
                                           float('nan'))),
                               float(rv.get('total_houjuu_hai_value_now',
                                           float('nan'))))
            per_ev[ev_i] = m

        # 逐决策
        ea = eb = 0.0
        nd = 0
        dahai_i = -1
        is_ron = False
        for ev in iter_game_events(path):
            t = ev.get('type')
            if t == 'start_kyoku':
                dahai_i = -1
                continue
            if t == 'dahai':
                dahai_i += 1
                if int(ev.get('actor', -1)) != my:
                    continue
                pai = ev.get('pai')
                m = per_ev.get(dahai_i)
                if not m or pai not in m:
                    continue
                qa, hza, hva = m[pai]
                bq, bhz, bhv = max(m.values(), key=lambda v: v[0])
                if not (hza == hza and bhz == bhz):
                    continue
                # 期望放铳损失（负值）；缺 value 用全局均值兜底，先记 NaN
                ea += hza * (hva if hva == hva else 0.0)
                eb += bhz * (bhv if bhv == bhv else 0.0)
                nd += 1
                all_hz_act.append(hza)
                all_hz_best.append(bhz)
                if hva == hva:
                    all_hv.append(hva)
                continue
            if t == 'hora':
                a, tg = int(ev.get('actor', -1)), int(ev.get('target', -1))
                if tg == my and a != my:
                    is_ron = True
                break
            if t == 'ryukyoku':
                break
        if nd == 0:
            continue
        per_game.append((ea, eb, nd))
        (ron_g if is_ron else nron_g).append((ea, eb, nd))

    if not per_game:
        print('没有可用数据')
        return 1

    n = len(per_game)
    dec_act = sum(x[0] for x in per_game) / n
    dec_best = sum(x[1] for x in per_game) / n
    diffs = [x[0] - x[1] for x in per_game]
    t, p = paired_t(diffs)

    print('=== 每局放铳期望损失（Mortal 口径，负数=损失）===')
    print('  局数 %d   平均每局可用决策 %.1f 个'
          % (n, mean([x[2] for x in per_game])))
    print('  实际打法        %+.3f 点/局' % dec_act)
    print('  Mortal 最优打法 %+.3f 点/局' % dec_best)
    print('  差（可回收）    %+.3f 点/局   t=%+.2f  p=%.4g'
          % (dec_act - dec_best, t, p))
    print('  年均 1000 局可回收 %.0f 点' % ((dec_act - dec_best) * 1000))

    print('\n  放铳局 n=%d   实际 %+.3f  最优 %+.3f'
          % (len(ron_g),
             mean([x[0] for x in ron_g]) if ron_g else 0,
             mean([x[1] for x in ron_g]) if ron_g else 0))
    print('  未放铳 n=%d   实际 %+.3f  最优 %+.3f'
          % (len(nron_g),
             mean([x[0] for x in nron_g]) if nron_g else 0,
             mean([x[1] for x in nron_g]) if nron_g else 0))

    if all_hv:
        print('\n  单次放铳的期望损失：均值 %+.2f 点  中位 %+.2f 点'
              % (mean(all_hv), sorted(all_hv)[len(all_hv) // 2]))
    print('\n  放铳概率：实际 %.4f  vs  最优 %.4f  （比值 %.2f 倍）'
          % (mean(all_hz_act), mean(all_hz_best),
             mean(all_hz_act) / max(1e-9, mean(all_hz_best))))

    json.dump({'n_games': n, 'ev_actual': dec_act, 'ev_best': dec_best,
               'diff': dec_act - dec_best, 't': t, 'p': p,
               'hz_actual': mean(all_hz_act), 'hz_best': mean(all_hz_best),
               'houjuu_value_mean': mean(all_hv) if all_hv else None},
              io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
