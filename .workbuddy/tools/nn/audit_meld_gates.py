# -*- coding: utf-8 -*-
"""副露闸门归因：引擎"该鸣却没鸣"是被哪一道闸拦下的。

★★ 为什么要做这一步★★
副露这一侧的病灶是**纯召回**：
    该鸣 163 条，引擎只鸣了 45 条（召回 27.6%）
    "不该鸣却鸣"的损失恒为 0.00（精度 100%）
⇒ 缺的不是"筛掉坏鸣牌"的模型，而是"放开好鸣牌"的判据。
所以两段式的第一段不该是"按 q 差筛"，而是**按闸门归因筛**：
先看 118 个漏鸣分别死在哪一条判据上，再决定改哪一条。
（q 差在运行时根本拿不到，拿它当第一段门槛是拿不到的东西当输入。）

闸门归因靠 `verdict` 里 `_meld_verdict` 的原话，子串匹配：
    '副露后无役' / '没有**成立**役路' / '役路【立直】被打断'  → 役种闸
    '不进向听' / '退向听'                                    → 向听闸
    '不提速'                                                 → 速度闸
    '✅'                                                     → 其实推荐了（口径不一致）

用法：python audit_meld_gates.py [json]
"""
import json
import os
import re
import sys
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else 'buffer/reach_meld_audit3.json'


def gate_of(r):
    """这条裁决是被哪道闸拦下的（多道闸同时命中时按优先级取一个）。"""
    v = str(r.get('verdict') or '')
    if not v:
        return 'no_advice'
    if r.get('engine') != 'none':
        return 'accepted'
    if '\u2705' in v:                      # ✅ 但没被采纳 ⇒ 口径不一致
        return 'advised_but_rejected'
    if ('无役' in v or '成立**役路' in v or '役路【立直】被打断' in v
            or '没有**成立**役路' in v):
        return 'yaku'
    if '不进向听' in v or '退向听' in v or '向听' in v and '退' in v:
        return 'shanten'
    if '不提速' in v:
        return 'speed'
    if '\u274c' in v:                      # ❌
        return 'other_no'
    return 'unknown'


