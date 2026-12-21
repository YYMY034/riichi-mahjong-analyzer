# -*- coding: utf-8 -*-
"""Step 3：离线复验「危险度闸门」—— 同时看防守收益和进攻代价。

★★ 为什么必须双边看 ★★
只看「放铳期望损失」会得出荒谬结论：永远打最安全的牌，损失趋近 0，
但你也不会和牌。第一版评估里 P4（决策内取 hz 最小）看起来最好，就是这种退化。

★★ 基线必须是「引擎的真实选择」，不是 Σφ 的 argmax ★★
npz 的候选行序就是引擎的排序（第 0 行 = 引擎实际会打的那张）。
实测：第 0 行 Q 损失 1.015，而**裸 Σφ 取最大值**的 Q 损失是 6.320 ——
也就是说 L9036 的好形率/advance 分层和 L9611 的闸门干了 6 倍于 Σφ 的活。
拿 Σφ argmax 当基线会把危险度头的效果夸大 6 倍。

所以本脚本用**名次**做基线：score = −名次归一化 − λ × danger。
λ=0 精确等于现在的引擎。

评估口径（全部离线、同一批真实局面、配对）：
  · 配对差 std 只有个位数点/局，而跑对局评估是 4758 点/局 —— 信噪比差 1600 倍
  · 所以 1437 个决策就能拿到 t>4 的结论

用法：
  python eval_danger_offline.py
  python eval_danger_offline.py --lams 0,0.1,0.25,0.5,1,2,4
"""
import argparse
import io
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from train_danger import build_design, ridge_pred  # noqa: E402


def paired_t(d):
    d = np.asarray(d, dtype=np.float64)
    if len(d) < 2:
        return float('nan'), float('nan')
    m, sd = d.mean(), d.std(ddof=1)
    if sd < 1e-12:
        return float('nan'), float('nan')
    t = m / (sd / math.sqrt(len(d)))
    return float(t), float(math.erfc(abs(t) / math.sqrt(2.0)))


