# -*- coding: utf-8 -*-
"""诊断：大番豁免里「路线无」的那 25 次，到底是真大牌还是梯度分凑数。

动机
----
11-03 日志 119 次「大番豁免」里，25 次写着「路线无」却报 6.8~7.5 分：

    大番豁免：打点潜力 7.5（路线无/番面立直）⇒ 不自动弃和，继续做牌

`_def_pot = max(_evaluate_big_yaku_strength(...), _estimate_han_potential(...))`
`_evaluate_big_yaku_strength` 返回的 score 里含**梯度分**（混一色杂牌越少越高、
三色差一色 3.0、一气差一段 3.0），而这些梯度分**故意不进 routes**
（r56.81/r56.82：进 routes 会让"打掉役源"不掉分）。于是出现
「score 高、routes 空」的组合。

后果：`DEFENSE_BIG_HAN_POT = 6.5` 只看 score、不看 routes ⇒ 一手
**没有任何成形大番路线**的牌也能拿到"大番豁免"，于是不弃和。
今天 119 次豁免里 21% 属于这一档，而"被自摸 38%"正是当天最大失分项。

本脚本只统计，不改任何东西。
用法：python diag_big_han_route_less.py
"""
import io
import os
import re
import sys
from collections import Counter

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
LOGS = os.path.join(ROOT, 'logs')

PAT = re.compile(r'大番豁免：打点潜力\s*([\d.]+)（路线([^/）]*)')

rows = []
for day in ('20261030', '20261031', '20261101', '20261102', '20261103'):
    p = os.path.join(LOGS, 'auto_debug_%s.log' % day)
    if not os.path.exists(p):
        continue
    txt = io.open(p, encoding='utf-8', errors='ignore').read()
    for m in PAT.finditer(txt):
        pot = float(m.group(1))
        route = m.group(2).strip()
        rows.append((day, pot, route))

print('=' * 74)
print(' 大番豁免的「分数 vs 路线」分布（%d 次）' % len(rows))
print('=' * 74)
c = Counter('无路线' if r[2] in ('无', '') else '有路线' for r in rows)
for k, v in c.items():
    print('  %-8s %4d  %5.1f%%' % (k, v, 100 * v / len(rows)))
print()

nor = [r for r in rows if r[2] in ('无', '')]
print('★ 「路线无」的 %d 次，分数分布：' % len(nor))
buckets = Counter()
for _, pot, _ in nor:
    buckets['6.5~6.9' if pot < 7.0 else
            '7.0~7.9' if pot < 8.0 else
            '8.0~9.9' if pot < 10.0 else '10.0+'] += 1
for k in ('6.5~6.9', '7.0~7.9', '8.0~9.9', '10.0+'):
    if buckets[k]:
        print('  %-10s %3d' % (k, buckets[k]))
print()
print('★ 有路线的 %d 次，路线构成 Top8：' % (len(rows) - len(nor)))
for k, v in Counter(r[2] for r in rows if r[2] not in ('无', '')).most_common(8):
    print('  %-24s %3d' % (k, v))
print()
print('★ 门槛敏感性（DEFENSE_BIG_HAN_POT 若只看"有路线"的豁免次数）：')
for thr in (6.5, 7.0, 7.5, 8.0):
    a = sum(1 for r in rows if r[1] >= thr)
    b = sum(1 for r in rows if r[1] >= thr and r[2] not in ('无', ''))
    print('  >=%.1f  全部 %3d 次 / 其中有路线 %3d 次（%d 次是梯度分）'
          % (thr, a, b, a - b))
print()
print('按天：')
for day in sorted(set(r[0] for r in rows)):
    sub = [r for r in rows if r[0] == day]
    n0 = sum(1 for r in sub if r[2] in ('无', ''))
    print('  %s  豁免 %3d 次，路线无 %2d 次 (%.0f%%)'
          % (day, len(sub), n0, 100 * n0 / len(sub) if sub else 0))
print()
print('只读诊断，不改任何东西。')
