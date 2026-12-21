# -*- coding: utf-8 -*-
"""把「调算法」变成「训模型」：采样 + 训练 + 评估。

为什么可以这样训
────────────────
主程序的出牌打分本来就是一个**线性模型**：

    total_score(tile) = Σ_k  w_k · φ_k(tile, hand, field)

`φ` 是 37 个特征项（向听/进张/好形率/防守/宝牌/读牌…），`w` 原本是手写系数。
r57.41 之后 `w` 被提到模块级 `SCORE_W`，于是：

  · **采样**：每个决策把「候选集 + 每个候选的 φ + 实际选了谁 + 整局结果」导出，
    一条决策 = 一条样本；
  · **训练**：把 softmax(−score/T) 当策略，用 REINFORCE 直接优化 w；
  · **评估**：换 seed 用 60 局配对检验，不许用训练集自评。

三个子命令
──────────
  collect  —— 打 N 局，导出样本（贵：每局约 7 秒）
  fit      —— 在样本上跑 REINFORCE（便宜：纯数值计算，可跑几千轮）
  eval     —— 用 bb_validate 的协议评估一组权重

用法
────
  <python> bb_train.py collect --games 40 --seed 9000 --out _samples.jsonl
  <python> bb_train.py fit --samples _samples.jsonl --epochs 200 --out _w.json
  <python> bb_train.py eval --weights _w.json --games 60 --seed 9000
"""
import argparse
import json
import math
import sys
import threading
import time

import bb_sim2 as S

sys.stdout.reconfigure(encoding='utf-8')

TOPK = 8          # 每个决策只留前 K 个候选（省体积；后面的候选几乎不可能被选中）


# ══════════════════════════════════════════════════════════════
# 采样
# ══════════════════════════════════════════════════════════════
def cmd_collect(args):
    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)
    out = []
    t0 = time.time()

    def work():
        _orig = bb.decide
        cur = []

        def _decide(*a, **kw):
            best, verdict, diag = _orig(*a, **kw)
            cands = getattr(bb.app, '_last_candidates', None) or []
            if cands:
                cur.append({
                    'chosen': best,
                    'n_cand': len(cands),
                    'cands': [[str(c['tile']),
                               {k: round(float(v), 4)
                                for k, v in (c.get('phi') or {}).items()}]
                              for c in cands[:TOPK]],
                })
            return best, verdict, diag

        bb.decide = _decide
        try:
            for i in range(args.games):
                cur.clear()
                r = S.simulate_one(args.seed + i, 'bb', bb, mod)
                for j, d in enumerate(cur):
                    d['seed'] = r['seed']
                    d['turn'] = j
                    d['R'] = r['our_delta']          # 整局回报（我方点数增减）
                    d['win'] = bool(r['our_win'])
                    d['han'] = r['our_han']
                    out.append(d)
        finally:
            bb.decide = _orig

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
    th.join(timeout=60)
    bb.close()

    with open(args.out, 'w', encoding='utf-8') as f:
        for d in out:
            f.write(json.dumps(d, ensure_ascii=False) + '\n')
    n_games = len({d['seed'] for d in out})
    print('采样完成：%d 局 / %d 条决策样本 / %.0fs → %s'
          % (n_games, len(out), time.time() - t0, args.out))
    if out:
        print('  平均候选数 %.1f；样本特征维度 %d'
              % (sum(d['n_cand'] for d in out) / len(out),
                 len(out[0]['cands'][0][1])))


