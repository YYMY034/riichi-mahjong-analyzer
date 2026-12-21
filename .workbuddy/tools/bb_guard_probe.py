# -*- coding: utf-8 -*-
"""护栏大样本验证 + ①「听牌即立直」命中统计。

要回答两个问题：
  Q1  bb_g2（①②全开）相对 bb_g0（全关）在 60 局下是否统计显著？
  Q2  ① 到底有没有被触发过？被触发时是盖掉了哪个 state？

① 的判定全部发生在主程序的 `_riichi_tenpai_guard` 里（`out['state']`
从 bad_shape/endgame/big_hand 之一被改成 'ok_guard'），所以直接包一层
计数器就能拿到真实命中分布 —— 不改任何业务逻辑。

用法：
  <python> bb_guard_probe.py --games 60 --seed 9000
"""
import argparse
import json
import math
import sys
import threading
import time
from collections import Counter

import bb_sim2 as S

sys.stdout.reconfigure(encoding='utf-8')


def ttest(a, b):
    d = [x - y for x, y in zip(a, b)]
    n = len(d)
    if n < 2:
        return 0.0, 0.0, n
    m = sum(d) / n
    var = sum((x - m) ** 2 for x in d) / (n - 1)
    sd = math.sqrt(var)
    if sd == 0:
        return m, 0.0, n
    return m, m / (sd / math.sqrt(n)), n


