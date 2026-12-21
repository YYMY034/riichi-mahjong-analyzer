# -*- coding: utf-8 -*-
"""立直**规则策略**的代价对比：不训头，先算清哪条规则该改。

★★ 为什么不直接训二分类头★★
116 个立直决策点（可解析 91 个）按每参数 10~20 事件算，最多撑 4~8 个参数。
更要紧的是：**引擎从来没判过 "不立直"** —— 可解析的 91 条里
✅ 78 / ⚠️ 13 / ❌ 0。所以这不是"分类边界偏了"，而是
"**根本不存在拒绝立直的分支**"。训一个 4 参数 logistic 去拟合
"Mortal 的 q 差"，在 91 个点上几乎必然是过拟合；
而把现有规则的**每条分支**拿出来算代价，能直接指到要改的那一行。

★★ 三种损失口径 ★★
`q_yes` / `q_no` 来自 Mortal 的 review，量级远大于打牌决策（均值 2~3，
单点可到 ±20），所以这里只看 Q，不折算成"局数"。

用法：python audit_reach_policy.py
"""
import json
import os
import re

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'buffer/reach_meld_audit.json')


def parse_reach_verdict(v):
    v = str(v or '')
    i = v.find('立直判断')
    if i < 0:
        return 'empty'
    j = v.find('[', i)
    k = v.find(']', j) if j >= 0 else -1
    core = v[j + 1:k] if (j >= 0 and k > j) else v[i:]
    if '\u2705' in core:
        return 'yes'
    if '\u26a0\ufe0f' in core:
        return 'maybe'
    return 'no'


def rule_of(v):
    """从裁决原文反推**是哪条规则给出的这个裁决**。

    只做子串匹配，不做 NLP —— 这些短语是 `_evaluate_riichi` 里写死的，
    改文案时这里会静默失配，所以下面统计里专门有一列 `unknown` 兜底。
    """
    v = str(v or '')
    if not v:
        return 'empty'
    if '【听牌护栏】' in v:
        return 'guard'          # ⚠️ 被护栏强推成 ✅
    if '【无役】' in v:
        if '先做一手' in v:
            return 'noyaku_route'   # ⚠️ 无役但有条更好的出路
        return 'noyaku_reach'       # ✅ 无役 ⇒ 立直是唯一活路
    if '危险度' in v or '排第 1 位' in v:
        return 'danger'         # ⚠️ 宣言牌危险
    if '已有役' in v:
        return 'yaku_good'      # ✅ 有役 + 好形
    if '和牌张' in v:
        return 'good_wait'      # ✅ 有役/好形听牌
    return 'unknown'


def n_wait_of(v):
    m = re.search(r'和牌张\s*(\d+)\s*枚', str(v or ''))
    return int(m.group(1)) if m else None


def danger_of(v):
    m = re.search(r'危险度\s*(\d+)\s*/\s*10', str(v or ''))
    if m:
        return int(m.group(1))
    if '排第 1 位' in str(v or ''):
        return 8               # 文本没给数值，按"很高"折算
    return None


def load():
    rows = json.load(open(SRC, encoding='utf-8'))
    R = [r for r in rows if r['kind'] == 'reach']
    for r in R:
        r['eng'] = parse_reach_verdict(r['verdict'])
        r['rule'] = rule_of(r['verdict'])
        r['nw'] = n_wait_of(r['verdict'])
        r['dg'] = danger_of(r['verdict'])
        r['gap'] = r['q_yes'] - r['q_no']          # >0 ⇒ 该立直
        r['oracle'] = max(r['q_yes'], r['q_no'])
    return R


def cost(R, decide, tag, quiet=False):
    """decide(r) -> True(立直) / False(过)。返回 (总损失, 平均, 错判数)。"""
    tot, n_bad = 0.0, 0
    for r in R:
        got = r['q_yes'] if decide(r) else r['q_no']
        d = r['oracle'] - got
        tot += d
        if d > 1e-9:
            n_bad += 1
    avg = tot / max(len(R), 1)
    if not quiet:
        print('  %-30s 总损失 %7.1f  平均 %+6.3f  错判 %3d/%d'
              % (tag, tot, avg, n_bad, len(R)))
    return tot, avg, n_bad


