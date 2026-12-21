# -*- coding: utf-8 -*-
"""在真实黑盒对局里验证「前两名决断器」—— 离线 Q 损失之外的第二道验证。

★★ 为什么还需要这个 ★★

train_q.py 的 +0.0704 (t=+4.09) 是在**牌谱回放**上算的：
  · 牌谱的 φ 由主程序在"那一刻的场面"重放算出，是真实的
  · 但整局并没有真的按新策略打下去
  ⇒ 它证明"在这 962 个静态局面上，新选择比 Σφ 更接近 Mortal"，
    不证明"打完整局会更好"。

本脚本用 bb_selfplay 跑真实对局（四家全算法、melds=True、后台线程），
比较 NN 开/关两组的和了率、平均番、放铳率、EV，同 seed 配对。

★判据（与项目历史口径一致）★
    配对 EV 差 > 0 且 t > 2.0；和了率 ≥ 基线 − 5pt；平均番不降。
    另外必须报「NN 改动决策的局数」—— v1 就是死在"几乎没改动"上
    （r3 的 60 局里只有 2 局和基线不同，四项指标完全相同）。

用法：
  python eval_pair.py --games 40          # 40 局配对（约 5 分钟）
  python eval_pair.py --games 40 --off    # 只跑基线，确认环境
"""
import argparse
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(TOOLS))


def _worker(wid, seeds, use_nn, out_dir, tag):
    os.environ['ZSMJ_NO_LOCK'] = '1'
    if use_nn:
        os.environ['ZSMJ_NN_POLICY'] = '1'
    else:
        os.environ.pop('ZSMJ_NN_POLICY', None)
    sys.path.insert(0, TOOLS)
    sys.path.insert(0, HERE)
    import bb_selfplay as SP
    import bb_sim2 as S

    mod = S.load_mod()
    SP.set_mod(mod)
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)
    rows = []
    n_flip = 0
    n_dec = 0

    def run():
        nonlocal n_flip, n_dec
        brains = {s: SP.AlgoBrain(bb, 'P%d' % (i + 1), melds=True)
                  for i, s in enumerate(SP.SEATS)}
        # 包一层统计"决策有没有被 NN 改动"
        orig = bb.decide

        def _dec(*a, **kw):
            best, verdict, diag = orig(*a, **kw)
            cands = getattr(bb.app, '_last_candidates', None) or []
            nonlocal n_flip, n_dec
            if cands:
                n_dec += 1
                if any(c.get('nn_pair_flip') for c in cands):
                    n_flip += 1
            return best, verdict, diag
        bb.decide = _dec
        try:
            for seed in seeds:
                r = SP.simulate_game(seed, brains)
                me = r['seats']['south']
                rows.append({'seed': seed,
                             'delta': me['delta'],
                             'win': bool(me['win']),
                             'han': me['han'],
                             'dealin': bool(me['dealin']),
                             'tenpai': bool(me['tenpai']),
                             'riichi': bool(me['riichi']),
                             'result': str(r.get('result', ''))})
        finally:
            bb.decide = orig

    th = threading.Thread(target=run, daemon=True)
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()
    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    try:
        th.join(timeout=60)
        bb.close()
    except Exception:
        pass
    with open(os.path.join(out_dir, 'p_%s_w%d.json' % (tag, wid)), 'w',
              encoding='utf-8') as f:
        json.dump({'rows': rows, 'n_flip': n_flip, 'n_dec': n_dec}, f,
                  ensure_ascii=False)