def main():
    rows = json.load(open(os.path.join(HERE, SRC), encoding='utf-8'))
    M = [r for r in rows if r['kind'] == 'meld']
    for r in M:
        r['gap'] = r['q_yes'] - r['q_no']
        r['eng_do'] = r['engine'] != 'none'
        r['gate'] = gate_of(r)
        r['loss'] = r['q_yes'] - (r['q_eng'] if r['eng_do'] else r['q_no'])

    print('=' * 94)
    print('副露闸门归因（%s，%d 条）' % (SRC, len(M)))
    print('=' * 94)

    print('\n  闸门分布 × Mortal 该不该鸣：')
    print('    %-22s %6s %8s %8s %9s %9s'
          % ('闸门', 'n', '该鸣', '该过', '该鸣占比', '漏鸣白扔'))
    by = defaultdict(list)
    for r in M:
        by[r['gate']].append(r)
    for g in sorted(by, key=lambda k: -len(by[k])):
        sub = by[g]
        n_mor = sum(1 for r in sub if r['q_yes'] > r['q_no'])
        thrown = sum(r['gap'] for r in sub
                     if r['gap'] > 0 and not r['eng_do'])
        print('    %-22s %6d %8d %8d %8.1f%% %9.2f'
              % (g, len(sub), n_mor, len(sub) - n_mor,
                 100 * n_mor / max(len(sub), 1), thrown))

    print('\n  只看向听数（sh_before）× 该不该鸣：')
    print('    %-8s %6s %8s %9s %9s' % ('向听', 'n', '该鸣率', '引擎鸣率',
                                        '白扔'))
    for s in sorted(set(r.get('sh_before') for r in M
                        if r.get('sh_before') is not None)):
        sub = [r for r in M if r.get('sh_before') == s]
        print('    %-8d %6d %7.1f%% %8.1f%% %9.2f'
              % (s, len(sub), 100 * np.mean([r['gap'] > 0 for r in sub]),
                 100 * np.mean([r['eng_do'] for r in sub]),
                 sum(r['gap'] for r in sub if r['gap'] > 0
                     and not r['eng_do'])))

    print('\n  役牌 / 宝牌 的交互（"该鸣"比例）：')
    for tag, f in (('被鸣的是字牌', lambda r: r.get('yakuhai')),
                   ('手里有宝牌', lambda r: (r.get('n_dora') or 0) > 0),
                   ('已有副露', lambda r: (r.get('n_meld') or 0) > 0)):
        sub = [r for r in M if f(r)]
        if len(sub) < 10:
            print('    %-14s n=%d（太少，跳过）' % (tag, len(sub)))
            continue
        print('    %-14s n=%4d  该鸣率 %5.1f%%  引擎鸣率 %5.1f%%  白扔 %+7.2f'
              % (tag, len(sub), 100 * np.mean([r['gap'] > 0 for r in sub]),
                 100 * np.mean([r['eng_do'] for r in sub]),
                 sum(r['gap'] for r in sub if r['gap'] > 0
                     and not r['eng_do'])))

    print('\n  ★关键：放开役种闸的**收益 / 风险**★')
    print('    %-14s %6s %10s %10s %10s'
          % ('闸门', 'n', '放开可赚', '放开会亏', '净值'))
    for g in ('yaku', 'shanten', 'speed'):
        sub = [r for r in by.get(g, []) if not r['eng_do']]
        if not sub:
            continue
        gain = sum(r['gap'] for r in sub if r['gap'] > 0)
        risk = sum(-r['gap'] for r in sub if r['gap'] < 0)
        print('    %-14s %6d %10.2f %10.2f %+10.2f'
              % (g, len(sub), gain, risk, gain - risk))
    print('    （"放开会亏"= 这些点上 Mortal 也认为该过，放开就是白亏）')

    print('\n  只放开"高价值区"呢（按引擎可观测特征切，不用 q 差）：')
    print('    %-26s %6s %9s %9s %9s'
          % ('条件', 'n', '放开可赚', '放开会亏', '净值'))
    conds = (
        ('役种闸 & 手里无宝牌', lambda r: r['gate'] == 'yaku'
         and (r.get('n_dora') or 0) == 0),
        ('役种闸 & 手里有宝牌', lambda r: r['gate'] == 'yaku'
         and (r.get('n_dora') or 0) > 0),
        ('役种闸 & 向听<=2', lambda r: r['gate'] == 'yaku'
         and (r.get('sh_before') or 9) <= 2),
        ('役种闸 & 向听>=3', lambda r: r['gate'] == 'yaku'
         and (r.get('sh_before') or 9) >= 3),
        ('役种闸 & 被鸣是字牌', lambda r: r['gate'] == 'yaku'
         and r.get('yakuhai')),
    )
    for tag, f in conds:
        sub = [r for r in M if f(r) and not r['eng_do']]
        if not sub:
            print('    %-26s %6d  ——' % (tag, 0))
            continue
        gain = sum(r['gap'] for r in sub if r['gap'] > 0)
        risk = sum(-r['gap'] for r in sub if r['gap'] < 0)
        print('    %-26s %6d %9.2f %9.2f %+9.2f'
              % (tag, len(sub), gain, risk, gain - risk))

    print('\n  被拦下的裁决原文样例（役种闸，按 gap 从大到小）：')
    ys = sorted([r for r in M if r['gate'] == 'yaku' and r['gap'] > 2],
                key=lambda r: -r['gap'])[:6]
    for r in ys:
        print('    %s#%-3d gap %+6.2f  %s'
              % (r['game'][-12:], r['idx'], r['gap'],
                 str(r.get('verdict'))[:120]))


if __name__ == '__main__':
    main()
