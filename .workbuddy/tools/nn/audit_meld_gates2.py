# -*- coding: utf-8 -*-
"""副露闸门归因 v2：先读 `🔔 <裁决>`，再从理由行找"是哪道闸"。

★★ v1 的错★★
v1 用 `'✅' in verdict` 判断"引擎其实推荐了"，可 `_meld_verdict` 的每条
建议里**都带 ✅/⚠️/📌 的子理由行**，例如
    `🔔 ❌不推荐 可吃: 7筒 … → ✅ 吃提速：向听 1→0 … | ❌ 吃后没有**成立**役路`
整行里既有 ✅ 又有 ❌，按子串判就把"明确拒绝"错认成"推荐了却没采纳"。
正确口径：**裁决只在 `🔔` 后面那三个字**（✅推荐 / ⚠️谨慎 / ❌不推荐），
理由行只用来回答"被哪道闸拦下"。

用法：python audit_meld_gates.py [json]
"""
import json
import os
import sys
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else 'buffer/reach_meld_audit6.json'


def verdict_word(v):
    head = str(v or '')[:48]
    if '\u274c不推荐' in head:
        return 'no'
    if '\u2705推荐' in head:
        return 'yes'
    if '\u26a0\ufe0f谨慎' in head:
        return 'warn'
    return '?'


def gate_of(r):
    if r.get('engine') != 'none':
        return 'accepted'
    v = str(r.get('verdict') or '')
    if not v:
        return 'no_advice'          # `_analyze_meld_opportunities` 返回空
    w = verdict_word(v)
    if w == '?':
        return 'unparsed'
    why = v[48:]                    # 理由区
    if ('成立**役路' in why or '没有**成立' in why or '副露后无役' in why
            or '役路【立直】被打断' in why or '没有成立役' in why):
        return 'yaku'
    if '向听变差' in why or '不进向听' in why or '向听变差' in v:
        return 'shanten'
    if '不提速' in why or '速度上不吃亏' in why or '提速 0' in why:
        return 'speed'
    if '七对子' in why:
        return 'chiitoi'
    if '终盘' in why:
        return 'endgame'
    if '立直' in why and ('门清' in why or '好型听' in why):
        return 'menzen'
    return 'other_' + w


def main():
    rows = json.load(open(os.path.join(HERE, SRC), encoding='utf-8'))
    M = [r for r in rows if r['kind'] == 'meld']
    for r in M:
        r['gap'] = r['q_yes'] - r['q_no']
        r['gate'] = gate_of(r)
        r['vw'] = verdict_word(r.get('verdict'))

    print('=' * 94)
    print('副露闸门归因 v2（%s，%d 条）' % (SRC, len(M)))
    print('=' * 94)
    print('  裁决分布：%s' % dict(Counter(r['vw'] for r in M)))
    print('  引擎采纳 %d 条' % sum(1 for r in M if r['gate'] == 'accepted'))

    print('\n  %-18s %5s %7s %7s %8s %10s'
          % ('闸门', 'n', '该鸣', '该过', '该鸣占比', '白扔(该鸣未鸣)'))
    by = defaultdict(list)
    for r in M:
        by[r['gate']].append(r)
    for g in sorted(by, key=lambda k: -len(by[k])):
        sub = by[g]
        n_mor = sum(1 for r in sub if r['gap'] > 0)
        thrown = sum(r['gap'] for r in sub if r['gap'] > 0
                     and r['engine'] == 'none')
        print('  %-18s %5d %7d %7d %7.1f%% %10.2f'
              % (g, len(sub), n_mor, len(sub) - n_mor,
                 100 * n_mor / max(len(sub), 1), thrown))

    print('\n  ★每道闸"放开"的收益 / 风险（只算被它拦下的）★')
    print('  %-18s %5s %10s %10s %10s' % ('闸门', 'n', '放开可赚', '放开会亏',
                                           '净值'))
    for g in sorted(by, key=lambda k: -len(by[k])):
        if g == 'accepted':
            continue
        sub = [r for r in by[g] if r['engine'] == 'none']
        gain = sum(r['gap'] for r in sub if r['gap'] > 0)
        risk = sum(-r['gap'] for r in sub if r['gap'] < 0)
        print('  %-18s %5d %10.2f %10.2f %+10.2f'
              % (g, len(sub), gain, risk, gain - risk))

    print('\n  按向听数：')
    print('  %-6s %5s %8s %9s %9s' % ('向听', 'n', '该鸣率', '引擎鸣率',
                                       '白扔'))
    for s in sorted(set(r['sh_before'] for r in M
                        if r.get('sh_before') is not None)):
        sub = [r for r in M if r['sh_before'] == s]
        print('  %-6d %5d %7.1f%% %8.1f%% %9.2f'
              % (s, len(sub), 100 * np.mean([r['gap'] > 0 for r in sub]),
                 100 * np.mean([r['engine'] != 'none' for r in sub]),
                 sum(r['gap'] for r in sub if r['gap'] > 0
                     and r['engine'] == 'none')))

    print('\n  被"役种闸"拦下、gap>2 的样例：')
    ys = sorted([r for r in M if r['gate'] == 'yaku' and r['gap'] > 2],
                key=lambda r: -r['gap'])[:5]
    for r in ys:
        print('    %s#%-3d gap %+5.2f  %s' % (r['game'][-12:], r['idx'],
                                              r['gap'],
                                              str(r.get('verdict'))[:110]))


if __name__ == '__main__':
    main()
