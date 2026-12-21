# -*- coding: utf-8 -*-
"""策略实验台：这些头该怎么接进引擎？

★★ 为什么先离线比策略，而不是直接改引擎 ★★
接入方式有无穷多种（谁排第一、危险度罚多少、允不允许大幅偏离引擎），
直接改引擎再跑对局，信噪比差 1600 倍（配对差 std 2.86 点/局 vs 跑对局 4615 点/局）。
所以先在同一批真实局面上做配对比较，选出赢家，再改代码。

★★ 基线口径（必须说清）★★
npz 候选块第 0 行 = **引擎的推荐**（实测 97.7% 命中）。
npz 的 `actual` 是**真实玩家**打出的牌，不是引擎的选择。
所以本脚本给三条基线：
    引擎推荐（第0行） / 真实玩家（actual） / Mortal 最优（天花板）

★★ 指标 ★★
Q损失       = q[Mortal最优] − q[所选]        （越低越好，Mortal 的尺度）
放铳损失     = hz × hv                        （期望丢的点数）
每局折算     = ΔQ × 6.2                       （项目既有口径：每局 6.2 个可评估决策）

★★ 采纳条件（硬性）★★
1. Q损失比引擎低
2. 放铳损失不比引擎差（不能靠"永远打最安全"刷分）
3. 两个半区**同向**
不满足就报"不采纳"，不许只报一个漂亮的平均数。

用法：
  python policy_lab.py
"""
import io
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from train_heads import build_design_pd, design_d  # noqa: E402
from train_danger import build_design, ridge_pred, spearman  # noqa: E402

OUT = os.path.join(ROOT, 'logs', 'policy_lab.json')
DEC_PER_GAME = 6.2


def paired_t(d):
    d = np.asarray(d, dtype=np.float64)
    d = d[np.isfinite(d)]
    if len(d) < 3:
        return float('nan'), float('nan')
    m, sd = d.mean(), d.std(ddof=1)
    if sd < 1e-12:
        return float('nan'), float('nan')
    t = m / (sd / math.sqrt(len(d)))
    return float(t), float(math.erfc(abs(t) / math.sqrt(2.0)))


def znorm(v):
    mx, mn = np.nanmax(v), np.nanmin(v)
    if mx - mn < 1e-9:
        return np.zeros_like(v)
    return (v - mn) / (mx - mn)


