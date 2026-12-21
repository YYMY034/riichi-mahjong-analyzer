# -*- coding: utf-8 -*-
"""模型晋级天梯 —— 四家风位全算法自我对弈，按"赢得多 + 番够大"晋级。

用户设计的赛制（原话）：
  "四个位置风位的模拟打牌者，一开始四个人的算法都一样，然后练出了新模型算法，
   比如这次最新训练出来的策略给 1 号用，打 10 局后如果 1 号赢的多还赢的番大，
   那就把再加强训练出来的算法模型给 2 号用，以此类推，依次给 3 号 4 号，
   有了新的再给 1 号，这样循环。"

实现映射：
  · "模型" = 一组策略常量（`UKEIRE_BUDGET_RATIO` 等）。这里没有神经网络可训，
    所以"训练"= 在常量空间里做**爬山搜索**，每个候选模型都要在牌桌上真打一遍才算数。
  · 晋级阶梯 = 1 号位 → 1+2 号位 → 1+2+3 号位 → 全部 4 家。
    每一步都用同一批牌（同 seed），配对比较，避免"运气好被当成模型好"。
  · 判定 = 候选位 EV 更高（≥ margin）**且**和了率不降 **且**平均打点不降。

为什么必须"同 seed 配对"：10 局里一局就能差 ±18000 点，不同牌的比较全是噪声。

用法：
  <python> bb_ladder.py --games 10 --gens 4 --seed0 9000
  <python> bb_ladder.py --games 4 --gens 1 --stages 2      # 快速试跑
"""
import argparse
import json
import math
import sys
import threading
import time

import bb_sim2 as S
import bb_selfplay as SP

sys.stdout.reconfigure(encoding='utf-8')

SEATS = SP.SEATS

# ── 当前基线模型（= 主程序现在的默认值）──────────────────────
BASE_MODEL = {
    'RIICHI_TENPAI_GUARD': True,
    'UKEIRE_BUDGET_GUARD': True,
    'UKEIRE_BUDGET_RATIO': 0.8,
    'UKEIRE_BIGYAKU_DISCOUNT': 0.4,
    'UKEIRE_GAP_CAP': 12,
    'UKEIRE_ABS_W_NEAR': 2.2,
    'UKEIRE_ABS_W_FAR': 1.0,
}

# ── 候选变异（按"预期收益"排序；爬山：接受第一个能晋级的）────
MUTATIONS = [
    ('进张闸门↑0.90', {'UKEIRE_BUDGET_RATIO': 0.90}),
    ('进张闸门↑0.95', {'UKEIRE_BUDGET_RATIO': 0.95}),
    ('大番折扣↑0.70', {'UKEIRE_BIGYAKU_DISCOUNT': 0.70}),
    ('大番折扣↑1.00', {'UKEIRE_BIGYAKU_DISCOUNT': 1.00}),
    ('进张差封顶↑20', {'UKEIRE_GAP_CAP': 20}),
    ('近听进张权重↑3.0', {'UKEIRE_ABS_W_NEAR': 3.0}),
    ('进张闸门↓0.70', {'UKEIRE_BUDGET_RATIO': 0.70}),
    ('关掉①立直护栏', {'RIICHI_TENPAI_GUARD': False}),
]


def merge(base, delta):
    m = dict(base)
    m.update(delta)
    return m


def ttest(a, b):
    """配对 t 检验。返回 (均值差, t, 标准误, 单侧差样本量)。

    ★r57.63★ 旧版只回 (m, t)，调用方拿 m 去比一个固定 margin ——
    而 margin 是个**点数**，噪声却是个**点位**，两者不同量纲。
    现在把 SE 一起吐出来，让调用方能用「差 / 噪声」这种无量纲的 t 判，
    或者用 MDE（最小可检测效应）反过来问「样本够不够」。
    """
    d = [x - y for x, y in zip(a, b)]
    n = len(d)
    if n < 2:
        return 0.0, 0.0, float('inf'), n
    m = sum(d) / n
    var = sum((x - m) ** 2 for x in d) / (n - 1)
    sd = math.sqrt(var)
    if sd == 0:
        return m, 0.0, 0.0, n
    se = sd / math.sqrt(n)
    return m, m / se, se, n


def mde(se, alpha=0.05, power=0.80):
    """最小可检测效应（点/局）= 能可靠判出来的最小真实差异。

    t_{1-α/2} ≈ 2（n≥30 时足够准）+ z_{power}=0.84。
    样本不够时这个数会大于你想找的效应 ⇒ 结果是「不知道」，不是「没差别」。
    """
    return (2.0 + 0.84) * se


def ci95(m, se):
    return m - 2.0 * se, m + 2.0 * se


