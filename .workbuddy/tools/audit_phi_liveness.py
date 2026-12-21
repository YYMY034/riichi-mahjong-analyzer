# -*- coding: utf-8 -*-
"""37 项 phi 的「活性」审计：哪几项其实从不影响排序

判据（关键）
────────────
对每一次决策，取**所有候选**的 `phi`。对某一项 k：
    `span_k = max(phi_k) - min(phi_k)`      候选间极差
若 `span_k == 0` ⇒ 该项对这次决策的所有候选给出**同一个数**
⇒ 它不改变排序（等于常量），权重 w_k 白给。

再把它放到量纲里看：
    `share_k = span_k / span_total_score`
`span_total_score` 是所有候选 `total_score` 的极差。`share_k` 就是
"这一项在'从最好到最差'这段差距里占多少"。

★为什么不能只看 w_k★
权重表里 `shanten_weight=50` 看着最大，但它只在"向听变化"时才非零；
`dora_value*6.0` 权重小，但宝牌几乎每手都有。**必须看实际 span。**

用法
────
  python audit_phi_liveness.py --games 30
  python audit_phi_liveness.py --games 30 --policy bbm
"""
import argparse
import os
import sys
import threading
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding='utf-8')

import bb_sim2 as S


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=30)
    ap.add_argument('--seed0', type=int, default=9000)
    ap.add_argument('--policy', default='bbm')
    a = ap.parse_args()

    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)
    app = bb.app

    # 每次决策一条：{phi_key: span}, span_total, n_cand
    ROWS = []
    orig = app._maybe_auto_play

    def patched(best_tile, *args, **kwargs):
        try:
            res = getattr(app, '_last_discard_results', None) or []
            if len(res) >= 2 and all('phi' in r for r in res):
                keys = list(res[0]['phi'].keys())
                spans = {}
                for k in keys:
                    vals = [float(r['phi'].get(k, 0.0) or 0.0) for r in res]
                    spans[k] = max(vals) - min(vals)
                ts = [float(r.get('total_score', 0.0) or 0.0) for r in res]
                ROWS.append({
                    'spans': spans,
                    'span_total': max(ts) - min(ts),
                    'n': len(res),
                    'top': str((res[0] or {}).get('tile')),
                })
        except Exception:
            pass
        return orig(best_tile, *args, **kwargs)

    app._maybe_auto_play = patched

    def run():
        for i in range(a.games):
            try:
                S.simulate_one(a.seed0 + i, a.policy, bb, mod)
            except Exception as e:
                print('  局 %d 异常 %r' % (i, e))

    th = threading.Thread(target=run, daemon=True)
    th.start()

    def _watch():
        if th.is_alive():
            app.root.after(150, _watch)
        else:
            app.root.quit()

    app.root.after(150, _watch)
    app.root.mainloop()
    th.join(timeout=30)
    bb.close()

    n = len(ROWS)
    print('\n' + '=' * 78)
    print('样本 %d 个决策点（%d 局，%d 候选以上）' % (n, a.games, 2))
    if not n:
        print('!! 没采到，检查挂点')
        return 1

    keys = list(ROWS[0]['spans'].keys())
    dead = []
    alive = []
    for k in keys:
        sp = [r['spans'][k] for r in ROWS]
        nz = sum(1 for x in sp if x > 1e-9)
        avg = sum(sp) / len(sp)
        mx = max(sp)
        # share：该项极差 / 总分极差（只统计总分极差>0 的决策）
        sh = [r['spans'][k] / r['span_total']
              for r in ROWS if r['span_total'] > 1e-9]
        sh_avg = sum(sh) / len(sh) if sh else 0.0
        rec = (k, 100.0 * nz / len(sp), avg, mx, 100.0 * sh_avg)
        if nz == 0:
            dead.append(rec)
        else:
            alive.append(rec)

    print('\n【按"占总分极差的份额"排序 —— 越低越像死特征】')
    print('%-16s %8s %10s %10s %8s' % ('phi 项', '非零%', '平均极差', '最大极差', '份额%'))
    for k, pct, avg, mx, sh in sorted(alive, key=lambda x: x[4]):
        flag = '  ← 极弱' if sh < 1.0 else ''
        print('%-16s %7.0f%% %10.2f %10.2f %7.1f%%%s'
              % (k, pct, avg, mx, sh, flag))

    if dead:
        print('\n【★恒为常量（候选间完全无差）★ %d 项】' % len(dead))
        for k, pct, avg, mx, sh in dead:
            print('  %-16s 从未非零' % k)

    # 累计贡献（正序累加，看几项就能解释 80% 的排序差）
    print('\n【影响力累计：前 N 项覆盖多少排序差】')
    tot = sum(x[4] for x in alive)
    acc = 0.0
    for i, (k, pct, avg, mx, sh) in enumerate(
            sorted(alive, key=lambda x: -x[4]), 1):
        acc += sh
        if i <= 12 or acc / max(tot, 1e-9) < 0.95:
            print('  %2d. %-16s %6.1f%%  （累计 %.0f%%）'
                  % (i, k, sh, 100.0 * acc / max(tot, 1e-9)))
        else:
            break
    print('=' * 78)
    return 0


if __name__ == '__main__':
    sys.exit(main())
