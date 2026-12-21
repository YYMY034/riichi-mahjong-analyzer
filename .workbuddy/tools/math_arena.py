# -*- coding: utf-8 -*-
"""数学核 vs 现有引擎 —— 同 seed 同座位的配对半庄对战。

A 臂 = MathBrain（纯数学：argmax P_win*E - P_deal*L，纯门清）
B 臂 = AlgoBrain（主程序完整管线）
其余三家 = PasserBrain（同一对局池），座位按 seed 轮转。

产出：每臂 顺位pt / 均分 / 一位率 / 四位率 / 和牌 / 点炮 / 立直，
配对 Δpt (A−B) 与 t 值。seed 相同 ⇒ 同一副牌山，配对有效。

用法：ZSMJ_NO_LOCK=1 python -X utf8 math_arena.py --pairs 20 --seed0 960000
"""
import argparse
import json
import math
import os
import sys
import threading
import time

sys.stdout = __import__('io').TextIOWrapper(
    sys.stdout.buffer, encoding='utf-8', write_through=True)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
LOGS = os.path.join(ROOT, 'logs')
os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ.pop('ZSMJ_NN_POLICY', None)
sys.path.insert(0, HERE)

import bb_sim2 as S            # noqa: E402
import bb_selfplay as SP       # noqa: E402
from math_brain import MathBrain   # noqa: E402
from passer_brain import PasserBrain  # noqa: E402

PT_TABLE = (90.0, 45.0, 0.0, -135.0)


def hanchan(seed, seat_idx, factory):
    """8 局半庄（东1-4/南1-4），返回 (rank, pt, score, stats)。"""
    SEATS = SP.SEATS
    scores = {s: 25000 for s in SEATS}
    algo_seat = SEATS[seat_idx]
    agg = dict(win=0, dealin=0, riichi=0, tenpai=0)
    abs_k = 0
    for kyoku in range(8):
        dealer = SEATS[kyoku % 4]
        wind = 1 if kyoku < 4 else 2
        brains = {algo_seat: factory()}
        for s in SEATS:
            if s != algo_seat:
                brains[s] = PasserBrain('路人%d' % (SEATS.index(s) + 1))
        r = SP.simulate_game(seed * 1000 + abs_k, dict(brains),
                             dealer=dealer, round_wind=wind)
        abs_k += 1
        for s in SEATS:
            scores[s] += r['seats'][s]['delta']
        ss = r['seats'][algo_seat]
        agg['win'] += int(bool(ss.get('win')))
        agg['dealin'] += int(bool(ss.get('dealin')))
        agg['riichi'] += int(bool(ss.get('riichi')))
        agg['tenpai'] += int(bool(ss.get('tenpai')))
    order = sorted(SEATS, key=lambda s: -scores[s])
    rank = order.index(algo_seat)
    return rank + 1, PT_TABLE[rank], scores[algo_seat], agg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pairs', type=int, default=20)
    ap.add_argument('--seed0', type=int, default=960000)
    ap.add_argument('--out', default=os.path.join(LOGS, 'math_arena.jsonl'))
    args = ap.parse_args()

    mod = S.load_mod()
    SP.set_mod(mod)
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)
    rows = []
    t0 = time.time()

    def work():
        for k in range(args.pairs):
            seed = args.seed0 + k
            seat = seed % 4
            ra = hanchan(seed, seat, lambda: MathBrain('math'))
            rb = hanchan(seed, seat, lambda: SP.AlgoBrain(
                bb, 'algo', model=None, melds=True))
            rec = dict(seed=seed, seat=seat,
                       math_rank=ra[0], math_pt=ra[1], math_score=ra[2],
                       algo_rank=rb[0], algo_pt=rb[1], algo_score=rb[2],
                       math=ra[3], algo=rb[3])
            rows.append(rec)
            with open(args.out, 'a', encoding='utf-8') as f:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
            print('[pair %d/%d] seed=%d seat=%d | math 顺%d %.0f分 vs '
                  'algo 顺%d %.0f分 | math 和%d 炮%d 立%d / algo 和%d 炮%d 立%d'
                  % (k + 1, args.pairs, seed, seat,
                     ra[0], ra[2], rb[0], rb[2],
                     ra[3]['win'], ra[3]['dealin'], ra[3]['riichi'],
                     rb[3]['win'], rb[3]['dealin'], rb[3]['riichi']),
                  flush=True)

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

    d = [r['math_pt'] - r['algo_pt'] for r in rows]
    n = len(d)
    mean = sum(d) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in d) / (n - 1)) if n > 1 else 1
    t = mean / (sd / math.sqrt(n)) if n > 1 else 0
    def agg(key, field):
        vals = [r[key][field] for r in rows]
        return sum(vals) / max(1, len(vals))
    print('\n==== 数学核 vs 现有引擎（%d 配对，%.0fs）====' % (n, time.time() - t0))
    print('Δpt(math−algo) %+.1f | t=%+.2f' % (mean, t))
    ms = sum(r['math_score'] for r in rows) / n
    as_ = sum(r['algo_score'] for r in rows) / n
    mr = sum(r['math_rank'] for r in rows) / n
    ar = sum(r['algo_rank'] for r in rows) / n
    print('均分: math %.0f vs algo %.0f' % (ms, as_))
    print('顺位: math %.2f vs algo %.2f' % (mr, ar))
    print('一位率/四位率: math %.0f%%/%.0f%% vs algo %.0f%%/%.0f%%'
          % (100.0 * sum(1 for r in rows if r['math_rank'] == 1) / n,
             100.0 * sum(1 for r in rows if r['math_rank'] == 4) / n,
             100.0 * sum(1 for r in rows if r['algo_rank'] == 1) / n,
             100.0 * sum(1 for r in rows if r['algo_rank'] == 4) / n))
    print('和/局: math %.2f vs algo %.2f' % (agg('math', 'win'), agg('algo', 'win')))
    print('炮/局: math %.2f vs algo %.2f' % (agg('math', 'dealin'), agg('algo', 'dealin')))
    print('立/局: math %.2f vs algo %.2f' % (agg('math', 'riichi'), agg('algo', 'riichi')))
    print('听/局: math %.2f vs algo %.2f' % (agg('math', 'tenpai'), agg('algo', 'tenpai')))


if __name__ == '__main__':
    main()