def _sum(rows):
    n = max(1, len(rows))
    w = [r for r in rows if r['win']]
    return {'n': len(rows),
            'win': len(w) / n,
            'han': (sum(r['han'] for r in w) / len(w)) if w else 0.0,
            'dealin': sum(1 for r in rows if r['dealin']) / n,
            'tenpai': sum(1 for r in rows if r['tenpai']) / n,
            'ev': sum(r['delta'] for r in rows) / n}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=40)
    ap.add_argument('--seed0', type=int, default=9500)
    ap.add_argument('--procs', type=int, default=2)
    ap.add_argument('--off', action='store_true', help='只跑基线')
    args = ap.parse_args()

    import multiprocessing as mp
    out_dir = os.path.join(HERE, 'eval_out')
    os.makedirs(out_dir, exist_ok=True)
    seeds = list(range(args.seed0, args.seed0 + args.games))
    res = {}
    for tag, use in (('base', False), ('cand', not args.off)):
        if args.off and tag == 'cand':
            continue
        chunks = [seeds[w::args.procs] for w in range(args.procs)]
        procs = [mp.Process(target=_worker,
                            args=(w, chunks[w], use, out_dir, tag))
                 for w in range(args.procs)]
        t0 = time.time()
        for p in procs:
            p.start()
        for p in procs:
            p.join(timeout=3600)
            if p.is_alive():
                p.terminate()
        rows, flips, decs = [], 0, 0
        for w in range(args.procs):
            fp = os.path.join(out_dir, 'p_%s_w%d.json' % (tag, w))
            if os.path.exists(fp):
                with open(fp, encoding='utf-8') as f:
                    d = json.load(f)
                rows.extend(d['rows'])
                flips += d.get('n_flip', 0)
                decs += d.get('n_dec', 0)
        res[tag] = rows
        s = _sum(rows)
        print('[%s] n=%d 和了 %5.1f%% 番 %.2f 听牌 %5.1f%% 放铳 %5.1f%% EV %+6.0f '
              '| NN改动 %d/%d (%.1f%%)  (%.0fs)'
              % (tag, s['n'], s['win'] * 100, s['han'], s['tenpai'] * 100,
                 s['dealin'] * 100, s['ev'], flips, decs,
                 flips / max(1, decs) * 100, time.time() - t0))

    if 'cand' not in res:
        return 0

    bd = {r['seed']: r['delta'] for r in res['base']}
    cd = {r['seed']: r['delta'] for r in res['cand']}
    common = sorted(set(bd) & set(cd))
    d = [cd[s] - bd[s] for s in common]
    n = len(d)
    if n >= 2:
        m = sum(d) / n
        sd = (sum((x - m) ** 2 for x in d) / (n - 1)) ** 0.5 or 1e-9
        t = m / (sd / (n ** 0.5))
    else:
        m = t = 0.0
    sb, sc = _sum(res['base']), _sum(res['cand'])
    diff_games = [s for s in common
                  if bd[s] != cd[s]]
    print('\n配对检验（n=%d）：EV %+.0f 点/局  t=%+.2f  %s'
          % (n, m, t, '显著' if abs(t) >= 2.05 else '不显著'))
    print('结果不同的局数：%d / %d = %.1f%%'
          % (len(diff_games), n, len(diff_games) / max(1, n) * 100))
    print('和了率 %.1f%% → %.1f%%（%+.1fpt）  平均番 %.2f → %.2f（%+.2f）'
          % (sb['win'] * 100, sc['win'] * 100, (sc['win'] - sb['win']) * 100,
             sb['han'], sc['han'], sc['han'] - sb['han']))
    print('放铳率 %.1f%% → %.1f%%（%+.1fpt）  听牌率 %.1f%% → %.1f%%'
          % (sb['dealin'] * 100, sc['dealin'] * 100,
             (sc['dealin'] - sb['dealin']) * 100,
             sb['tenpai'] * 100, sc['tenpai'] * 100))
    ok_ev = m > 0 and t > 2.0
    ok_win = sc['win'] >= sb['win'] - 0.05
    ok_han = sc['han'] >= sb['han'] - 1e-9
    print('判据：EV>0且t>2 [%s]  和了不降 [%s]  番不降 [%s]  ⇒ %s'
          % ('Y' if ok_ev else 'N', 'Y' if ok_win else 'N', 'Y' if ok_han else 'N',
             '通过' if (ok_ev and ok_win and ok_han) else '未通过'))
    fp = os.path.join(ROOT, 'logs', 'nn_eval_pair.json')
    with open(fp, 'w', encoding='utf-8') as f:
        json.dump({'n': n, 'ev_diff': m, 't': t,
                   'win_ok': ok_win, 'han_ok': ok_han,
                   'diff_games': len(diff_games),
                   'base': res['base'], 'cand': res['cand']}, f,
                  ensure_ascii=False)
    print('→ %s' % fp)
    return 0


if __name__ == '__main__':
    sys.exit(main())