def _pool(rows, players):
    """把若干**选手**的战绩并成一个统计块。"""
    n_seat = len(rows) * len(players)
    wins = [r['players'][p] for r in rows for p in players
            if r['players'][p]['win']]
    pts = [x['pts'] for x in wins if x['pts']]
    return {
        'n': n_seat,
        'wins': len(wins),
        'win_rate': len(wins) / n_seat if n_seat else 0.0,
        'avg_han': (sum(x['han'] for x in wins) / len(wins)) if wins else 0.0,
        'avg_pts': (sum(pts) / len(pts)) if pts else 0.0,
        'ev': sum(r['players'][p]['delta'] for r in rows for p in players)
        / n_seat if n_seat else 0.0,
        'dealin_rate': sum(1 for r in rows for p in players
                           if r['players'][p]['dealin']) / n_seat
        if n_seat else 0.0,
        'riichi_rate': sum(1 for r in rows for p in players
                           if r['players'][p]['riichi']) / n_seat
        if n_seat else 0.0,
        'small_win_rate': (sum(1 for x in wins if (x['pts'] or 0) < 5000)
                           / len(wins)) if wins else 0.0,
        'mangan_plus_rate': (sum(1 for x in wins if (x['pts'] or 0) >= 8000)
                             / len(wins)) if wins else 0.0,
        'max_pts': max(pts) if pts else 0,
    }


def compare(rows, cand_players):
    """候选选手 vs 基线选手：逐局配对（同一副牌），返回差值 + t + CI + MDE。"""
    cs = list(cand_players)
    bs = [p for p in range(4) if p not in cs]
    dc, db = [], []
    for r in rows:
        dc.append(sum(r['players'][p]['delta'] for p in cs) / len(cs))
        db.append(sum(r['players'][p]['delta'] for p in bs) / len(bs))
    m, t, se, n = ttest(dc, db)
    lo, hi = ci95(m, se) if se != float('inf') else (float('-inf'), float('inf'))
    return {
        'cand': _pool(rows, cs),
        'base': _pool(rows, bs),
        'd_ev': m,
        't_ev': t,
        'se': se,
        'n_pairs': n,
        'ci_lo': lo,
        'ci_hi': hi,
        'mde': mde(se) if se != float('inf') else float('inf'),
        'cand_players': [p + 1 for p in cs],
        'base_players': [p + 1 for p in bs],
    }


