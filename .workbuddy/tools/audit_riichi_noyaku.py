# -*- coding: utf-8 -*-
"""审计：立直裁决 × 有无役 的交叉表（只用实盘日志，不靠 ako/Mortal）

动机
----
r57.38 体检发现立直率 27%（服务器给 73 次权限、实际立 20 次），
是番数 2.78 vs 别家 3.97 的直接来源。r57.56 又查出 `_pot >= 6.5`
（`_evaluate_big_yaku_strength` 的 0~12 连续值）会拦下"大番路线"。

本次要回答的**唯一问题**：
  「门清听牌【无役】」这一档 —— 立直是它荣和的**唯一**通路
  （不立直 ⇒ 荣和不成立，只剩门清自摸 1 番）——
  到底有多少次被 ⚠️ 拦下？

如果 ⚠️ 大量落在无役手上，那 r57.56 的"大番路线拦立直"就是在
**精准打击最需要立直的那批牌**。

输出
----
1. verdict × (无役 / 有役) 交叉表
2. ⚠️ 且无役 的理由分桶（断幺 / 大番路线 / 振听 / 愚形 / 宣言牌危险 / 其他）
3. 连写去重（连续相同文本 = 同一巡重复刷新，只算一次）
"""
import glob
import os
import re
import sys
from collections import Counter, OrderedDict

WORKDIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS = sorted(glob.glob(os.path.join(WORKDIR, 'logs', 'auto_debug_*.log')))

RE_LINE = re.compile(r'^\[(\d\d:\d\d:\d\d)\.\d+\]\s+\[AUTO\]\s+🎲\s*立直判断\s*\[([^\]]*)\]\s*(.*)$')

# 理由分桶（按优先级匹配，第一条命中即归类）
BUCKETS = OrderedDict([
    ('大番路线(三色/混全/一气/混一/清一/一杯/ ...)', ['三色', '混全', '一气', '混一', '清一', '一杯口', 'route']),
    ('断幺九一步之遥', ['断幺']),
    ('振听', ['振听']),
    ('愚形/待牌差', ['愚形', '嵌张', '边张', '单骑', '字牌单']),
    ('宣言牌危险度', ['危险度']),
    ('无役但可改良', ['改良', '一步之遥']),
])


def bucket(text):
    for name, keys in BUCKETS.items():
        for k in keys:
            if k in text:
                return name
    return '其他'


def main():
    if not LOGS:
        print('NO LOGS')
        return 1

    rows = []          # (file, time, verdict, text)
    for fp in LOGS:
        day = os.path.basename(fp)
        with open(fp, 'r', encoding='utf-8', errors='replace') as fh:
            for ln in fh:
                m = RE_LINE.match(ln.rstrip('\n'))
                if m:
                    rows.append((day, m.group(1), m.group(2).strip(), m.group(3).strip()))

    print('=' * 74)
    print('立直裁决 × 有无役 交叉审计   日志 %d 个 / 原始判定行 %d' % (len(LOGS), len(rows)))
    print('=' * 74)

    # ---- 去重：连续相同 verdict+text 视为同一巡的重复刷新 ----
    dedup = []
    prev = None
    for r in rows:
        key = (r[0], r[2], r[3])
        if key == prev:
            continue
        prev = key
        dedup.append(r)

    print('\n① 去重：%d → %d（连续相同文本 = 同一巡重复刷新）' % (len(rows), len(dedup)))

    # ---- 交叉表 ----
    cross = Counter()
    for day, tm, verdict, text in dedup:
        no_yaku = ('【无役】' in text) or ('无役' in text and '有役' not in text)
        # 归一化 verdict
        if verdict.startswith('✅'):
            v = '✅推荐'
        elif verdict.startswith('⚠️'):
            v = '⚠️拦下'
        elif verdict.startswith('❌'):
            v = '❌否决'
        else:
            v = verdict[:6]
        cross[(v, '无役' if no_yaku else '有役')] += 1

    print('\n② 交叉表（列 = 该手有没有役）')
    print('   %-10s %-8s %-8s %s' % ('verdict', '无役', '有役', '合计'))
    for v in ('✅推荐', '⚠️拦下', '❌否决'):
        a = cross[(v, '无役')]
        b = cross[(v, '有役')]
        if a or b:
            print('   %-10s %-8d %-8d %d' % (v, a, b, a + b))

    tot_noyaku = sum(cross[(v, '无役')] for v in ('✅推荐', '⚠️拦下', '❌否决'))
    block_noyaku = cross[('⚠️拦下', '无役')]
    print('\n   ★ 无役听牌共 %d 次，其中被拦 %d 次 = %.1f%%'
          % (tot_noyaku, block_noyaku, 100.0 * block_noyaku / max(1, tot_noyaku)))

    # ---- 被拦的理由分桶（按有无役分组）----
    print('\n③ ⚠️拦下 的理由分桶')
    for grp in ('无役', '有役'):
        sub = [r for r in dedup
               if r[2].startswith('⚠️')
               and ((('【无役】' in r[3]) or ('无役' in r[3] and '有役' not in r[3])) == (grp == '无役'))]
        if not sub:
            continue
        c = Counter(bucket(r[3]) for r in sub)
        print('   [%s] n=%d' % (grp, len(sub)))
        for name, n in c.most_common():
            print('      %-42s %3d  (%.0f%%)' % (name, n, 100.0 * n / len(sub)))

    # ---- 逐条明细（无役且被拦）----
    print('\n④ 明细：无役听牌被拦（这些牌的荣和通路 = 0）')
    n = 0
    for day, tm, verdict, text in dedup:
        no_yaku = ('【无役】' in text) or ('无役' in text and '有役' not in text)
        if no_yaku and verdict.startswith('⚠️'):
            n += 1
            print('   %s %s  %s' % (day[11:19], tm, text[:96]))
    if n == 0:
        print('   （无）')

    print('\n' + '=' * 74)
    return 0


if __name__ == '__main__':
    sys.exit(main())
