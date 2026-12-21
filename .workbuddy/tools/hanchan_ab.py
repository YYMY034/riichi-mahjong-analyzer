# -*- coding: utf-8 -*-
"""半庄 A/B：金间档 vs 玉间档，1 算法 + 3 路人同桌，顺位 pt 结算。

为什么不是 selfplay_ab
──────────────────────
selfplay_ab（四家同档自对弈）有两个度量盲区，正好卡住两份策略说明书的命门：
  ① 没有顺位 pt —— 玉间"避四优先"的核心收益不可见；
  ② 四家同强度 —— 金间"对手不防"的红利不存在。
本工具一次补齐两个：
  · 每个半庄 = 东1~南4 连庄/本場结算，点棒跨局累积，终局按顺位给 pt
    （PT_TABLE 默认雀魂四麻 +90/+45/0/−135）；
  · 对手池 = 3 个 PasserBrain（金间路人：不弃和、听牌就立、爱碰杠）。
配对：同 seed ⇒ 每个 kyoku 同一副牌山；A=金间档（默认常量），B=玉间档
（model={'KINGDOM_MODE': False} 按局覆写），算法座位按 seed 轮转。
红线：ZSMJ_NO_LOCK 先于 import；mp.Process（Pool 非主线程 tkinter 挂）；
NN 层关闭（纯算法 A/B）。

用法：
  python hanchan_ab.py --hanchans 40 --procs 4 --seed0 50000
  python hanchan_ab.py --hanchans 2 --procs 2 --seed0 50000 --smoke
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
PT_TABLE = (90.0, 45.0, 0.0, -135.0)      # 雀魂四麻顺位 pt（1/2/3/4 位）


def _hanchan(bb, SP, mod, seed, algo_seat_idx, kingdom, b_model=None):
    """一个半庄：东1~南4（连庄/本場），返回 (algo_rank, algo_pt, algo_score, n_kyoku)"""
    SEATS = SP.SEATS
    scores = {s: 25000 for s in SEATS}
    honba = 0
    kyoku = 0
    abs_kyoku = 0            # ★绝对局数（含连庄）——连庄必须换新牌山，
                             #   否则同一副牌庄家赢一次就永远赢（已实测）
    model = None if kingdom else (b_model or {'KINGDOM_MODE': False})
    algo_seat = SEATS[algo_seat_idx]
    brains = {s: SP.AlgoBrain(bb, 'P%d' % (SP.SEATS.index(s) + 1),
                              model=model, melds=True)
              for s in SEATS if s == algo_seat}
    from passer_brain import PasserBrain
    for s in SEATS:
        if s != algo_seat:
            brains[s] = PasserBrain('路人%d' % (SP.SEATS.index(s) + 1))
    while kyoku < 8:
        dealer = SEATS[kyoku % 4]
        wind = 1 if kyoku < 4 else 2
        seed_k = seed * 1000 + abs_kyoku
        abs_kyoku += 1
        r = SP.simulate_game(seed_k, dict(brains), dealer=dealer,
                             round_wind=wind)
        for s in SEATS:
            scores[s] += r['seats'][s]['delta']
        win = r.get('winner')
        tenpai = set(r.get('tenpai_seats') or [])
        if (r['result'] != 'draw' and win == dealer) or \
           (r['result'] == 'draw' and dealer in tenpai):
            honba += 1                        # 连庄：局数不动、本場 +1
        else:
            kyoku += 1
            honba = 0
    order = sorted(SEATS, key=lambda s: -scores[s])
    rank = order.index(algo_seat)
    fb = brains[algo_seat].n_fallback
    return rank + 1, PT_TABLE[rank], scores[algo_seat], kyoku, fb


def _worker(wid, minutes, seed0, procs, out_path, target=0, b_model=None):
    os.environ['ZSMJ_NO_LOCK'] = '1'
    os.environ.pop('ZSMJ_NN_POLICY', None)
    sys.path.insert(0, HERE)
    try:
        import bb_sim2 as S
        import bb_selfplay as SP
        mod = S.load_mod()
        SP.set_mod(mod)
        GUI = mod.CompleteMahjongRecordEnhancedGUI
        bb = S.BlackBox(mod, GUI)
    except Exception as _w:
        with open(os.path.join(LOGS, 'hanchan_ab_worker_%d.err' % wid), 'w') as _f:
            import traceback as _tb
            _f.write(_tb.format_exc())
        os._exit(3)
    rows = []
    b_label = 'gates_off' if b_model and len(b_model) > 1 else 'jade'
    status = {'worker': wid, 'hanchans': 0, 'fallback': 0, 'error': None}

    def _dump_status():
        try:
            with open(os.path.join(LOGS, 'hanchan_ab_status_w%d.json' % wid),
                      'w', encoding='utf-8') as f:
                json.dump(status, f, ensure_ascii=False)
        except Exception:
            pass

    def work():
        t_end = time.time() + minutes * 60
        gi = 0
        done = 0
        try:
            while (minutes <= 0 or time.time() < t_end) and (
                    not target or done < target):
                seed = seed0 + wid + procs * gi
                seat_idx = seed % 4                     # 算法座位轮转
                for mode, kingdom in (('kingdom', True),
                                      (b_label, False)):
                    try:
                        rank, pt, sc, nk, fb = _hanchan(bb, SP, mod, seed,
                                                        seat_idx, kingdom,
                                                        b_model)
                        rows.append({'seed': seed, 'mode': mode,
                                     'seat': seat_idx, 'rank': rank, 'pt': pt,
                                     'score': sc, 'kyoku': nk, 'fb': fb})
                    except Exception as _e:
                        import traceback
                        status['error'] = '%s | %s' % (_e, traceback.format_exc()[-300:])
                        status['err_seed'] = seed
                        continue
                done += 1
                status['hanchans'] += 1
                status['fallback'] += fb
                gi += 1
                with open(out_path, 'a', encoding='utf-8') as f:
                    for r_ in rows[-2:]:
                        f.write(json.dumps(r_, ensure_ascii=False) + '\n')
        except Exception as e:
            import traceback
            status['error'] = '%s | %s' % (e, traceback.format_exc()[-400:])
            _dump_status()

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
    _dump_status()
    return rows, status


def _agg(rows):
    out = {}
    for r in rows:
        # 【r58.83 工具修】jsonl 里混着历史运行的行（旧格式 rank 存成
        # 字符串）⇒ 汇总崩 TypeError。逐行类型容错：坏行跳过不炸。
        try:
            _rk = int(r['rank'])
            _pt = float(r['pt'])
            _sc = float(r['score'])
            _nk = float(r['kyoku'])
        except (TypeError, ValueError):
            continue
        m = out.setdefault(r['mode'], dict(n=0, pt=0.0, rank=0.0, score=0.0,
                                           kyoku=0.0, r1=0, r2=0, r4=0))
        m['n'] += 1
        m['pt'] += _pt
        m['rank'] += _rk
        m['score'] += r['score']
        m['kyoku'] += r['kyoku']
        m['r1'] += int(_rk == 1)
        m['r2'] += int(_rk == 2)
        m['r4'] += int(_rk == 4)
    for m in out.values():
        n = max(1, m['n'])
        for k in ('pt', 'rank', 'score', 'kyoku'):
            m[k] /= n
        m['r1'] /= n
        m['r2'] /= n
        m['r4'] /= n
    return out


def _paired_t(rows, j_label='jade'):
    kp = {r['seed']: r['pt'] for r in rows if r['mode'] == 'kingdom'}
    d = [kp[r['seed']] - r['pt'] for r in rows if r['mode'] == j_label
         and r['seed'] in kp]
    n = len(d)
    if n < 2:
        return n, 0.0, 0.0
    mean = sum(d) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in d) / (n - 1)) or 1e-9
    return n, mean, mean / (sd / math.sqrt(n))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hanchans', type=int, default=40,
                    help='目标半庄数（= 每 worker 时间预算的近似）')
    ap.add_argument('--minutes', type=int, default=0,
                    help='按时间跑（优先于 --hanchans）')
    ap.add_argument('--procs', type=int, default=4)
    ap.add_argument('--seed0', type=int, default=50000)
    ap.add_argument('--tag', default='')
    ap.add_argument('--b-model', default='',
                    help='B 臂 model 覆写 JSON（缺省=玉间档 KINGDOM_MODE:false）')
    args = ap.parse_args()
    b_model = json.loads(args.b_model) if args.b_model else {'KINGDOM_MODE': False}
    b_label = 'gates_off' if len(b_model) > 1 else 'jade'

    out_path = os.path.join(LOGS, 'hanchan_ab_games.jsonl')
    os.makedirs(LOGS, exist_ok=True)
    import multiprocessing as mp
    t0 = time.time()
    procs = []
    for w in range(args.procs):
        tgt = (args.hanchans + args.procs - 1) // args.procs if args.hanchans else 0
        p = mp.Process(target=_worker,
                       args=(w, args.minutes, args.seed0, args.procs, out_path,
                             tgt, b_model))
        p.start()
        procs.append(p)
    limit = args.minutes * 60 + 240 if args.minutes else 60 * 60 * 8
    for p in procs:
        p.join(timeout=limit)
        if p.is_alive():
            p.terminate()
        print('worker exitcode=', p.exitcode, flush=True)

    rows = []
    with open(out_path, encoding='utf-8') as f:
        for ln in f:
            try:
                rows.append(json.loads(ln))
            except Exception:
                pass
    lo, hi = args.seed0, args.seed0 + args.procs * 100000
    rows = [r for r in rows if lo <= r['seed'] < hi]
    agg = _agg(rows)
    n, dmean, t = _paired_t(rows, b_label)

    st_path = os.path.join(LOGS, 'hanchan_ab_state.json')
    state = {'rounds': []}
    if os.path.exists(st_path):
        try:
            state = json.load(open(st_path, encoding='utf-8'))
        except Exception:
            state = {'rounds': []}
    entry = {'ts': time.strftime('%Y-%m-%d %H:%M'), 'seed0': args.seed0,
             'hanchans': sum(1 for r in rows if r['mode'] == 'kingdom'),
             'agg': agg, 'paired': {'n': n, 'd_mean': dmean, 't': t}}
    state.setdefault('rounds', []).append(entry)
    state['last'] = entry
    with open(st_path, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    with open(os.path.join(LOGS, 'hanchan_ab_trend.md'), 'a',
              encoding='utf-8') as f:
        km, jd = agg.get('kingdom', {}), agg.get('jade', {})
        f.write('%s seed0=%d 半庄=%d｜金间 pt %+.1f 顺位 %.2f 一位率 %.0f%% 四位率 %.0f%%｜'
                '玉间 pt %+.1f 顺位 %.2f 一位率 %.0f%% 四位率 %.0f%%｜臂=%s 配对 Δpt %+0.1f (t=%+.2f, n=%d)\n'
                % (entry['ts'], args.seed0, entry['hanchans'],
                   km.get('pt', 0), km.get('rank', 0), 100 * km.get('r1', 0),
                   100 * km.get('r4', 0), jd.get('pt', 0), jd.get('rank', 0),
                   100 * jd.get('r1', 0), 100 * jd.get('r4', 0),
                   b_label, dmean, t, n))

    km, jd = agg.get('kingdom', {}), agg.get(b_label, {})
    print('半庄 A/B 完成 %.0fs：%d 半庄（每半庄 ~%.1f 局）'
          % (time.time() - t0, km.get('n', 0), km.get('kyoku', 0)))
    print('  金间 pt %+.1f 顺位 %.2f 一位率 %.0f%% 四位率 %.0f%% 得点 %.0f'
          % (km.get('pt', 0), km.get('rank', 0), 100 * km.get('r1', 0),
             100 * km.get('r4', 0), km.get('score', 0)))
    print('  B[%s] pt %+.1f 顺位 %.2f 一位率 %.0f%% 四位率 %.0f%% 得点 %.0f'
          % (b_label, jd.get('pt', 0), jd.get('rank', 0), 100 * jd.get('r1', 0),
             100 * jd.get('r4', 0), jd.get('score', 0)))
    print('  配对（金间−玉间）Δpt %+.1f  t=%+.2f  n=%d' % (dmean, t, n))
    return 0


if __name__ == '__main__':
    sys.exit(main())
