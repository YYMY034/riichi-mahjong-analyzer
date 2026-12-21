# -*- coding: utf-8 -*-
"""【r57.34 诊断】打点通道统计 —— 回答"为什么胡不出大番"。

数据来源：offline_discard_probe.py --out 产出的 JSON（已加 big_yaku / best_big 等字段）。

核心量 `big_gap` = 全体候选最高 big_yaku − Top1 的 big_yaku：
    > 0 就意味着「**存在一个打点更高的选择，引擎没选它**」。
这是把"权重太小"这个猜测变成可证伪数字的唯一办法。
"""
import io
import json
import sys
from collections import Counter

PATH = sys.argv[1] if len(sys.argv) > 1 else '.workbuddy/tmp/probe_big40.json'
d = json.load(io.open(PATH, encoding='utf-8'))
recs = []
for g, rs in d.items():
    for r in rs:
        if not r.get('empty'):
            recs.append((g, r))
N = len(recs)
print('决策点 %d（来自 %d 局）' % (N, len(d)))

BINS = [(-1, 0.01, '=0'), (0.01, 1.0, '0~1'), (1.0, 2.5, '1~2.5'),
        (2.5, 4.0, '2.5~4'), (4.0, 7.0, '4~7'), (7.0, 99, '7+')]


def dist(key):
    c = Counter()
    none = 0
    for _g, r in recs:
        v = r.get(key)
        if v is None:
            none += 1
            continue
        for lo, hi, name in BINS:
            if lo <= v < hi:
                c[name] += 1
                break
        else:
            c['>max'] += 1
    return c, none


for label, key in [('Top1 结算的 big_yaku', 'top1_big'),
                   ('全体候选最高 big_yaku', 'best_big')]:
    c, none = dist(key)
    print('\n--- %s' % label)
    for lo, hi, name in BINS:
        n = c[name]
        print('  %-8s %5d  %5.1f%%' % (name, n, 100.0 * n / max(1, N)))
    if none:
        print('  None     %5d' % none)

# ---- 关键：引擎有没有放弃过更高的打点 ----
print('\n' + '=' * 70)
print(' 引擎是否放弃了更高的打点（big_gap > 0 的决策点）')
print('=' * 70)
gaps = [r.get('big_gap') or 0 for _g, r in recs]
pos = [x for x in gaps if x > 0.01]
print('  big_gap = 0   : %4d  (%.1f%%)' % (N - len(pos), 100.0 * (N - len(pos)) / N))
print('  big_gap > 0   : %4d  (%.1f%%)' % (len(pos), 100.0 * len(pos) / N))
if pos:
    pos.sort(reverse=True)
    print('  gap 均值 %.2f / 中位 %.2f / 最大 %.2f'
          % (sum(pos) / len(pos), pos[len(pos) // 2], pos[0]))
    for th in (1.0, 2.0, 3.0, 5.0):
        k = sum(1 for x in pos if x >= th)
        print('    gap >= %.0f : %4d 次 (%.1f%%)' % (th, k, 100.0 * k / N))

hans = [r.get('han_gap') or 0 for _g, r in recs]
ph = [x for x in hans if x > 0.01]
print('\n  han_gap > 0（番数潜力被放弃）: %d (%.1f%%)'
      % (len(ph), 100.0 * len(ph) / N))
if ph:
    ph.sort(reverse=True)
    print('  均值 %.2f / 最大 %.2f' % (sum(ph) / len(ph), ph[0]))

# ---- 路线统计：哪些大番路线真的在候选里出现过 ----
print('\n' + '=' * 70)
print(' Top1 携带的大番路线（routes）出现次数')
print('=' * 70)
rc = Counter()
for _g, r in recs:
    for x in (r.get('top1_routes') or []):
        rc[x] += 1
if rc:
    for k, v in rc.most_common():
        print('  %-14s %4d  (%.1f%%)' % (k, v, 100.0 * v / N))
else:
    print('  （无）')

# ---- 最能说明问题的样本：gap 最大的 8 手 ----
print('\n' + '=' * 70)
print(' big_gap 最大的 8 手（引擎为了别的东西放掉了多少打点）')
print('=' * 70)
top = sorted(recs, key=lambda x: -(x[1].get('big_gap') or 0))[:8]
for g, r in top:
    print(' %s 巡%s 手牌=%s' % (g, r.get('junme'), r.get('hand')))
    print('   选了 %s (big=%.1f han=%.2f 分数=%.1f dSh=%s) | 打点最高的是 %s (big=%.1f)'
          % (r.get('my_top1'), r.get('top1_big') or 0, r.get('top1_han') or 0,
             r.get('my_score_top1') or 0, r.get('shanten_change'),
             r.get('best_big_pai'), r.get('best_big') or 0))
    print('   路线: %s' % (r.get('top1_routes') or []))
