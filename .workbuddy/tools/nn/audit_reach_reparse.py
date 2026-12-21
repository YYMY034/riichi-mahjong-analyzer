# -*- coding: utf-8 -*-
"""立直审计的**重新解读**：用修好的 `parse_reach_verdict` 重解析旧 JSON。

旧 JSON（2026-10-28）里的 `engine` 字段是被 bug 污染的（恒为 'no'），
但 `verdict` 原文还在，所以不必重跑引擎就能拿到真实分布 —— 这一份
先把结论摆正，再决定要不要重跑拿 `feat`。
"""
import collections
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROWS = json.load(open(os.path.join(HERE, 'buffer/reach_meld_audit.json'),
                      encoding='utf-8'))


def parse_reach_verdict(v):
    v = str(v or '')
    i = v.find('立直判断')
    if i < 0:
        return 'empty'
    j = v.find('[', i)
    k = v.find(']', j) if j >= 0 else -1
    core = v[j + 1:k] if (j >= 0 and k > j) else v[i:]
    if '\u2705' in core:          # ✅
        return 'yes'
    if '\u26a0\ufe0f' in core:    # ⚠️
        return 'maybe'
    return 'no'


def main():
    R = [r for r in ROWS if r['kind'] == 'reach']
    for r in R:
        r['eng'] = parse_reach_verdict(r['verdict'])

    print('=' * 78)
    print('立直审计重解析（旧 JSON，%d 条）' % len(R))
    print('=' * 78)
    cm = collections.Counter((r['mortal'], r['eng']) for r in R)
    print('  %-8s %6s %6s %6s %6s' % ('Mortal', 'yes', 'maybe', 'no', 'empty'))
    for m in ('yes', 'no'):
        print('  %-8s %6d %6d %6d %6d'
              % (m, cm[(m, 'yes')], cm[(m, 'maybe')], cm[(m, 'no')],
                 cm[(m, 'empty')]))

    ok = [r for r in R if r['eng'] != 'empty']
    a1 = np.mean([(r['mortal'] == 'yes') == (r['eng'] == 'yes') for r in ok])
    a2 = np.mean([(r['mortal'] == 'yes') == (r['eng'] in ('yes', 'maybe'))
                  for r in ok])
    print('\n  可解析 %d 条：严格一致率 %.1f%%；maybe 也算立直 %.1f%%'
          % (len(ok), 100 * a1, 100 * a2))

    def cost(r):
        return max(r['q_yes'], r['q_no']) - (r['q_yes']
                                             if r['eng'] in ('yes', 'maybe')
                                             else r['q_no'])

    c = np.array([cost(r) for r in ok])
    print('  平均 Q 损失 %+0.3f（总 %+0.1f，%d 条里 %d 条无损）'
          % (c.mean(), c.sum(), len(c), int((np.abs(c) < 1e-9).sum())))

    print('\n  分类别：')
    for tag, f in (('漏立直（该立没立）', lambda r: r['mortal'] == 'yes'
                   and r['eng'] == 'no'),
                   ('误立直（不该立却立）', lambda r: r['mortal'] == 'no'
                    and r['eng'] == 'yes'),
                   ('maybe 但该过', lambda r: r['mortal'] == 'no'
                    and r['eng'] == 'maybe'),
                   ('maybe 但该立', lambda r: r['mortal'] == 'yes'
                    and r['eng'] == 'maybe')):
        g = [r for r in ok if f(r)]
        if not g:
            print('    %-20s n=0' % tag)
            continue
        d = np.array([r['q_yes'] - r['q_no'] for r in g])
        print('    %-20s n=%3d  q差均值 %+7.3f  绝对损失和 %+7.1f'
              % (tag, len(g), d.mean(), np.abs(d).sum()))

    print('\n  按 q(立直) − q(打牌) 分档（可解析）：')
    print('    %-14s %5s %8s %8s %8s %8s'
          % ('区间', 'n', 'eng=yes', 'maybe', 'no', 'Mortal立直率'))
    d = np.array([r['q_yes'] - r['q_no'] for r in ok])
    for lo, hi in ((-99, -2), (-2, -0.5), (-0.5, 0.5), (0.5, 2), (2, 5),
                   (5, 99)):
        m = (d >= lo) & (d < hi)
        g = [r for k, r in enumerate(ok) if m[k]]
        if not g:
            continue
        print('    [%5.1f,%5.1f)  %5d %8d %8d %8d %8.0f%%'
              % (lo, hi, len(g),
                 sum(1 for r in g if r['eng'] == 'yes'),
                 sum(1 for r in g if r['eng'] == 'maybe'),
                 sum(1 for r in g if r['eng'] == 'no'),
                 100 * np.mean([r['mortal'] == 'yes' for r in g])))

    print('\n  空 verdict 的 25 条（引擎根本没产出立直判断行）：')
    e = [r for r in R if r['eng'] == 'empty']
    print('    Mortal 立直率 %.0f%%，q差均值 %+0.3f'
          % (100 * np.mean([r['mortal'] == 'yes' for r in e]),
             np.mean([r['q_yes'] - r['q_no'] for r in e])))
    cnt = collections.Counter(r['game'] for r in e)
    print('    按牌谱聚簇：%s' % cnt.most_common(6))
    print('    ⇒ 若集中在少数几局，说明是**状态重建漂移**（某一局的手牌/副露'
          '跟踪坏了），不是引擎判断问题')


if __name__ == '__main__':
    main()
