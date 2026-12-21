# -*- coding: utf-8 -*-
"""配对评估：候选 ckpt（ZSMJ_NN_POLICY=1）vs 基线（NN 关），同 seed 配对。

口径与 bb_train.py eval / 历史基线完全一致：
  1 算法座位（simulate_one 'bb'，melds=False）+ 3 牌效机器人，~8.5s/局；
  seed 从 --seed0（默认 9500）开始 —— ★与采样 9000 起的区间绝不重叠★。
  4 进程并行 ⇒ 60 局/侧 ≈ 2.5 分钟，两侧 <6 分钟。

判据（交接规格 4.7，三条全中才算赢）：
  配对 EV 差 > 0 且 t > 2.0；和了率 ≥ 基线 − 5pt；平均番数不降。

用法：python evaluator.py --games 60 --seed0 9500 --procs 4 --round 1
"""
import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)                # .workbuddy/tools
ROOT = os.path.dirname(os.path.dirname(TOOLS))


def _eval_worker(wid, cand, seed_list, tag, out_dir):
    """子进程主线程跑一个 seed 切片（tkinter 模式照抄 bb_train.eval）。"""
    t0 = time.time()
    os.environ['ZSMJ_NO_LOCK'] = '1'
    if cand:
        os.environ['ZSMJ_NN_POLICY'] = '1'
    else:
        os.environ.pop('ZSMJ_NN_POLICY', None)
    sys.path.insert(0, TOOLS)
    sys.path.insert(0, HERE)
    import threading
    import bb_sim2 as S

    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    S.POLICY['_base'] = {'decider': 'bb', 'melds': False}
    bb = S.BlackBox(mod, GUI)
    rows = []

    def work():
        for seed in seed_list:
            r = S.simulate_one(seed, 'bb', bb, mod)
            rows.append({
                'seed': r.get('seed', seed),
                'delta': r.get('our_delta', 0),
                'win': bool(r.get('our_win')),
                'han': r.get('our_han', 0),
                'dealin': bool(r.get('our_dealin')),
                'tenpai': r.get('our_tenpai_turn') is not None,
                'riichi': bool(r.get('our_riichi')),
                'result': str(r.get('result', '')),
            })

    th = threading.Thread(target=work, daemon=True)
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
    with open(os.path.join(out_dir, 'eval_%s_w%d.json' % (tag, wid)),
              'w', encoding='utf-8') as f:
        json.dump({'rows': rows, 'elapsed': time.time() - t0}, f,
                  ensure_ascii=False)


def _summarize(rows):
    n = max(1, len(rows))
    wins = [r for r in rows if r['win']]
    return {
        'n': len(rows),
        'win_rate': len(wins) / n,
        'avg_han': (sum(r['han'] for r in wins) / len(wins)) if wins else 0.0,
        'dealin_rate': sum(1 for r in rows if r['dealin']) / n,
        'tenpai_rate': sum(1 for r in rows if r['tenpai']) / n,
        'ev': sum(r['delta'] for r in rows) / n,
    }


def _same_replay(a, b):
    """两局结果是否逐字段完全一致（判断 NN 有没有真的改动决策）。"""
    keys = ('delta', 'win', 'han', 'dealin', 'tenpai', 'riichi', 'result')
    return all(a.get(k) == b.get(k) for k in keys)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=60)
    ap.add_argument('--seed0', type=int, default=9500)
    ap.add_argument('--procs', type=int, default=4)
    ap.add_argument('--round', default='r1')
    args = ap.parse_args()

    import multiprocessing as mp
    out_dir = os.path.join(HERE, 'eval_out')
    os.makedirs(out_dir, exist_ok=True)

    results = {}
    for tag, cand in (('base', False), ('cand', True)):
        t0 = time.time()
        chunks = [list(range(args.seed0 + w, args.seed0 + args.games, args.procs))
                  for w in range(args.procs)]
        procs = [mp.Process(target=_eval_worker,
                            args=(w, cand, chunks[w], tag, out_dir))
                 for w in range(args.procs)]
        for p in procs:
            p.start()
        for p in procs:
            p.join(timeout=3600)
            if p.is_alive():
                p.terminate()
        rows = []
        for w in range(args.procs):
            fp = os.path.join(out_dir, 'eval_%s_w%d.json' % (tag, w))
            if os.path.exists(fp):
                with open(fp, encoding='utf-8') as f:
                    rows.extend(json.load(f)['rows'])
        results[tag] = rows
        s = _summarize(rows)
        print('[%s] n=%d 和了 %5.1f%% 番 %.2f 听牌 %5.1f%% 放铳 %5.1f%% EV %+6.0f  (%.0fs)'
              % (tag, s['n'], s['win_rate'] * 100, s['avg_han'],
                 s['tenpai_rate'] * 100, s['dealin_rate'] * 100, s['ev'],
                 time.time() - t0))

    bd = {r['seed']: r['delta'] for r in results['base']}
    cd = {r['seed']: r['delta'] for r in results['cand']}
    common = sorted(set(bd) & set(cd))
    d = [cd[s] - bd[s] for s in common]
    n = len(d)
    if n >= 2:
        m = sum(d) / n
        sd = math.sqrt(sum((x - m) ** 2 for x in d) / (n - 1)) or 1e-9
        t = m / (sd / math.sqrt(n))
    else:
        m, t = 0.0, 0.0
    sb, sc = _summarize(results['base']), _summarize(results['cand'])
    print('\n配对检验（同 seed，n=%d）：EV %+.0f 点/局  t=%+.2f  %s'
          % (n, m, t, '显著' if abs(t) >= 2.05 else '不显著'))

    # ★NN 到底有没有改动决策？★
    # v1 的死因之一就是"几乎没改"：r3 的 60 局里只有 2 局和基线不同，
    # 四项指标完全相同，看起来像"效果差"，实际是"根本没动"。
    # 必须把这一项显式打出来，否则又一个循环会白跑。
    bmap = {r['seed']: r for r in results['base']}
    amap = {r['seed']: r for r in results['cand']}
    diff_games = [s for s in common if not _same_replay(bmap[s], amap[s])]
    diff_pct = len(diff_games) / max(1, n) * 100
    print('NN 改动决策的局数：%d / %d = %.1f%%'
          % (len(diff_games), n, diff_pct))
    if diff_pct < 3.0:
        print('  !! 几乎没改动（<3%%）⇒ 和 v1 同样的病：修正量压得太小，'
              'NN 等于没接线。先看 trainer 报的 "corr 组内 std" 是否落在 30~60%%')

    win_ok = sc['win_rate'] >= sb['win_rate'] - 0.05
    han_ok = sc['avg_han'] >= sb['avg_han'] - 1e-9
    print('判据：EV>0且t>2.0 [%s]  和了率不降 [%s]  平均番不降 [%s]'
          % ('Y' if (m > 0 and t > 2.0) else 'N', 'Y' if win_ok else 'N',
             'Y' if han_ok else 'N'))

    logs = os.path.join(ROOT, 'logs')
    os.makedirs(logs, exist_ok=True)
    fp = os.path.join(logs, 'nn_eval_%s.json' % args.round)
    with open(fp, 'w', encoding='utf-8') as f:
        json.dump({'round': args.round, 'n': n, 'ev_diff': m, 't': t,
                   'win_ok': win_ok, 'han_ok': han_ok,
                   'diff_games': len(diff_games),
                   'diff_pct': diff_pct,
                   'base': results['base'], 'cand': results['cand']},
                  f, ensure_ascii=False)
    print('→ %s' % fp)
    return 0


if __name__ == '__main__':
    sys.exit(main())