def main():
    R_all = load()
    R = [r for r in R_all if r['eng'] != 'empty']
    emp = [r for r in R_all if r['eng'] == 'empty']

    print('=' * 92)
    print('第 0 步：规则归属（可解析 %d 条；空裁决 %d 条另算）'
          % (len(R), len(emp)))
    print('=' * 92)
    from collections import Counter, defaultdict
    by = defaultdict(list)
    for r in R:
        by[r['rule']].append(r)
    print('  %-16s %4s %6s %8s %9s %9s %9s'
          % ('规则', 'n', '裁决', 'q差均值', '总可赚(>)', '总可亏(<)', '净'))
    for k in ('good_wait', 'yaku_good', 'noyaku_reach', 'guard',
              'danger', 'noyaku_route', 'unknown'):
        g = by.get(k)
        if not g:
            continue
        gaps = np.array([r['gap'] for r in g])
        gain = gaps[gaps > 0].sum()
        loss = gaps[gaps < 0].sum()
        print('  %-16s %4d %6s %+8.3f %+9.1f %+9.1f %+9.1f'
              % (k, len(g), '/'.join(sorted(set(r['eng'] for r in g))),
                 gaps.mean(), gain, loss, gain + loss))

    print()
    print('=' * 92)
    print('第 1 步：现有规则 vs 几种"改一行"的策略（91 条可解析）')
    print('=' * 92)
    res = {}
    res['P0 现状（✅/⚠️ 都算立）'] = cost(
        R, lambda r: r['eng'] in ('yes', 'maybe'), 'P0 现状 ✅+⚠️→立直')
    res['P1 ⚠️ 改为不立'] = cost(
        R, lambda r: r['eng'] == 'yes', 'P1 只有 ✅→立直')
    res['P2 砍护栏'] = cost(
        R, lambda r: r['eng'] == 'yes' and r['rule'] != 'guard',
        'P2 ✅→立直，但护栏强推的不算')
    res['P3 砍护栏+⚠️当立'] = cost(
        R, lambda r: (r['eng'] == 'yes' and r['rule'] != 'guard')
        or (r['eng'] == 'maybe'), 'P3 护栏不算，其余⚠️算立')
    res['P4 全立'] = cost(R, lambda r: True, 'P4 全立直（引擎当前无"否"分支）')
    res['P5 全不立'] = cost(R, lambda r: False, 'P5 全不立（裸基线）')
    res['P6 神谕'] = cost(R, lambda r: r['gap'] > 0, 'P6 神谕（上界，不可达）')

    print()
    print('=' * 92)
    print('第 2 步：只靠「和牌张枚数」能不能替代规则')
    print('=' * 92)
    have = [r for r in R if r['nw'] is not None]
    print('  能从裁决原文里抠出枚数的：%d/%d 条' % (len(have), len(R)))
    print('  %-10s %4s %8s %8s' % ('枚数阈值', 'n', '该立比例', '策略总损失'))
    for t in (1, 2, 3, 4, 5, 6):
        g = [r for r in have if r['nw'] >= t]
        if len(g) < 5:
            continue
        c = sum(r['oracle'] - (r['q_yes'] if r['nw'] >= t else r['q_no'])
                for r in have)
        print('  >=%-8d %4d %8.0f%% %8.1f'
              % (t, len(g), 100 * np.mean([r['gap'] > 0 for r in g]), c))
    print('  （在 %d 条上算，不可与上面 91 条直接比）' % len(have))

    print()
    print('=' * 92)
    print('第 3 步：危险度闸门值不值')
    print('=' * 92)
    dg = [r for r in R if r['dg'] is not None]
    print('  有危险度的 %d 条（全是 ⚠️）：' % len(dg))
    for d in sorted(set(r['dg'] for r in dg)):
        g = [r for r in dg if r['dg'] == d]
        gaps = np.array([r['gap'] for r in g])
        print('    危险度 %2d/10  n=%2d  q差均值 %+7.3f  该立 %d 条'
              % (d, len(g), gaps.mean(), int((gaps > 0).sum())))
    if dg:
        gaps = np.array([r['gap'] for r in dg])
        print('  合计：该立 %d 条（若一律按⚠️不立，白扔 %+0.1f）；'
              '该过 %d 条（省下 %+0.1f）'
              % (int((gaps > 0).sum()), gaps[gaps > 0].sum(),
                 int((gaps < 0).sum()), -gaps[gaps < 0].sum()))
        print('  ⇒ 净 %+0.1f（正数 = 闸门整体在赔钱）'
              % (gaps[gaps < 0].sum() * -1 + gaps[gaps > 0].sum() * -1))

    print()
    print('=' * 92)
    print('第 4 步：分半区复核 P2 / P3（防止在 91 条上过拟合）')
    print('=' * 92)
    games = sorted(set(r['game'] for r in R))
    half = set(games[::2])
    for name, sub in (('奇偶半区 A', [r for r in R if r['game'] in half]),
                      ('奇偶半区 B', [r for r in R if r['game'] not in half])):
        print('  %s（%d 条）' % (name, len(sub)))
        cost(sub, lambda r: r['eng'] in ('yes', 'maybe'), '    P0 现状')
        cost(sub, lambda r: r['eng'] == 'yes', '    P1 只有 ✅')
        cost(sub, lambda r: r['eng'] == 'yes' and r['rule'] != 'guard',
             '    P2 砍护栏')
        cost(sub, lambda r: (r['eng'] == 'yes' and r['rule'] != 'guard')
             or r['eng'] == 'maybe', '    P3 砍护栏+⚠️当立')

    print()
    print('=' * 92)
    print('第 5 步：空裁决 %d 条的代价（若一律按"不立"处理）' % len(emp))
    print('=' * 92)
    if emp:
        tot = sum(max(r['q_yes'], r['q_no']) - r['q_no'] for r in emp)
        n_bad = sum(1 for r in emp if r['q_yes'] > r['q_no'])
        print('  漏掉的立直机会 %d 条，代价 %+0.1f'
              % (n_bad, sum(r['gap'] for r in emp if r['gap'] > 0)))
        print('  多亏的（本该过而按过处理，无损失）')
        print('  合计损失 %+0.1f ⇒ 占全部 %+0.1f 的 %.0f%%'
              % (tot, sum(max(r['q_yes'], r['q_no']) - r['q_no']
                          for r in R_all),
                 100 * tot / max(sum(max(r['q_yes'], r['q_no']) - r['q_no']
                                     for r in R_all), 1e-9)))
        print('  ⇒ 空裁决不是"引擎保守"，是**引擎这一手没输出判断**，')
        print('    按不立处理会静默丢掉这些立直机会。')


if __name__ == '__main__':
    main()
