# -*- coding: utf-8 -*-
"""模型验证器 —— 天梯只负责"提出"，这里负责"证实"。

天梯用 6-10 局做晋级判定，样本太小，任何差异都在噪声里。
所以真正下结论必须换回**1 打 3 固定机器人 + 60 局同 seed 配对**的协议：
候选模型只坐我方一个座位，另外三家是固定的牌效机器人（不随模型变化），
这样两组结果的差异只可能来自模型本身。

用法：
  <python> bb_validate.py --model '{"UKEIRE_BUDGET_RATIO":0.9}' \
      --games 60 --seed 9000 --json _val.json
  <python> bb_validate.py --model-file _best_model.json --games 60
"""
import argparse
import json
import math
import sys
import threading
import time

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
    ap.add_argument('--model', default='{}')
    ap.add_argument('--model-file', default='')
    ap.add_argument('--games', type=int, default=60)
    ap.add_argument('--seed', type=int, default=9000)
    ap.add_argument('--json', default='_val.json')
    args = ap.parse_args()

    model = json.loads(args.model) if args.model else {}
    if args.model_file:
        with open(args.model_file, encoding='utf-8') as f:
            d = json.load(f)
        model = d.get('base_model') or d.get('model') or d

    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI

    # 注册两个策略：base（主程序默认）+ cand（默认 + 模型覆写）
    S.POLICY['_base'] = {'decider': 'bb', 'melds': False}
    S.POLICY['_cand'] = {'decider': 'bb', 'melds': False, 'uk': dict(model)}
    pols = ['_base', '_cand']

    bb = S.BlackBox(mod, GUI)
    out = {'model': model, 'games': args.games, 'seed': args.seed}
    defaults = {k: getattr(mod, k) for k in S.UK_KNOBS if hasattr(mod, k)}

    def apply(pol):
        for k, v in defaults.items():
            setattr(mod, k, v)
        for k, v in (S.POLICY[pol].get('uk') or {}).items():
            if hasattr(mod, k):
                setattr(mod, k, v)

    rows = {}
    t0 = time.time()

    def run():
        for pol in pols:
            apply(pol)
            rs = []
            for i in range(args.games):
                rs.append(S.simulate_one(args.seed + i, pol, bb, mod))
            rows[pol] = rs
            s = S.summarize(rs)
            print('[%s] 和了 %5.1f%% 番 %.2f 打点 %5.0f 听牌 %5.1f%% 立直 %5.1f%% '
                  '放铳 %5.1f%% EV %+6.0f'
                  % (pol, s['our_win_rate'] * 100, s['avg_han'],
                     s['avg_ron_pts'], s['tenpai_rate'] * 100,
                     s['riichi_rate'] * 100, s['dealin_rate'] * 100, s['ev']))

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
    th.join(timeout=30)
    bb.close()

    b, c = rows['_base'], rows['_cand']
    print('\n配对检验（同 seed，n=%d，基准=主程序默认）' % args.games)
    print('-' * 62)
    for key, lab, unit, scale in (
            ('our_delta', 'EV', '点/局', 1),
            ('our_win', '和了率', 'pt', 100),
            ('our_han', '平均番', '番', 1),
            ('our_riichi', '立直率', 'pt', 100),
            ('our_dealin', '放铳率', 'pt', 100),
            ('tenpai_reached', '听牌率', 'pt', 100)):
        av, bv = [], []
        for x, y in zip(c, b):
            av.append((1 if x.get(key) else 0) if isinstance(x.get(key), bool)
                      else (x.get(key) or 0))
            bv.append((1 if y.get(key) else 0) if isinstance(y.get(key), bool)
                      else (y.get(key) or 0))
        m, t, n = ttest(av, bv)
        print('  %-6s %+8.1f %-6s t=%5.2f  %s' % (lab, m * scale, unit, t, sig(t)))
        out.setdefault('diff', {})[lab] = {'d': m * scale, 't': t, 'n': n}

    out['rows'] = rows
    out['seconds'] = round(time.time() - t0, 1)
    with open(args.json, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('\n明细 → %s（%.0fs）' % (args.json, time.time() - t0))


if __name__ == '__main__':
    main()
