# -*- coding: utf-8 -*-
"""配对自博弈：EV 通道开 / 关，到底哪个更「赢」

为什么不用 akochan/Mortal 判
──────────────────────────────
用户 2026-10-29 原话：
  > "ako 和 mortal 也不一定就一定正确吧，我觉得自从引入这俩后我们就一直输"

这两个只做**离线评审**（主程序里 `akochan`/`mortal` 只出现在注释里，生产链一行都没读）。
但 **2026-10-26 同一天**发生两件事：① `engine_review_best.json` 11:35 生成（引入这俩）；
② `_EV_TERM_WEIGHT` 从 0.0 置 **1.0 开闸**，而开闸的校准依据正是 akochan 的
「Top1 一致率 57.8%」和「翻案 EV 排名」—— 用 akochan 的尺子调的参数。

所以拿 akochan/Mortal 的 regret 去验收 EV 通道 = **让考官给自己出的题打分**。
本脚本换尺子：**同牌山、同对手，只切 `_EV_TERM_WEIGHT`**，看真实的和了率 / 放铳率 /
点数收支。bb_sim2 的对手在两种设置下是同一套人，差异只能归因于策略。

★为什么不走 bb_sim2 的 `uk` 机制★
`BlackBox._apply_model` / `_apply_uk` 都用 `hasattr(mod, k)` **只认模块级常量**，
而 `_EV_TERM_WEIGHT` 是 `CompleteMahjongRecordEnhancedGUI` 的**类属性** ⇒ 传进去
会被静默忽略（不报错、不生效），A/B 会得出"两者完全一样"的假结论。
本脚本直接 `setattr` 到类上。

用法
────
  python ab_ev_term.py --games 80 --policy bbm
  python ab_ev_term.py --games 80 --policy bbm --tag evab1
"""
import argparse
import json
import os
import statistics as st
import sys
import threading
import time

import bb_sim2 as S

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))


def _summ(rows):
    ok = [r for r in rows if r.get('result') != 'exc']
    n = len(ok) or 1
    def rate(k):
        return sum(1 for r in ok if r.get(k)) / n
    def avg(k):
        v = [r.get(k) for r in ok if isinstance(r.get(k), (int, float))]
        return (sum(v) / len(v)) if v else 0.0
    return {
        'n': len(ok), 'exc': len(rows) - len(ok),
        'win': rate('our_win'), 'dealin': rate('our_dealin'),
        'tenpai': rate('tenpai_reached'), 'riichi': rate('our_riichi'),
        'han': avg('our_han'), 'delta': avg('our_delta'),
        'melds': avg('our_melds'),
        'delta_sd': st.pstdev([r.get('our_delta') or 0 for r in ok]) if len(ok) > 1 else 0.0,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=80)
    ap.add_argument('--seed0', type=int, default=7000)
    ap.add_argument('--policy', default='bbm')
    ap.add_argument('--tag', default='evab')
    a = ap.parse_args()

    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)
    app = bb.app
    _W0 = GUI._EV_TERM_WEIGHT
    print('当前生产值 _EV_TERM_WEIGHT = %r' % (_W0,))
    print('配对 %d 局 × 2 臂，策略 %s，seed %d..%d'
          % (a.games, a.policy, a.seed0, a.seed0 + a.games - 1))

    ARMS = [('W%d' % int(round(w * 10)), w) for w in (1.0, 0.0)]
    out = {'policy': a.policy, 'games': a.games, 'seed0': a.seed0, 'arms': {}}
    RAW = {}

    def run():
        for tag, w in ARMS:
            GUI._EV_TERM_WEIGHT = w
            rows = []
            t0 = time.time()
            for g in range(a.games):
                seed = a.seed0 + g
                try:
                    r = S.simulate_one(seed, a.policy, bb, mod)
                except Exception as e:
                    r = {'seed': seed, 'result': 'exc', 'exc': repr(e)}
                rows.append(r)
                if (g + 1) % 20 == 0:
                    print('  [%s] %d/%d  %.0fs' % (tag, g + 1, a.games,
                                                   time.time() - t0), flush=True)
            RAW[tag] = rows
            out['arms'][tag] = _summ(rows)
            print('  [%s] 完成，用时 %.0fs' % (tag, time.time() - t0), flush=True)
        GUI._EV_TERM_WEIGHT = _W0

    th = threading.Thread(target=run, daemon=True)
    th.start()
    app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            app.root.after(200, _watch)
        else:
            app.root.quit()

    app.root.after(200, _watch)
    app.root.mainloop()
    th.join(timeout=30)
    bb.close()

    # ---- 配对统计（同 seed 逐局做差）----
    A = {r['seed']: r for r in RAW.get('W10', [])}
    B = {r['seed']: r for r in RAW.get('W0', [])}
    pair = sorted(set(A) & set(B))
    d_win = [1 if A[s].get('our_win') and not B[s].get('our_win') else
             (-1 if B[s].get('our_win') and not A[s].get('our_win') else 0)
             for s in pair]
    d_deal = [(-1 if A[s].get('our_dealin') and not B[s].get('our_dealin') else
               (1 if B[s].get('our_dealin') and not A[s].get('our_dealin') else 0))
              for s in pair]
    d_pts = [(A[s].get('our_delta') or 0) - (B[s].get('our_delta') or 0) for s in pair]
    def mean(v):
        return sum(v) / len(v) if v else 0.0
    def se(v):
        return (st.pstdev(v) / (len(v) ** .5)) if len(v) > 1 else 0.0
    out['paired'] = {
        'n': len(pair),
        'd_win_rate': mean(d_win), 'd_win_se': se(d_win),
        'd_deal_rate': mean(d_deal), 'd_deal_se': se(d_deal),
        'd_pts_mean': mean(d_pts), 'd_pts_se': se(d_pts),
        'w_better_games': sum(1 for x in d_pts if x > 0),
        'w_worse_games': sum(1 for x in d_pts if x < 0),
    }

    fn = os.path.join(HERE, '..', 'tmp', '_%s.json' % a.tag)
    with open(fn, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)

    print('\n' + '=' * 76)
    print('配对自博弈（同牌山同对手，只切 _EV_TERM_WEIGHT）')
    print('=' * 76)
    hdr = '  %-8s %6s %8s %8s %9s %7s %7s %9s' % (
        '臂', '局', '和了率', '放铳率', '平均收支', '听牌率', '立直率', '平均番')
    print(hdr)
    for tag, _w in ARMS:
        s = out['arms'][tag]
        print('  %-8s %6d %7.1f%% %7.1f%% %+9.0f %6.1f%% %6.1f%% %9.2f'
              % (tag, s['n'], s['win'] * 100, s['dealin'] * 100,
                 s['delta'], s['tenpai'] * 100, s['riichi'] * 100, s['han']))
    p = out['paired']
    print('\n配对差（W10 − W0，正 = EV 开闸更好）  n=%d' % p['n'])
    print('  和了率  %+6.1f%%  ±%.1f%%' % (p['d_win_rate'] * 100, p['d_win_se'] * 100))
    print('  放铳率  %+6.1f%%  ±%.1f%%（正 = 开闸更容易放铳）'
          % (p['d_deal_rate'] * 100, p['d_deal_se'] * 100))
    print('  点数    %+7.0f   ±%.0f' % (p['d_pts_mean'], p['d_pts_se']))
    print('  逐局点数：开闸更好 %d 局 / 更差 %d 局'
          % (p['w_better_games'], p['w_worse_games']))
    print('→ %s' % fn)
    return 0


if __name__ == '__main__':
    sys.exit(main())