def judge_stage(c, cm, bm, margin=0.0, min_t=2.0, min_seeds=0):
    """★晋级判定（r57.63 重写，模块级纯函数以便探针/变异单测）★

    旧版只有一句 `ev_ok = c['d_ev'] >= args.margin`（margin 写死 600）。
    错在**量纲**：d_ev 是点数，600 是拍脑袋定的常数，而 6 局配对的噪声
    SE≈3,600 / MDE≈10,200 —— 门槛比噪声小 17 倍。结果历史上 3 次"晋级"
    的 t 分别是 1.63 / 1.60 / 1.78，**一次都没过 2.0**，天梯实际上是
    在噪声里随机游走，然后被当成"这条改动有效"。

    新版判据：
      ① t >= min_t      —— 无量纲，差值是噪声的多少倍
      ② 95%CI 下界 > 0  —— 整段区间在 0 右侧（比 t 更严，等价于单侧检验）
      ③ 样本足够        —— MDE 必须小于"想找的效应"，否则明确说样本不够
      ④ 和了率 / 打点   —— 保留软否决（样本够时才生效）
    返回 dict，`passed` 只在 ①②③④ 全过时为 True；`sample_enough` 单独
    暴露，让上层能区分"这条没用"和"这个实验白跑了"。
    """
    c_lo = c['ci_lo']
    ev_ok = (c['d_ev'] >= margin) and (c['t_ev'] >= min_t)
    ci_ok = c_lo > 0.0
    # 「想找的效应」：有明确差值就按差值算，否则按 100 点/局这个经验下限
    target = max(100.0, abs(c['d_ev']))
    enough = (c['n_pairs'] >= min_seeds) and (c['mde'] <= target)
    if not enough and min_t > 0:
        # 样本不足时不给"晋级"：宁可说"不知道"，也不能把噪声当结论
        ev_ok = False
    win_ok = cm['win_rate'] >= bm['win_rate'] - 0.05
    if cm['wins'] >= 3 and bm['wins'] >= 3:
        size_ok = cm['avg_pts'] >= bm['avg_pts'] * 0.95
    else:
        size_ok = True          # 样本不足，不用打点否决
    passed = bool(win_ok and size_ok and ev_ok and ci_ok)
    return {
        'ev_ok': ev_ok, 'ci_ok': ci_ok, 'enough': enough,
        'win_ok': win_ok, 'size_ok': size_ok, 'passed': passed,
        'target': target,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=10)
    ap.add_argument('--gens', type=int, default=4)
    ap.add_argument('--stages', type=int, default=4,
                    help='晋级阶梯长度（4 = 1号→1+2→1+2+3→全部）')
    ap.add_argument('--seed0', type=int, default=9000)
    ap.add_argument('--margin', type=float, default=0.0,
                    help='额外的经济门槛（点/局）。默认 0：判据交给 t 值，'
                         '因为这个数不是从噪声算出来的，是拍出来的。')
    ap.add_argument('--min-t', type=float, default=2.0,
                    help='晋级要求的 |t| 下限（默认 2.0 ≈ 95%% 显著）。'
                         '设 0 退回旧的点估计判据（不推荐，历史上 3 次"晋级"'
                         '的 t 是 1.63/1.60/1.78，全是噪声）。')
    ap.add_argument('--min-seeds', type=int, default=0,
                    help='低于此局数直接拒绝出结论（防小样本假绿）。')
    ap.add_argument('--json', default='_ladder.json')
    ap.add_argument('--melds', action='store_true',
                    help='四家的碰/吃/明杠走主程序 _meld_verdict（真实对局口径）')
    ap.add_argument('--accept', default='✅',
                    help='副露接受哪几档裁决，逗号分隔（✅ 或 ✅,⚠️）')
    args = ap.parse_args()

    mod = SP.set_mod(S.load_mod())
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)

    # 副露接受档位：从命令行透传到 AlgoBrain（`MELD_ACCEPT` 不是模块常量，
    # 只被 AlgoBrain 读，不会被 _apply_model 写进主程序）。
    BASE_MODEL['MELD_ACCEPT'] = tuple(
        x for x in args.accept.split(',') if x)

    # 阶梯：第 k 阶段把候选模型铺到前 k+1 个**选手**（1 号位..）
    plan = [tuple(range(k + 1)) for k in range(min(args.stages, 4))]

    out = {'config': vars(args), 'base_model': dict(BASE_MODEL),
           'gen0': None, 'gens': []}
    t_all = time.time()

    def play(player_models, seed0, n):
        """`player_models` 是**按"选手"**（1 号位..4 号位）给的 4 个模型。

        ★为什么按选手而不是按风位★
        第一版按风位给（1 号位固定坐东家），结果 3 个候选全部"阶梯1 晋级、
        阶梯2 否决"——同一批 6 个 seed 下，东家恰好赢得多、南家恰好全败，
        而风位是**固定的**，这个偏差在样本里永远平均不掉，于是判据测的是
        "东家运气"而不是"模型好坏"。

        真实麻将对局里选手每局换风位（東1局→東2局…庄家轮转），本函数照做：
        第 i 局，选手 p 坐 `SEATS[(p + i) % 4]`，庄家永远是东家那个座位
        —— 即"庄家"这个身份在选手之间轮转。4 局刚好让每个选手把四个风位
        各坐一次，风位偏差被抵消。
        """
        rows = []
        for i in range(n):
            seed = seed0 + i
            seat_of = {p: SEATS[(p + i) % 4] for p in range(4)}
            brains = {seat_of[p]: SP.AlgoBrain(bb, 'P%d' % (p + 1),
                                               model=player_models[p],
                                               melds=args.melds)
                      for p in range(4)}
            r = SP.simulate_game(seed, brains, dealer=SEATS[0])
            rows.append({
                'seed': seed,
                'seat_of': {str(p): seat_of[p] for p in range(4)},
                'players': {p: r['seats'][seat_of[p]] for p in range(4)},
                'result': r['result'],
                'winner_player': next((p for p in range(4)
                                       if seat_of[p] == r['winner']), None),
            })
            fb = sum(brains[seat_of[p]].n_fallback for p in range(4))
            nd = sum(brains[seat_of[p]].n_decide for p in range(4))
            if fb:
                print('   ⚠ seed=%d 算法未给出可落地牌 %d/%d 次（已回落牌效）'
                      % (seed, fb, nd))
        return rows

    def dump():
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, indent=1)

    def run():
        # ── 第 0 代：四家完全一样（用户说的"一开始四个人的算法都一样"）──
        print('\n=== 第 0 代：四位选手同一模型（基线），%d 局 ===' % args.games)
        t0 = time.time()
        rows = play([BASE_MODEL] * 4, args.seed0, args.games)
        gen0 = {p + 1: _pool(rows, [p]) for p in range(4)}
        out['gen0'] = {'per_player': {str(k): v for k, v in gen0.items()},
                       'rows': rows}
        for p in range(4):
            m = gen0[p + 1]
            print('  %d号位 和了 %4.1f%% 番 %.2f 打点 %5.0f 放铳 %4.1f%% EV %+6.0f'
                  % (p + 1, m['win_rate'] * 100, m['avg_han'], m['avg_pts'],
                     m['dealin_rate'] * 100, m['ev']))
        # 同一模型下四位选手的差距 = 纯噪声水位，用来判断后面的晋级是不是运气
        print('  耗时 %.0fs' % (time.time() - t0))
        dump()

        base = dict(BASE_MODEL)
        tried = set()
        gen = 0
        for name, delta in MUTATIONS:
            if gen >= args.gens:
                break
            cand = merge(base, delta)
            key = tuple(sorted(cand.items()))
            if key in tried:
                continue
            tried.add(key)
            gen += 1
            print('\n=== 第 %d 代：候选【%s】%s ===' % (gen, name, delta))
            rec = {'gen': gen, 'name': name, 'delta': delta,
                   'cand_model': dict(cand), 'stages': [], 'promoted': False,
                   'reject_at': None}
            ok_all = True
            for k, cs in enumerate(plan):
                t0 = time.time()
                models = [cand if p in cs else base for p in range(4)]
                rows = play(models, args.seed0, args.games)
                c = compare(rows, cs)
                cm, bm = c['cand'], c['base']
                # 判定口径见模块级 judge_stage() 的 docstring（含旧版错在哪）
                ev_ok = c['d_ev'] >= args.margin
                j = judge_stage(c, cm, bm, margin=args.margin,
                                min_t=args.min_t, min_seeds=args.min_seeds)
                c_lo, c_hi = c['ci_lo'], c['ci_hi']
                ev_ok, ci_ok = j['ev_ok'], j['ci_ok']
                enough = j['enough']
                win_ok, size_ok = j['win_ok'], j['size_ok']
                passed = j['passed']
                rec['stages'].append({
                    'stage': k + 1,
                    'cand_players': [p + 1 for p in cs],
                    'cand': cm, 'base': bm, 'd_ev': c['d_ev'],
                    't_ev': c['t_ev'], 'se': c['se'], 'mde': c['mde'],
                    'ci_lo': c_lo, 'ci_hi': c_hi, 'n_pairs': c['n_pairs'],
                    'sample_enough': enough,
                    'win_ok': win_ok, 'ci_ok': ci_ok,
                    'size_ok': size_ok, 'ev_ok': ev_ok, 'passed': passed,
                    'seconds': round(time.time() - t0, 1), 'rows': rows,
                })
                print('  阶梯%d 候选位=%s | 候选 和了%4.1f%% 番%.2f 打点%5.0f '
                      'EV%+6.0f || 基线 和了%4.1f%% 番%.2f 打点%5.0f EV%+6.0f '
                      '| ΔEV%+6.0f CI[%+.0f,%+.0f] t=%5.2f MDE=%.0f ⇒ %s'
                      % (k + 1, '/'.join('%d号' % (p + 1) for p in cs),
                         cm['win_rate'] * 100, cm['avg_han'], cm['avg_pts'],
                         cm['ev'], bm['win_rate'] * 100, bm['avg_han'],
                         bm['avg_pts'], bm['ev'], c['d_ev'], c_lo, c_hi,
                         c['t_ev'], c['mde'],
                         '样本不足' if not enough else
                         ('晋级' if passed else '否决')))
                if not enough:
                    print('    ⚠ 样本不足：%d 对局只能分辨 %.0f 点/局的差异，'
                          '本次 ΔEV=%+.0f 在噪声内 ⇒ 结论无效'
                          % (c['n_pairs'], c['mde'], c['d_ev']))
                if not passed:
                    ok_all = False
                    rec['reject_at'] = k + 1
                    why = []
                    if not ev_ok:
                        why.append('EV 差 %+.0f (t=%.2f < %.2f)'
                                   % (c['d_ev'], c['t_ev'], args.min_t))
                    if not ci_ok:
                        why.append('95%%CI 含 0 [%+.0f,%+.0f]' % (c_lo, c_hi))
                    if not win_ok:
                        why.append('和了率降 %.1fpt'
                                   % ((bm['win_rate'] - cm['win_rate']) * 100))
                    if not size_ok:
                        why.append('打点降 %.0f'
                                   % (bm['avg_pts'] - cm['avg_pts']))
                    print('    否决原因：%s' % '；'.join(why))
                    break
            rec['promoted'] = ok_all
            if ok_all:
                base = cand
                print('  ★【%s】晋级通过，成为新基线 ★' % name)
            out['gens'].append(rec)
            out['base_model'] = dict(base)
            dump()

        print('\n最终基线模型：%s' % json.dumps(base, ensure_ascii=False))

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
    th.join(timeout=60)
    bb.close()
    dump()
    print('\n总耗时 %.0fs　明细 → %s' % (time.time() - t_all, args.json))


if __name__ == '__main__':
    main()