def sig(t):
    if abs(t) >= 2.76:
        return '**p<0.01**'
    if abs(t) >= 2.05:
        return '*p<0.05*'
    if abs(t) >= 1.70:
        return 'p<0.10(趋势)'
    return 'n.s.'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=60)
    ap.add_argument('--seed', type=int, default=9000)
    ap.add_argument('--policies', default='bb_g0,bb_g1,bb_g2')
    ap.add_argument('--json', default='_v2_probe.json')
    args = ap.parse_args()

    t0 = time.time()
    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    policies = [p.strip() for p in args.policies.split(',') if p.strip()]

    # ── ① 命中统计：包住主程序的护栏方法 ───────────────────────
    HIT = Counter()          # 原始 state → 被升级次数
    CALL = Counter()         # _evaluate_riichi 被调用次数 / 返回的 state
    _orig_guard = GUI._riichi_tenpai_guard

    def _guard(self, out):
        before = out.get('state')
        r = _orig_guard(self, out)
        if r.get('state') == 'ok_guard' and before != 'ok_guard':
            HIT[before] += 1
        else:
            HIT['__kept__'] += 1
        return r

    GUI._riichi_tenpai_guard = _guard

    _orig_eval = GUI._evaluate_riichi

    def _eval(self, *a, **kw):
        r = _orig_eval(self, *a, **kw)
        CALL[r.get('state')] += 1
        return r

    GUI._evaluate_riichi = _eval

    bb = S.BlackBox(mod, GUI)
    print('[probe] 黑盒就绪')

    all_rows = {}
    _uk_defaults = {k: getattr(mod, k) for k in S.UK_KNOBS if hasattr(mod, k)}

    def _apply_uk(pol):
        for k, v in _uk_defaults.items():
            setattr(mod, k, v)
        ov = S.POLICY[pol].get('uk') or {}
        for k, v in ov.items():
            if hasattr(mod, k):
                setattr(mod, k, v)

    def _run_all():
        for pol in policies:
            _apply_uk(pol)
            HIT.clear()
            CALL.clear()
            rows = []
            t_p = time.time()
            for g in range(args.games):
                seed = args.seed + g
                try:
                    r = S.simulate_one(seed, pol, bb, mod)
                except Exception as e:
                    import traceback
                    traceback.print_exc()
                    r = {'seed': seed, 'policy': pol, 'result': 'exc',
                         'our_win': False, 'our_delta': 0, 'exc': repr(e),
                         'tenpai_reached': False, 'our_dealin': False,
                         'our_han': 0, 'our_turn': None, 'our_tenpai_turn': None,
                         'our_riichi': False, 'our_melds': 0, 'our_furiten': False,
                         'our_dora': 0, 'our_ura': 0, 'our_limit': '',
                         'our_names': [], 'our_ron_pts': 0, 'dealin_pts': 0,
                         'tenpai_best_han': 0, 'tenpai_live': 0,
                         'tenpai_kinds': 0, 'tenpai_dead': False, 'draws': 0,
                         'winner': None, 'our_way': ''}
                rows.append(r)
            all_rows[pol] = rows
            s = S.summarize(rows)
            print('[probe] %-7s %5.1fs | 和了 %5.1f%% 番 %.2f 听牌 %5.1f%% '
                  '立直 %5.1f%% 放铳 %5.1f%% EV %+6.0f'
                  % (pol, time.time() - t_p, s['our_win_rate'] * 100,
                     s['avg_han'], s['tenpai_rate'] * 100,
                     s['riichi_rate'] * 100, s['dealin_rate'] * 100, s['ev']))
            print('       ①立直调用 %d 次；升级 %d 次 %s'
                  % (sum(CALL.values()), sum(v for k, v in HIT.items()
                                            if k != '__kept__'),
                     {k: v for k, v in HIT.items() if k != '__kept__'}))
            print('       返回 state 分布 %s' % dict(CALL))
            all_rows[pol + '__meta'] = {
                'call': dict(CALL),
                'hit': {k: v for k, v in HIT.items() if k != '__kept__'},
                'hit_total': sum(v for k, v in HIT.items() if k != '__kept__'),
            }

    th = threading.Thread(target=_run_all, name='probe_worker', daemon=True)
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()
    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    th.join(timeout=30)
    bb.close()

    # ── 汇总 ────────────────────────────────────────────────
    print('\n' + '=' * 82)
    print(' 大样本汇总（%d 局/策略，seed %d..%d）'
          % (args.games, args.seed, args.seed + args.games - 1))
    print('=' * 82)
    hdr = ('%-7s %7s %8s %8s %8s %8s %8s %9s'
           % ('策略', '和了率', '平均番', '平均打点', '听牌率', '立直率', '放铳率', 'EV'))
    print(hdr)
    print('-' * 82)
    base = policies[0]
    for pol in policies:
        s = S.summarize(all_rows[pol])
        print('%-7s %6.1f%% %8.2f %8.0f %7.1f%% %7.1f%% %7.1f%% %+9.0f'
              % (pol, s['our_win_rate'] * 100, s['avg_han'], s['avg_ron_pts'],
                 s['tenpai_rate'] * 100, s['riichi_rate'] * 100,
                 s['dealin_rate'] * 100, s['ev']))

    print('\n配对检验（同 seed 逐局配对，基准 = %s）' % base)
    print('-' * 82)
    br = all_rows[base]
    for pol in policies[1:]:
        r = all_rows[pol]
        print('%-7s vs %s' % (pol, base))
        for key, lab, unit, scale in (
                ('our_delta', 'EV', '点', 1),
                ('our_win', '和了', 'pt', 100),
                ('our_han', '番', '番', 1),
                ('tenpai_reached', '听牌', 'pt', 100),
                ('our_dealin', '放铳', 'pt', 100),
                ('our_riichi', '立直', 'pt', 100)):
            a = [(1 if x.get(key) else 0) if isinstance(x.get(key), bool)
                 else (x.get(key) or 0) for x in r]
            b = [(1 if x.get(key) else 0) if isinstance(x.get(key), bool)
                 else (x.get(key) or 0) for x in br]
            m, t, n = ttest(a, b)
            print('   %-5s %+7.1f%s  t=%5.2f  %s'
                  % (lab, m * scale, unit, t, sig(t)))

    if args.json:
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(all_rows, f, ensure_ascii=False, indent=1)
        print('\n明细 → %s' % args.json)
    print('\n耗时 %.1fs' % (time.time() - t0))


if __name__ == '__main__':
    main()
