# -*- coding: utf-8 -*-
"""修正导出后指标反而降了？—— 先查正则是否还合适。

★★ 现象 ★★
同一批 386 个测试决策上：
    值头 决策内 ρ   v3 盲视 0.6676 → v4 修正 0.6113（降）
    危险头 决策内 ρ  v3 盲视 0.3266 → v4 修正 0.3062（降）
但危险头整体 ρ 0.507→0.603、AUC 0.770→0.791（升）。

特征严格变多了却排序变差，最可能是 **l2 没跟着重调**：
defense 的 std 从 9.4 涨到 18.2、shuntsu_break 从 4.5 涨到 15.2、
danger_score 从 0.56 涨到 2.47 —— 同一批噪声大的新维度在 l2=3.0 下
会被过度信任。所以扫一遍 l2，看 v4 在**它自己的最优点**上是否超过 v3。

用法：
  python sweep_l2_v4.py
"""
import io
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from compare_v3_v4 import DS, evaluate  # noqa: E402

OUT = os.path.join(ROOT, 'logs', 'sweep_l2_v4.json')
L2S = (0.3, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0)


def main():
    A = DS(os.path.join(HERE, 'buffer', 'real_v3.npz'), 'v3')
    B = DS(os.path.join(HERE, 'buffer', 'real_v4.npz'), 'v4')
    common = sorted(set(A.key) & set(B.key))
    seeds = sorted(set(k[0] for k in common))
    rng = np.random.default_rng(20261028)
    arr = np.array(seeds)
    rng.shuffle(arr)
    n_test = max(8, int(round(len(arr) * 0.2)))
    test_seeds = set(arr[:n_test].tolist())
    tr_k = [k for k in common if k[0] not in test_seeds]
    te_k = [k for k in common if k[0] in test_seeds]
    print('共同决策 %d / 训练 %d / 测试 %d'
          % (len(common), len(tr_k), len(te_k)))

    out = {}
    for tag, ds in (('v3', A), ('v4', B)):
        out[tag] = {}
        print('\n' + '=' * 66)
        print('%s（%s）' % (tag, ds.tag))
        print('=' * 66)
        print('  %-8s %12s %12s %12s %12s'
              % ('l2', '值头ρ', '值头R²', '危险ρ', '危险R²'))
        for l2 in L2S:
            r = evaluate(ds, tr_k, te_k, l2=l2)
            out[tag][str(l2)] = {
                'value_rho': r['value']['within_rho'],
                'value_r2': r['value']['within_r2'],
                'danger_rho': r['danger']['within_rho'],
                'danger_r2': r['danger']['within_r2'],
                'danger_auc': r['danger']['auc'],
                'q_loss_model': r['value']['q_loss_model'],
                'q_loss_engine': r['value']['q_loss_engine'],
                'same_pick': r['value']['same_pick'],
            }
            print('  %-8.1f %12.4f %12.4f %12.4f %12.4f'
                  % (l2, r['value']['within_rho'], r['value']['within_r2'],
                     r['danger']['within_rho'], r['danger']['within_r2']))

    print('\n' + '=' * 66)
    print('各自最优点对比')
    print('=' * 66)
    for metric in ('value_rho', 'value_r2', 'danger_rho', 'danger_r2',
                   'danger_auc'):
        best = {}
        for tag in ('v3', 'v4'):
            items = [(float(k), v[metric]) for k, v in out[tag].items()]
            best[tag] = max(items, key=lambda t: t[1])
        print('  %-12s  v3: %.4f @l2=%-6.1f   v4: %.4f @l2=%-6.1f   %+.4f'
              % (metric, best['v3'][1], best['v3'][0],
                 best['v4'][1], best['v4'][0],
                 best['v4'][1] - best['v3'][1]))
        out.setdefault('best', {}).setdefault(metric, {})['v3'] = best['v3']
        out['best'][metric]['v4'] = best['v4']

    json.dump(out, io.open(OUT, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
