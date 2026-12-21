# -*- coding: utf-8 -*-
"""副露审计的**分档代价**：哪一档该上模型、哪一档保持规则。

上一轮已经看出方向（q差<0.5 的 901 点引擎鸣率 4.2% 是对的；
q差>3 的 43 点只鸣 44.2% 是错的），但没算清**两段式该怎么切**。
这里把「按 q 差分档 → 引擎鸣率 → 该档可赚 / 白扔」摆成一张表，
再按 pon/chi 拆开 —— 因为碰和吃的门槛不该是同一个。

用法：python audit_meld_bands.py [json]
"""
import json
import os
import sys
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else 'buffer/reach_meld_audit.json'


def main():
    rows = json.load(open(os.path.join(HERE, SRC), encoding='utf-8'))
    M = [r for r in rows if r['kind'] == 'meld']
    print('=' * 92)
    print('副露审计（%s，%d 条）' % (SRC, len(M)))
    print('=' * 92)
    print('  Mortal 选择：%s' % dict(Counter(r['mortal'] for r in M)))
    print('  引擎选择：  %s' % dict(Counter(r['engine'] for r in M)))

    # 统一到「二分」：鸣 vs 过。engine 的 pon/chi/kan 都算鸣。
    for r in M:
        r['gap'] = r['q_yes'] - r['q_no']       # >0 ⇒ 该鸣
        r['eng_do'] = r['engine'] != 'none'
        r['mor_do'] = r['mortal'] != 'none'
        # 引擎若鸣了，它拿到的是 q_eng（它选的那一档）；否则是 q_no
        r['got'] = r['q_eng'] if r['eng_do'] else r['q_no']
        r['loss'] = r['q_yes'] - r['got']       # 相对 Mortal 最优的损失

    print('\n  二分混淆（该鸣 = Mortal 选了 pon/chi/kan）：')
    cm = Counter((r['mor_do'], r['eng_do']) for r in M)
    print('    %-10s %8s %8s' % ('', '引擎鸣', '引擎过'))
    print('    %-10s %8d %8d' % ('Mortal 该鸣', cm[(True, True)],
                                cm[(True, False)]))
    print('    %-10s %8d %8d' % ('Mortal 该过', cm[(False, True)],
                                cm[(False, False)]))
    print('    一致率 %.1f%%' % (100 * np.mean([r['mor_do'] == r['eng_do']
                                               for r in M])))

    print('\n  按 q(最佳鸣牌) − q(过) 分档：')
    print('    %-14s %5s %8s %8s %9s %9s %9s'
          % ('区间', 'n', '引擎鸣率', '该鸣率', '白扔', '多亏', '净损失'))
    for lo, hi in ((-99, -2), (-2, -0.5), (-0.5, 0), (0, 0.5), (0.5, 1.5),
                   (1.5, 3), (3, 6), (6, 99)):
        g = [r for r in M if lo <= r['gap'] < hi]
        if not g:
            continue
        rate = np.mean([r['eng_do'] for r in g])
        mrate = np.mean([r['mor_do'] for r in g])
        # 白扔 = 该鸣却过（引擎过、gap>0）
        thrown = sum(r['gap'] for r in g if r['gap'] > 0 and not r['eng_do'])
        # 多亏 = 不该鸣却鸣（引擎鸣、gap<0）
        wasted = sum(-r['gap'] for r in g if r['gap'] < 0 and r['eng_do'])
        # 净损失 = 引擎相对最优（含"鸣错档"的差）
        net = sum(r['loss'] for r in g)
        print('    [%5.1f,%5.1f)  %5d %7.1f%% %7.1f%% %9.2f %9.2f %9.2f'
              % (lo, hi, len(g), 100 * rate, 100 * mrate,
                 thrown, wasted, net))

    tot = sum(r['loss'] for r in M)
    print('\n  合计损失 %+0.1f（%d 条，平均 %+0.4f）' % (tot, len(M),
                                                    tot / len(M)))
    hi3 = [r for r in M if r['gap'] > 3]
    print('  q差>3 的 %d 条贡献 %+0.1f（%.0f%%）'
          % (len(hi3), sum(r['loss'] for r in hi3),
             100 * sum(r['loss'] for r in hi3) / max(tot, 1e-9)))

    print('\n  按引擎实际动作拆（鸣了的是哪一档）：')
    for k in ('pon', 'chi', 'kan', 'none'):
        g = [r for r in M if r['engine'] == k]
        if not g:
            continue
        print('    %-6s n=%4d  平均 gap %+6.3f  平均损失 %+6.3f  总 %+8.1f'
              % (k, len(g), np.mean([r['gap'] for r in g]),
                 np.mean([r['loss'] for r in g]), sum(r['loss'] for r in g)))

    print('\n  两段式候选切点（高价值段上模型，低价值段保持规则）：')
    print('    %-14s %5s %8s %9s %9s %9s'
          % ('门槛', 'n_hi', '占样本', '高段白扔', '高段净损失', '低段净损失'))
    for t in (0.5, 1.0, 1.5, 2.0, 3.0):
        hi = [r for r in M if r['gap'] >= t]
        lo = [r for r in M if r['gap'] < t]
        thrown = sum(r['gap'] for r in hi if not r['eng_do'])
        print('    gap>=%-8.1f %5d %7.1f%% %9.2f %9.2f %9.2f'
              % (t, len(hi), 100 * len(hi) / len(M), thrown,
                 sum(r['loss'] for r in hi), sum(r['loss'] for r in lo)))

    print('\n  低价值段（gap<0.5）的"多亏"检查 —— 这一段规则是对的就不该动：')
    lo = [r for r in M if r['gap'] < 0.5]
    print('    n=%d，引擎鸣了 %d 条（%.1f%%），其中不该鸣 %d 条，多亏 %+0.2f'
          % (len(lo), sum(1 for r in lo if r['eng_do']),
             100 * np.mean([r['eng_do'] for r in lo]),
             sum(1 for r in lo if r['eng_do'] and r['gap'] < 0),
             sum(-r['gap'] for r in lo if r['eng_do'] and r['gap'] < 0)))


if __name__ == '__main__':
    main()