def znorm(v):
    """决策内归一化到 [0,1]，1 = 最该选。"""
    mx, mn = v.max(), v.min()
    if mx - mn < 1e-9:
        return np.zeros_like(v)
    return (v - mn) / (mx - mn)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--npz', default=os.path.join(HERE, 'buffer', 'real_v3.npz'))
    ap.add_argument('--ckpt', default=os.path.join(HERE, 'ckpt', 'danger.npz'))
    ap.add_argument('--lams', default='0,0.1,0.2,0.35,0.5,0.75,1.0,1.5,2.5')
    args = ap.parse_args()

    for p in (args.npz, args.ckpt):
        if not os.path.exists(p):
            print('缺文件：%s' % p)
            return 1
    lams = [float(x) for x in args.lams.split(',') if x.strip()]

    d = np.load(args.npz, allow_pickle=True)
    feats = d['feats'].astype(np.float64)
    aux = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    actual = d['actual'].astype(np.int64)
    best = d['best'].astype(np.int64)

    ck = np.load(args.ckpt, allow_pickle=True)
    model = {'w': ck['w'], 'b': float(ck['b'][0]),
             'mu': ck['mu'], 'sd': ck['sd']}

    n_dec = len(ptr) - 1
    rows = []        # 每个决策一行：各种策略的 (q_pick, danger_pick, q_best, hz_pick)
    for i in range(n_dec):
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2:
            continue
        if not (np.isfinite(hz[s:e]).all() and np.isfinite(hv[s:e]).all()):
            continue
        qb = q[s:e]
        hzb = hz[s:e]
        hvb = hv[s:e]
        exp_loss = hzb * hvb
        pred = ridge_pred(model, build_design(feats[s:e], aux[s:e]))

        # 名次基线：行序 = 引擎排序，第 0 行 = 引擎的选择
        K = e - s
        base_score = -np.arange(K, dtype=np.float64) / max(1, K - 1)
        dn = znorm(pred)          # 1 = 最危险

        rec = {'q_best': float(qb.max()),
               'q_actual': float(qb[int(actual[i]) - s])
               if 0 <= int(actual[i]) - s < e - s else float('nan'),
               'loss_actual': float(exp_loss[int(actual[i]) - s])
               if 0 <= int(actual[i]) - s < e - s else float('nan'),
               'hz_actual': float(hzb[int(actual[i]) - s])
               if 0 <= int(actual[i]) - s < e - s else float('nan'),
               'loss_mortal': float(exp_loss[int(best[i]) - s])
               if 0 <= int(best[i]) - s < e - s else float('nan'),
               'hz_mortal': float(hzb[int(best[i]) - s])
               if 0 <= int(best[i]) - s < e - s else float('nan')}
        for lam in lams:
            j = int(np.argmax(base_score - lam * dn))
            rec['lam_%.2f' % lam] = (float(qb[j]), float(exp_loss[j]),
                                     float(hzb[j]), j)
        rows.append(rec)

    n = len(rows)
    print('评估 %d 个决策（候选的 hz/hv 齐全，且决策内 >=2 候选）\n' % n)

    def agg(vals):
        v = np.asarray(vals, dtype=np.float64)
        v = v[np.isfinite(v)]
        return float(v.mean()) if len(v) else float('nan')

    q_best = agg([r['q_best'] for r in rows])
    print('=== 基线 ===')
    print('  Mortal 最优 Q（天花板）        %+.4f' % q_best)
    print('  真实玩家   Q=%+.4f  Q损失=%.4f  放铳损失=%+.4f  hz=%.4f'
          % (agg([r['q_actual'] for r in rows]),
             q_best - agg([r['q_actual'] for r in rows]),
             agg([r['loss_actual'] for r in rows]),
             agg([r['hz_actual'] for r in rows])))
    print('  Mortal 选  Q=%+.4f  Q损失=%.4f  放铳损失=%+.4f  hz=%.4f'
          % (q_best, 0.0,
             agg([r['loss_mortal'] for r in rows]),
             agg([r['hz_mortal'] for r in rows])))

    print('\n=== λ 扫描：score = Σφ − λ × danger ===')
    print('  %-6s %10s %10s %11s %9s %9s' %
          ('λ', 'Q损失', '放铳损失', 'hz(放铳率)', 'ΔQ', 'Δ放铳'))
    base_q = base_l = None
    out = []
    for lam in lams:
        qq = agg([r['lam_%.2f' % lam][0] for r in rows])
        ll = agg([r['lam_%.2f' % lam][1] for r in rows])
        hh = agg([r['lam_%.2f' % lam][2] for r in rows])
        qreg = q_best - qq
        if base_q is None:
            base_q, base_l = qreg, ll
        print('  %-6.2f %+10.4f %+10.4f %11.4f %+9.4f %+9.4f'
              % (lam, qreg, ll, hh, qreg - base_q, ll - base_l))
        out.append({'lam': lam, 'q_regret': qreg, 'danger_loss': ll,
                    'hz': hh, 'dq': qreg - base_q, 'dloss': ll - base_l})

    print('\n=== 怎么读这张表 ===')
    print('  λ=0 是现在的引擎。ΔQ 为负 = 期望点数变好；Δ放铳为正 = 更安全（损失变小）。')
    print('  两个都为正/负同向的区间就是「白拿」——既不丢分又少放铳。')

    # 推荐 λ：Q 损失最小，且放铳损失不能变差（dloss >= 0）
    cand = [o for o in out if o['lam'] > 0 and o['dloss'] >= 0]
    if cand:
        best = min(cand, key=lambda o: o['q_regret'])
        print()
        print('  ✅ 推荐 λ=%.2f' % best['lam'])
        print('     Q 损失 %+.4f → %+.4f  （Δ%+.4f，%s）'
              % ([o for o in out if o['lam'] == 0][0]['q_regret'],
                 best['q_regret'], best['dq'],
                 '改善' if best['dq'] < 0 else '变差'))
        print('     放铳损失 %+.4f → %+.4f  （Δ%+.4f，更安全）'
              % ([o for o in out if o['lam'] == 0][0]['danger_loss'],
                 best['danger_loss'], best['dloss']))
        # 配对显著性
        dl = [r['lam_%.2f' % best['lam']][1] - r['lam_0.00'][1] for r in rows]
        dq = [r['lam_%.2f' % best['lam']][0] - r['lam_0.00'][0] for r in rows]
        t, p = paired_t(dl)
        tq, pq = paired_t(dq)
        print('     放铳损失减少  配对 t=%+.2f  p=%.4g' % (t, p))
        print('     选中牌 Q 提升  配对 t=%+.2f  p=%.4g' % (tq, pq))
        flips = sum(1 for r in rows
                    if r['lam_%.2f' % best['lam']][3] != r['lam_0.00'][3])
        print('     改变选择的决策：%d/%d = %.1f%%'
              % (flips, len(rows), 100.0 * flips / len(rows)))
        per_game = float(np.mean(dq)) * 6.2
        print('     折算每局点数提升约 %+.2f 点（按每局 6.2 个可评估决策）'
              % per_game)
        best_lam = best['lam']
    else:
        print()
        print('  ❌ 没有任何 λ 能在不损害放铳损失的前提下改善 Q ——')
        print('     说明危险度头和现有引擎在打架，需要补特征或换目标。')
        best_lam = None

    p = os.path.join(ROOT, 'logs', 'danger_gate_eval.json')
    json.dump({'n_dec': n, 'q_best': q_best, 'sweep': out,
               'recommended_lam': best_lam},
              io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print('\n→ %s' % p)
    return 0


if __name__ == '__main__':
    sys.exit(main())
