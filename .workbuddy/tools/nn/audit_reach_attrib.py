# -*- coding: utf-8 -*-
"""立直裁决的**正确归因**：按方括号里的裁决分，不按理由行分。

★★ 上一版错在哪★★
`rule_of()` 按理由行的关键词归因（`'危险度' in v`），但 `_evaluate_riichi`
里 ⑥.5 的危险度提示是**无条件追加**的（r56.87 之后"只告知、不拦截"），
所以一条 `[✅推荐立直]` 也可能带危险度理由行 ⇒ 被误记成 "danger" 档。
反过来 `[⚠️先做一手]` 的真因是 `_riichi_craft_window()`（无役但有条
更好出路），危险度只是同一行里的附带提示。

正确的做法：**裁决看方括号，归因看方括号 + 理由关键词的组合**。
"""
import json
import os
import re
import sys
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else 'buffer/reach_meld_audit.json'


def split_verdict(v):
    """→ (方括号里的裁决, 方括号之后的理由全文)。"""
    v = str(v or '')
    i = v.find('立直判断')
    if i < 0:
        return '', ''
    j = v.find('[', i)
    k = v.find(']', j) if j >= 0 else -1
    if j < 0 or k <= j:
        return '', v[i:]
    return v[j + 1:k], v[k + 1:]


def tag_of(core, why):
    """裁决 + 理由 ⇒ 规则名。core 是方括号里的原文。"""
    if not core:
        return 'empty'
    if '已立直' in core:
        return 'already'
    if '未听牌' in core or '不能立直' in core or '已和牌' in core:
        return 'state'
    if '\u2705' in core:                       # ✅
        if '【听牌护栏】' in why:
            return 'guard'                     # ⚠️ 被护栏强推成 ✅
        if '【无役】' in why:
            return 'noyaku_reach'              # 无役 ⇒ 立直是唯一活路
        if '已有役' in why or '和牌张' in why:
            return 'yaku_good'
        return 'yes_other'
    if '\u26a0\ufe0f' in core:                 # ⚠️
        if '振听' in core or '振听' in why:
            return 'furiten'
        if '先做一手' in core or '更好出路' in why:
            return 'craft'                     # 无役 + 有条更好出路
        if '愚形' in core or '愚形' in why:
            return 'bad_shape'
        if '终盘' in core or '巡目' in core:
            return 'endgame'
        if '大番' in core:
            return 'big_hand'
        return 'maybe_other'
    return 'no'


def main():
    rows = json.load(open(os.path.join(HERE, SRC), encoding='utf-8'))
    R = [r for r in rows if r['kind'] == 'reach']
    for r in R:
        r['core'], r['why'] = split_verdict(r['verdict'])
        r['tag'] = tag_of(r['core'], r['why'])
        r['gap'] = r['q_yes'] - r['q_no']
        r['oracle'] = max(r['q_yes'], r['q_no'])

    print('=' * 96)
    print('立直裁决归因（%s，%d 条）' % (SRC, len(R)))
    print('=' * 96)
    print('  方括号原文分布：')
    for k, n in Counter(r['core'] for r in R).most_common():
        print('    %-28s %4d' % (repr(k) if not k else k, n))

    ok = [r for r in R if r['core']]
    print('\n  归因 × 该不该立（可解析 %d 条）：' % len(ok))
    print('    %-14s %4s %7s %9s %10s %10s %9s'
          % ('规则', 'n', '该立率', 'q差均值', '若照做可赚', '若照做会亏',
             '照做净值'))
    by = defaultdict(list)
    for r in ok:
        by[r['tag']].append(r)
    for g in sorted(by, key=lambda k: -len(by[k])):
        sub = by[g]
        gaps = np.array([r['gap'] for r in sub])
        # "照做" = 按这个裁决的字面意思执行（✅→立直, ⚠️→不立直）
        do = g in ('yaku_good', 'noyaku_reach', 'guard', 'yes_other')
        gain = sum(r['gap'] for r in sub) if do else -sum(r['gap']
                                                          for r in sub)
        print('    %-14s %4d %6.0f%% %+9.3f %10.2f %10.2f %+9.2f'
              % (g, len(sub), 100 * np.mean(gaps > 0), gaps.mean(),
                 gain, 0.0, gain))
    print('    （"照做净值"= 按裁决字面执行相对 Mortal 最优的收益；'
          '正数=这条规则在赚钱）')

    print('\n  ★按"字面执行"算每条规则的真实盈亏★')
    print('    %-14s %4s %9s %9s %9s   %s'
          % ('规则', 'n', '该立', '该过', '净值', '结论'))
    for g in sorted(by, key=lambda k: -len(by[k])):
        sub = by[g]
        should = sum(1 for r in sub if r['gap'] > 0)
        if g in ('yaku_good', 'noyaku_reach', 'guard', 'yes_other'):
            # ✅ ⇒ 立直。赚 = 该立的那些 gap；亏 = 该过的那些 -gap
            gain = sum(r['gap'] for r in sub if r['gap'] > 0)
            risk = sum(-r['gap'] for r in sub if r['gap'] < 0)
        else:
            # ⚠️ ⇒ 不立直。赚 = 该过的那些 -gap；亏 = 该立的那些 gap
            gain = sum(-r['gap'] for r in sub if r['gap'] < 0)
            risk = sum(r['gap'] for r in sub if r['gap'] > 0)
        net = gain - risk
        verdict = '✅ 该保留' if net > 0 else '❌ 在赔钱'
        print('    %-14s %4d %9d %9d %+9.2f   %s'
              % (g, len(sub), should, len(sub) - should, net, verdict))

    print('\n  危险度提示**本身**的影响（r56.87 之后只告知不拦截）：')
    has_d = [r for r in ok if '危险度' in r['why'] or '排第 1 位' in r['why']]
    no_d = [r for r in ok if r not in has_d]
    for tag, sub in (('带危险度提示', has_d), ('不带', no_d)):
        gaps = np.array([r['gap'] for r in sub])
        print('    %-14s n=%3d  ✅占比 %5.1f%%  q差均值 %+6.3f  该立率 %.0f%%'
              % (tag, len(sub),
                 100 * np.mean(['\u2705' in r['core'] for r in sub]),
                 gaps.mean(), 100 * np.mean(gaps > 0)))
    print('    ⇒ 若两者✅占比接近，说明危险度**确实没在拦裁决**，'
          '上一版"危险度闸门赔 74.4"是归因错误的假结论。')

    print('\n  空裁决 %d 条的成因：' % sum(1 for r in R if not r['core']))
    e = [r for r in R if not r['core']]
    if e:
        print('    手牌张数：%s' % dict(Counter(r.get('n_hand') for r in e)))
        exc = [r for r in e if r.get('exc')]
        print('    带 EXC 的：%d 条 %s'
              % (len(exc), (exc[0].get('exc') or '')[:90] if exc else ''))
        print('    best 字段：%s'
              % dict(Counter(bool(r.get('best')) for r in e)))
        print('    按牌谱：%s' % Counter(r['game'] for r in e).most_common(5))


if __name__ == '__main__':
    main()
