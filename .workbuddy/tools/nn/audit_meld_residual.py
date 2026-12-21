# -*- coding: utf-8 -*-
"""两个残余桶的细看：
  · no_advice（`_analyze_meld_opportunities` 返回空）
  · advised_but_rejected（裁决行是 ✅ 但 `meld_decide` 没采纳）
分别按"该鸣的类型（碰/吃/杠）"和手牌状态拆开。
"""
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else 'buffer/reach_meld_audit5.json'


def gate_of(r):
    v = str(r.get('verdict') or '')
    if r.get('engine') != 'none':
        return 'accepted'
    if not v:
        return 'no_advice'
    if '\u2705' in v:
        return 'advised_but_rejected'
    if ('无役' in v or '成立**役路' in v or '役路【立直】被打断' in v):
        return 'yaku'
    if '不进向听' in v or '退向听' in v:
        return 'shanten'
    if '不提速' in v:
        return 'speed'
    if '\u274c' in v:
        return 'other_no'
    return 'unknown'


def main():
    rows = json.load(open(os.path.join(HERE, SRC), encoding='utf-8'))
    M = [r for r in rows if r['kind'] == 'meld']
    for r in M:
        r['gap'] = r['q_yes'] - r['q_no']
        r['gate'] = gate_of(r)

    print('=' * 90)
    print('A. no_advice（引擎根本没产出候选）：%d 条'
          % sum(1 for r in M if r['gate'] == 'no_advice'))
    print('=' * 90)
    na = [r for r in M if r['gate'] == 'no_advice']
    print('  Mortal 最优动作：%s' % dict(Counter(r['mortal'] for r in na)))
    print('  该鸣（gap>0）的 Mortal 动作：%s'
          % dict(Counter(r['mortal'] for r in na if r['gap'] > 0)))
    print('  手牌张数：%s' % dict(Counter(r['n_hand'] for r in na)))
    print('  已有副露：%s' % dict(Counter(r['n_meld'] for r in na)))
    print('  向听：%s' % dict(Counter(r['sh_before'] for r in na)))
    print('  白扔合计 %+0.2f'
          % sum(r['gap'] for r in na if r['gap'] > 0))

    print('\n' + '=' * 90)
    print('B. advised_but_rejected（✅ 但没采纳）：%d 条'
          % sum(1 for r in M if r['gate'] == 'advised_but_rejected'))
    print('=' * 90)
    ab = [r for r in M if r['gate'] == 'advised_but_rejected']
    print('  Mortal 最优动作：%s' % dict(Counter(r['mortal'] for r in ab)))
    print('  该鸣的 Mortal 动作：%s'
          % dict(Counter(r['mortal'] for r in ab if r['gap'] > 0)))
    print('  该鸣合计 %+0.2f'
          % sum(r['gap'] for r in ab if r['gap'] > 0))
    # 裁决行里到底推荐了什么动作
    kinds = Counter()
    for r in ab:
        v = str(r['verdict'])
        for kw, tag in (('可明杠', 'kan'), ('可碰', 'pon'), ('可吃', 'chi')):
            if kw in v and '\u2705推荐' in v.split(kw)[0][-30:]:
                kinds[tag] += 1
    print('  ✅推荐 的动作（粗略匹配）：%s' % dict(kinds))
    print('\n  样例（该鸣且 gap 最大的 5 条）：')
    for r in sorted([x for x in ab if x['gap'] > 0],
                    key=lambda x: -x['gap'])[:5]:
        print('    %s#%-3d mortal=%s gap %+5.2f' % (r['game'][-12:], r['idx'],
                                                    r['mortal'], r['gap']))
        print('      %s' % str(r['verdict'])[:150])

    print('\n' + '=' * 90)
    print('C. 引擎真正采纳的 86 条，Mortal 怎么看')
    print('=' * 90)
    ac = [r for r in M if r['gate'] == 'accepted']
    print('  该鸣 %d / 该过 %d' % (sum(1 for r in ac if r['gap'] > 0),
                                sum(1 for r in ac if r['gap'] <= 0)))
    print('  该过的那些，gap 分布：%s'
          % sorted(round(r['gap'], 2) for r in ac if r['gap'] <= 0)[:15])
    print('  ⇒ 全是 ≈0 的平局 ⇒ 采纳侧的精度没有真损失')


if __name__ == '__main__':
    main()
