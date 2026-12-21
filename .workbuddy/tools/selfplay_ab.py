# -*- coding: utf-8 -*-
"""金间 vs 玉间 A/B 自对弈（黑盒）——同 seed 双打配对。

设计：
  · 每个 seed 打两局：A=金间档（KINGDOM_MODE 默认 True），B=玉间档
    （model={'KINGDOM_MODE': False} 按局覆写）；四家同档同桌、座位相同
    ⇒ 每座位的 ΔEV 配对差只归因于模式（座位偏差在配对中抵消）。
  · simulate_game 用 seed 建牌山 rng ⇒ 同 seed 两局同一副牌，配对成立。
  · 红线：ZSMJ_NO_LOCK 在 import 前设置；mp.Process（Pool 不是主线程，
    tkinter 挂）；四家 melds=True；decide() 走后台线程+mainloop 心跳。
  · 累积：logs/selfplay_games.jsonl（逐行）+ logs/selfplay_state.json
    （按天累积的聚合 + 配对 t）。

用法：
  python selfplay_ab.py --minutes 26 --procs 4 --seed0 20000
  python selfplay_ab.py --minutes 3 --procs 2 --seed0 20000 --smoke
"""
import argparse
import json
import math
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
LOGS = os.path.join(ROOT, 'logs')


def _worker(wid, minutes, seed0, procs, out_path):
    os.environ['ZSMJ_NO_LOCK'] = '1'
    os.environ.pop('ZSMJ_NN_POLICY', None)      # 纯算法 A/B，不带 NN 层
    sys.path.insert(0, HERE)
    import bb_sim2 as S
    import bb_selfplay as SP

    mod = S.load_mod()
    SP.set_mod(mod)
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)
    rows = []
    status = {'worker': wid, 'games': 0, 'fallback': 0, 'error': None}

    def work():
        t_end = time.time() + minutes * 60
        gi = 0
        brains_k = {s: SP.AlgoBrain(bb, 'P%d' % (SP.SEATS.index(s) + 1),
                                    model=None, melds=True)
                    for s in SP.SEATS}
        brains_j = {s: SP.AlgoBrain(bb, 'P%d' % (SP.SEATS.index(s) + 1),
                                    model={'KINGDOM_MODE': False}, melds=True)
                    for s in SP.SEATS}
        try:
            while time.time() < t_end:
                seed = seed0 + wid + procs * gi
                for mode, brains in (('kingdom', brains_k),
                                     ('jade', brains_j)):
                    r = SP.simulate_game(seed, dict(brains))
                    for s in SP.SEATS:
                        st = r['seats'][s]
                        rows.append({
                            'seed': seed, 'mode': mode,
                            'seat': SP.SEATS.index(s),
                            'delta': st['delta'],
                            'win': int(bool(st['win'])), 'han': st['han'],
                            'riichi': int(bool(st['riichi'])),
                            'dealin': int(bool(st['dealin'])),
                            'tenpai': int(bool(st['tenpai']))})
                    status['games'] += 1
                    status['fallback'] = sum(getattr(b, 'n_fallback', 0)
                                             for b in brains_k.values())
                gi += 1
                with open(out_path, 'a', encoding='utf-8') as f:
                    for r_ in rows[-8:]:
                        f.write(json.dumps(r_, ensure_ascii=False) + '\n')
        except Exception as e:
            import traceback
            status['error'] = '%s | %s' % (e, traceback.format_exc()[-400:])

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
    return rows, status


def _agg(rows):
    """rows → {mode: {ev,win,riichi,dealin,tenpai,n}}"""
    out = {}
    for r in rows:
        m = out.setdefault(r['mode'], dict(n=0, ev=0.0, win=0, riichi=0,
                                           dealin=0, tenpai=0, han=0, h_n=0))
        m['n'] += 1
        m['ev'] += r['delta']
        m['win'] += r['win']
        m['riichi'] += r['riichi']
        m['dealin'] += r['dealin']
        m['tenpai'] += r['tenpai']
        if r['win']:
            m['han'] += r['han']
            m['h_n'] += 1
    for m in out.values():
        n = max(1, m['n'])
        m['ev'] /= n
        m['win'] = m['win'] / n
        m['riichi'] = m['riichi'] / n
        m['dealin'] = m['dealin'] / n
        m['tenpai'] = m['tenpai'] / n
        m['avg_han'] = m['han'] / max(1, m['h_n'])
    return out