# ══════════════════════════════════════════════════════════════
# 训练（REINFORCE + 向 1.0 收缩）
# ══════════════════════════════════════════════════════════════
def cmd_fit(args):
    samples = []
    with open(args.samples, encoding='utf-8') as f:
        for line in f:
            if line.strip():
                samples.append(json.loads(line))
    if not samples:
        print('!! 样本为空')
        return 1

    terms = list(samples[0]['cands'][0][1].keys())
    # 特征尺度：用全样本标准差归一，否则 shanten(~50) 会压死 defense(~5)
    vals = {k: [] for k in terms}
    for s in samples:
        for _t, phi in s['cands']:
            for k in terms:
                vals[k].append(phi.get(k, 0.0))
    sd = {}
    for k in terms:
        m = sum(vals[k]) / len(vals[k])
        v = sum((x - m) ** 2 for x in vals[k]) / max(1, len(vals[k]) - 1)
        sd[k] = math.sqrt(v) or 1.0

    theta = {k: 1.0 for k in terms}
    T = args.temp
    b = 0.0                     # 回报基线（滑动平均）
    var_r = 1.0                 # 回报方差（滑动）—— 优势必须归一化
    hist = []

    for ep in range(args.epochs):
        tot_r, n, gn = 0.0, 0, 0
        grad = {k: 0.0 for k in terms}
        for s in samples:
            R = float(s['R'])
            tot_r += R
            n += 1
            # ★优势必须归一化★ 单局回报动辄 ±10000，不归一化会把权重
            #   一步顶到上限（实测第一次跑 37 项全部撞 3.0）。
            adv = (R - b) / max(1.0, math.sqrt(var_r))
            b = 0.9 * b + 0.1 * R
            var_r = 0.9 * var_r + 0.1 * (R - b) ** 2
            if abs(adv) < 1e-9:
                continue
            gn += 1
            cs = s['cands']
            # 策略：p ∝ exp(−Σθφ / T)（分数越低越该出）
            sc = []
            for _t, phi in cs:
                sc.append(-sum(theta[k] * phi.get(k, 0.0) for k in terms) / T)
            mx = max(sc)
            ex = [math.exp(x - mx) for x in sc]
            Z = sum(ex) or 1.0
            p = [x / Z for x in ex]
            # 实际选中的那张（若不在 TopK 里就跳过这条样本）
            ci = next((i for i, (t, _p) in enumerate(cs)
                       if t == s['chosen']), None)
            if ci is None:
                continue
            # ∇log p_c = (−φ_c + Σ p_j φ_j) / T
            for k in terms:
                mean_phi = sum(p[j] * cs[j][1].get(k, 0.0) for j in range(len(cs)))
                g = (-cs[ci][1].get(k, 0.0) + mean_phi) / T
                grad[k] += adv * g
        if gn == 0:
            break
        # 归一化 + 特征尺度还原 + 向 1.0 收缩（防止权重跑飞）
        # ★每轮步长裁剪★ 小样本下梯度方向噪声极大，不裁剪会一步顶到边界
        #   （实测 72 条样本时 37 项里有 4 项撞到 3.0 / 0.0）。
        step = {}
        for k in terms:
            step[k] = args.lr * grad[k] / gn * sd[k]
        mx = max((abs(v) for v in step.values()), default=0.0)
        if mx > args.max_step:
            for k in terms:
                step[k] *= args.max_step / mx
        for k in terms:
            theta[k] += step[k]
            theta[k] = 1.0 + (theta[k] - 1.0) * (1.0 - args.l2)
            theta[k] = max(0.2, min(2.5, theta[k]))
        hist.append(tot_r / max(1, n))

    moved = sorted(((abs(v - 1.0), k, v) for k, v in theta.items()), reverse=True)
    print('训练完成：%d 条样本 / %d 轮' % (len(samples), args.epochs))
    print('  权重移动最大的 8 项：')
    for d, k, v in moved[:8]:
        print('    %-14s %.3f  (%+.0f%%)' % (k, v, (v - 1) * 100))
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump({'SCORE_W': theta, 'sd': sd, 'samples': len(samples),
                   'epochs': args.epochs, 'temp': T}, f,
                  ensure_ascii=False, indent=1)
    print('→ %s' % args.out)
    return 0


# ══════════════════════════════════════════════════════════════
# 评估（换 seed，60 局配对）
# ══════════════════════════════════════════════════════════════
def cmd_eval(args):
    with open(args.weights, encoding='utf-8') as f:
        w = json.load(f)['SCORE_W']
    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    S.POLICY['_base'] = {'decider': 'bb', 'melds': False}
    # 权重不是"常量覆写"能表达的（SCORE_W 是 dict），走专用通道
    bb = S.BlackBox(mod, GUI)
    res = {}

    def work():
        for tag, weights in (('base', {}), ('cand', w)):
            mod.score_weights_reset()
            mod.score_weights_load(weights)
            rows = [S.simulate_one(args.seed + i, 'bb', bb, mod)
                    for i in range(args.games)]
            res[tag] = rows
            s = S.summarize(rows)
            print('[%s] 和了 %5.1f%% 番 %.2f 打点 %5.0f 听牌 %5.1f%% 放铳 %5.1f%% '
                  'EV %+6.0f'
                  % (tag, s['our_win_rate'] * 100, s['avg_han'], s['avg_ron_pts'],
                     s['tenpai_rate'] * 100, s['dealin_rate'] * 100, s['ev']))
        mod.score_weights_reset()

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
    th.join(timeout=60)
    bb.close()

    a = [r['our_delta'] for r in res['cand']]
    b = [r['our_delta'] for r in res['base']]
    d = [x - y for x, y in zip(a, b)]
    n = len(d)
    m = sum(d) / n
    sdd = math.sqrt(sum((x - m) ** 2 for x in d) / (n - 1)) or 1e-9
    t = m / (sdd / math.sqrt(n))
    print('\n配对检验（同 seed，n=%d）：EV %+.0f 点/局  t=%+.2f  %s'
          % (n, m, t, '显著' if abs(t) >= 2.05 else '不显著'))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)

    c = sub.add_parser('collect')
    c.add_argument('--games', type=int, default=40)
    c.add_argument('--seed', type=int, default=9000)
    c.add_argument('--out', default='_samples.jsonl')

    f = sub.add_parser('fit')
    f.add_argument('--samples', default='_samples.jsonl')
    f.add_argument('--epochs', type=int, default=200)
    f.add_argument('--lr', type=float, default=0.02)
    f.add_argument('--max-step', type=float, default=0.05,
                   help='每轮单项权重最大步长')
    f.add_argument('--temp', type=float, default=8.0)
    f.add_argument('--l2', type=float, default=0.02)
    f.add_argument('--out', default='_w.json')

    e = sub.add_parser('eval')
    e.add_argument('--weights', default='_w.json')
    e.add_argument('--games', type=int, default=60)
    e.add_argument('--seed', type=int, default=9000)

    args = ap.parse_args()
    return {'collect': cmd_collect, 'fit': cmd_fit, 'eval': cmd_eval}[args.cmd](args)


if __name__ == '__main__':
    sys.exit(main() or 0)