def load_head(path):
    z = np.load(path, allow_pickle=True)
    return {'w': z['w'], 'b': float(z['b'][0]), 'mu': z['mu'], 'sd': z['sd'],
            'cols': z['cols'].astype(np.int64)}


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--ckpt', default='_eval',
                    help='ckpt 前缀：_eval（默认，训练集局训练的）/ ho（留出集训练）')
    ap.add_argument('--seeds-from', default='',
                    help='npz 路径：只评估其中出现过的局（端到端 A/B 的同一批局）')
    args = ap.parse_args()

    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    feats = d['feats'].astype(np.float64)
    aux = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    best = d['best'].astype(np.int64)
    actual = d['actual'].astype(np.int64)
    n_dec = len(ptr) - 1

    F = build_design_pd(feats, aux, ptr)   # 与运行时同构
    D = design_d(F, ptr)
    mv = load_head(os.path.join(HERE, 'ckpt', '%s_value.npz' % args.ckpt))
    md = load_head(os.path.join(HERE, 'ckpt', '%s_danger.npz' % args.ckpt))
    pv_all = ridge_pred(mv, F[:, mv['cols']])
    pd_all = ridge_pred(md, D)

    seeds = np.unique(seed)
    rng = np.random.default_rng(20261028)
    arr = seeds.copy()
    rng.shuffle(arr)
    n_test = max(8, int(round(len(arr) * 0.2)))
    test_seeds = set(arr[:n_test].tolist())
    if args.seeds_from:
        # 指定了局集合就用它 —— 这样才能拿「离线预测」和「端到端实测」
        # 在同一批局上直接对账，否则两个数永远差着一层。
        hp = args.seeds_from if os.path.isabs(args.seeds_from) \
            else os.path.join(HERE, args.seeds_from)
        test_seeds = set(np.load(hp, allow_pickle=True)['seed'].astype(int).tolist())
        test_seeds &= set(seeds.tolist())
        n_test = len(test_seeds)
        print('评估局：%d 局（来自 %s）'
              % (n_test, os.path.basename(hp)))
    te_seeds = np.array(sorted(test_seeds))
    np.random.default_rng(7).shuffle(te_seeds)
    h1 = set(te_seeds[:len(te_seeds) // 2].tolist())
    h2 = set(te_seeds[len(te_seeds) // 2:].tolist())

    # ---------- 先确定引擎的真实名次序 ----------
    # 行序看起来是「第0行=引擎推荐，其余按 total_score 递增」。
    # 若成立，引擎的第2名应是最后一行。用 Q 损失验证两种读法。
    ord_a, ord_b = [], []          # A: 行序即名次；B: 第0行 + 倒序
    for i in range(n_dec):
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2:
            continue
        b = int(best[i])
        if not (s <= b < e):
            continue
        ord_a.append(q[b] - q[s])
        ord_b.append(q[b] - q[e - 1])
    print('=' * 72)
    print('候选块行序的读法验证（Q损失，越低越像引擎的名次序）')
    print('=' * 72)
    print('  A 行序即名次（第0行最优）        %.4f' % np.mean(ord_a))
    print('  B 第0行 + 其余倒序（末行次优）    %.4f' % np.mean(ord_b))
    use_reverse = np.mean(ord_b) < np.mean(ord_a)
    print('  ⇒ 采用 %s' % ('B（第0行 + 倒序）' if use_reverse else 'A（行序）'))

    # ---------- 逐决策评估 ----------
    def rank_score(K):
        """引擎名次分：1 = 最优，0 = 最差。"""
        sc = np.empty(K)
        order = ([0] + list(range(K - 1, 0, -1))) if use_reverse else list(range(K))
        for r, j in enumerate(order):
            sc[j] = 1.0 - r / max(1, K - 1)
        return sc

    LAMS = (0.0, 0.25, 0.5, 1.0, 2.0)
    recs = []
    _rho_phi = []
    for i in range(n_dec):
        # ★只评估测试局★
        # 之前漏了这一行，recs 把训练局也算了进来 —— 头在自己的训练数据上
        # 评估会虚高，而且主表和双半区表会互相矛盾（一个含训练局一个不含）。
        if int(seed[i]) not in test_seeds:
            continue
        s, e = ptr[i], ptr[i + 1]
        K = e - s
        if K < 2:
            continue
        if not (np.isfinite(hz[s:e]).all() and np.isfinite(hv[s:e]).all()):
            continue
        b = int(best[i]) - s
        a = int(actual[i]) - s
        if not (0 <= b < K):
            continue
        qq, hzb, hvb = q[s:e], hz[s:e], hv[s:e]
        pv, pd = pv_all[s:e], pd_all[s:e]
        loss_d = hzb * hvb                     # 放铳期望点数
        rs = rank_score(K)
        vn = znorm(pv)
        dn = znorm(pd)

        phi_sum = feats[s:e].sum(axis=1)      # Σφ 升序 = 引擎主排序键
        # Σφ 与 npz 行序的一致度（行序 = 引擎最终序，含分层/闸门分区）
        if K >= 3:
            rr = np.argsort(np.argsort(phi_sum))
            _rho_phi.append(spearman(rr, np.arange(K)))
        rec = {'seed': int(seed[i]), 'K': K,
               'q_best': float(qq[b]), 'best': b,
               'q_engine': float(qq[0]), 'd_engine': float(loss_d[0]),
               'q_human': float(qq[a]) if 0 <= a < K else float('nan'),
               'd_human': float(loss_d[a]) if 0 <= a < K else float('nan'),
               'pick': {}}

        def put(name, j):
            rec['pick'][name] = (float(qq[j]), float(loss_d[j]), int(j))

        put('engine', 0)
        put('value', int(np.argmax(pv)))
        put('danger_only', int(np.argmax(-pd)))
        for k in (2, 3, 5):
            if K >= k:
                order = ([0] + list(range(K - 1, 0, -1))) if use_reverse \
                    else list(range(K))
                cand = order[:k]
                j = cand[int(np.argmax(pv[cand]))]
                put('value_top%d' % k, j)
        # ★只用 total_score 就能复现的版本★（运行时 rescore 只有这个）
        # 离线没有 total_score，用 Σφ 近似（SCORE_W 默认全 1.0）
        for k in (2, 3, 5):
            if K >= k:
                cand = list(np.argsort(phi_sum)[:k])
                put('value_phi_top%d' % k, cand[int(np.argmax(pv[cand]))])
        for lam in LAMS:
            put('rank_d%.2f' % lam, int(np.argmax(rs - lam * dn)))
            put('value_d%.2f' % lam, int(np.argmax(vn - lam * dn)))
        recs.append(rec)

    print('\n评估 %d 个决策（%d 局测试集，候选 hz/hv 齐全）'
          % (len(recs), n_test))

    print('\nΣφ 升序 与 npz 行序 的 Spearman = %+.3f（1.0 = 完全一致）'
          % float(np.nanmean(_rho_phi)))
    names = ['engine', 'value', 'danger_only'] \
        + ['value_top%d' % k for k in (2, 3, 5)] \
        + ['value_phi_top%d' % k for k in (2, 3, 5)] \
        + ['rank_d%.2f' % l for l in LAMS if l > 0] \
        + ['value_d%.2f' % l for l in LAMS]

    def agg(name, key, sub=None):
        v = []
        for r in recs:
            if sub is not None and r['seed'] not in sub:
                continue
            if name not in r['pick']:      # K < k 时该策略不存在
                continue
            v.append(r['pick'][name][key])
        v = np.asarray(v, dtype=np.float64)
        return float(np.nanmean(v)) if len(v) else float('nan')

    def regret(name, sub=None):
        v = []
        for r in recs:
            if sub is not None and r['seed'] not in sub:
                continue
            if name not in r['pick']:
                continue
            v.append(r['q_best'] - r['pick'][name][0])
        return float(np.nanmean(v)) if v else float('nan')

    q_eng = regret('engine')
    d_eng = agg('engine', 1)
    print('\n' + '=' * 78)
    print('%-16s %9s %9s %9s %10s %8s' %
          ('策略', 'Q损失', 'ΔQ', '放铳损失', 'Δ放铳', '每局Δ点'))
    print('=' * 78)
    print('%-16s %9.4f %9s %9.4f %10s' % ('引擎推荐', q_eng, '—', d_eng, '—'))
    print('%-16s %9.4f %9s %9.4f %10s' % (
        '真实玩家', np.nanmean([r['q_best'] - r['q_human'] for r in recs]), '—',
        np.nanmean([r['d_human'] for r in recs]), '—'))
    print('-' * 78)
    rows = []
    for nm in names:
        qr = regret(nm)
        dl = agg(nm, 1)
        dq = qr - q_eng
        dd = dl - d_eng
        per = -dq * DEC_PER_GAME
        print('%-16s %9.4f %+9.4f %9.4f %+10.4f %+8.2f'
              % (nm, qr, dq, dl, dd, per))
        rows.append({'name': nm, 'q_regret': qr, 'dq': dq,
                     'danger_loss': dl, 'dd': dd, 'per_game': per})

    # ---------- 双半区复核 ----------
    print('\n' + '=' * 78)
    print('双半区复核（只有两半同向才算数）')
    print('=' * 78)
    print('  %-16s %10s %10s %10s %10s' %
          ('策略', '半1 ΔQ', '半2 ΔQ', '半1 Δ放铳', '半2 Δ放铳'))
    ok_rows = []
    for r in rows:
        nm = r['name']
        d1 = regret(nm, h1) - regret('engine', h1)
        d2 = regret(nm, h2) - regret('engine', h2)
        e1 = agg(nm, 1, h1) - agg('engine', 1, h1)
        e2 = agg(nm, 1, h2) - agg('engine', 1, h2)
        r['half'] = {'dq1': d1, 'dq2': d2, 'dd1': e1, 'dd2': e2}
        both_q = d1 < 0 and d2 < 0
        # 放铳损失 = hz*hv，hv 为负 ⇒ 数值越负越糟。'不变差' = 新值 >= 旧值
        both_d = e1 >= -1e-9 and e2 >= -1e-9
        mark = ''
        if both_q and both_d:
            mark = '  ✅ 两半都赢'
            ok_rows.append(r)
        elif both_q:
            mark = '  ⚠️ Q 两半都赢但放铳变差'
        print('  %-16s %+10.4f %+10.4f %+10.4f %+10.4f%s'
              % (nm, d1, d2, e1, e2, mark))

    print('\n' + '=' * 78)
    if ok_rows:
        best = min(ok_rows, key=lambda r: r['q_regret'])
        t, p = paired_t([r['q_best'] - r['pick'][best['name']][0]
                         - (r['q_best'] - r['pick']['engine'][0]) for r in recs])
        print('✅ 采纳：%s' % best['name'])
        print('   Q损失 %.4f → %.4f（%+.4f，配对 t=%+.2f p=%.4g）'
              % (q_eng, best['q_regret'], best['dq'], t, p))
        print('   放铳损失 %.4f → %.4f（%+.4f）'
              % (d_eng, best['danger_loss'], best['dd']))
        print('   折算每局 %+.2f 点' % best['per_game'])
        print('   改变选择的决策：%.1f%%'
              % (100.0 * np.mean([r['pick'][best['name']][2] != 0 for r in recs])))
        winner = best['name']
    else:
        print('❌ 没有策略同时满足「Q 两半都赢 + 放铳不变差」⇒ 不采纳任何改动')
        winner = None

    out_path = OUT
    if args.seeds_from or args.ckpt != '_eval':
        tag = (args.ckpt + '_' + os.path.basename(args.seeds_from).replace('.npz', '')) \
            if args.seeds_from else args.ckpt
        out_path = os.path.join(ROOT, 'logs', 'policy_lab_%s.json' % tag)
    json.dump({'n_dec': len(recs), 'n_test_games': n_test,
               'use_reverse_order': bool(use_reverse),
               'ckpt': args.ckpt,
               'seeds_from': os.path.basename(args.seeds_from) or None,
               'engine_q_regret': q_eng, 'engine_danger_loss': d_eng,
               'rows': rows, 'winner': winner},
              io.open(out_path, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('\n→ %s' % out_path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