def _paired_t(rows):
    """同 seed 同座位 kingdom−jade 配对差"""
    kd = {}
    for r in rows:
        if r['mode'] == 'kingdom':
            kd[(r['seed'], r['seat'])] = r['delta']
    d = [v - r['delta'] for r in rows if r['mode'] == 'jade'
         and (r['seed'], r['seat']) in kd
         for v in [kd[(r['seed'], r['seat'])]]]
    n = len(d)
    if n < 2:
        return n, 0.0, 0.0
    mean = sum(d) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in d) / (n - 1)) or 1e-9
    return n, mean, mean / (sd / math.sqrt(n))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=int, default=26)
    ap.add_argument('--procs', type=int, default=4)
    ap.add_argument('--seed0', type=int, default=20000)
    ap.add_argument('--tag', default='')
    args = ap.parse_args()

    out_path = os.path.join(LOGS, 'selfplay_games.jsonl')
    os.makedirs(LOGS, exist_ok=True)
    import multiprocessing as mp
    t0 = time.time()
    procs = []
    for w in range(args.procs):
        p = mp.Process(target=_worker,
                       args=(w, args.minutes, args.seed0, args.procs, out_path))
        p.start()
        procs.append(p)
    for p in procs:
        p.join(timeout=args.minutes * 60 + 240)
        if p.is_alive():
            p.terminate()

    rows = []
    with open(out_path, encoding='utf-8') as f:
        for ln in f:
            try:
                rows.append(json.loads(ln))
            except Exception:
                pass
    # 只聚合本轮 seed 区间
    lo, hi = args.seed0, args.seed0 + args.procs * 10000
    rows = [r for r in rows if lo <= r['seed'] < hi]
    agg = _agg(rows)
    n, dmean, t = _paired_t(rows)

    st_path = os.path.join(LOGS, 'selfplay_state.json')
    state = {'rounds': []}
    if os.path.exists(st_path):
        try:
            state = json.load(open(st_path, encoding='utf-8'))
        except Exception:
            state = {'rounds': []}
    entry = {'ts': time.strftime('%Y-%m-%d %H:%M'), 'seed0': args.seed0,
             'games': sum(1 for r in rows if r['mode'] == 'kingdom'),
             'agg': agg, 'paired': {'n': n, 'd_mean': dmean, 't': t}}
    state.setdefault('rounds', []).append(entry)
    state['last'] = entry
    with open(st_path, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1)

    with open(os.path.join(LOGS, 'selfplay_trend.md'), 'a',
              encoding='utf-8') as f:
        f.write('%s seed0=%d 局对=%d｜金间 EV %+.0f 和 %.1f%% 立 %.1f%% 铳 %.1f%%｜'
                '玉间 EV %+.0f 和 %.1f%% 立 %.1f%% 铳 %.1f%%｜配对 Δ %+0.f (t=%+.2f, n=%d)\n'
                % (entry['ts'], args.seed0, entry['games'],
                   agg.get('kingdom', {}).get('ev', 0),
                   100 * agg.get('kingdom', {}).get('win', 0),
                   100 * agg.get('kingdom', {}).get('riichi', 0),
                   100 * agg.get('kingdom', {}).get('dealin', 0),
                   agg.get('jade', {}).get('ev', 0),
                   100 * agg.get('jade', {}).get('win', 0),
                   100 * agg.get('jade', {}).get('riichi', 0),
                   100 * agg.get('jade', {}).get('dealin', 0),
                   dmean, t, n))

    km, jd = agg.get('kingdom', {}), agg.get('jade', {})
    print('A/B 完成 %.0fs：%d 对局' % (time.time() - t0, entry['games']))
    print('  金间 EV %+.0f 和 %.1f%% 立 %.1f%% 铳 %.1f%% 听 %.1f%% 番 %.2f'
          % (km.get('ev', 0), 100 * km.get('win', 0), 100 * km.get('riichi', 0),
             100 * km.get('dealin', 0), 100 * km.get('tenpai', 0),
             km.get('avg_han', 0)))
    print('  玉间 EV %+.0f 和 %.1f%% 立 %.1f%% 铳 %.1f%% 听 %.1f%% 番 %.2f'
          % (jd.get('ev', 0), 100 * jd.get('win', 0), 100 * jd.get('riichi', 0),
             100 * jd.get('dealin', 0), 100 * jd.get('tenpai', 0),
             jd.get('avg_han', 0)))
    print('  配对（金间−玉间）Δ %+0.f 点/座位局  t=%+.2f  n=%d'
          % (dmean, t, n))
    return 0


if __name__ == '__main__':
    sys.exit(main())
