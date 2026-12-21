# -*- coding: utf-8 -*-
"""抽取 auto_debug 日志里"保向听重分区抬回 Top1"的事件及其上下文。"""
import collections
import io
import sys

path = sys.argv[1] if len(sys.argv) > 1 else 'logs/auto_debug_20261021.log'
CTX = int(sys.argv[2]) if len(sys.argv) > 2 else 3
L = io.open(path, encoding='utf-8', errors='replace').read().splitlines()

hit = []
for i, l in enumerate(L):
    if '保向听组全是危险牌' in l and '维持向听优先' in l:
        s = l.split('保向听组全是危险牌', 1)[1]
        for cut in ('（', '⇒', '但'):
            s = s.split(cut, 1)[0]
        hit.append((i, s))

print('抬回事件总数 %d' % len(hit))
c = collections.Counter(s for _, s in hit)
for k, v in c.most_common(10):
    print('   %-16s ×%d' % (k, v))

print('--- 前 3 件上下文 ---')
for i, s in hit[:3]:
    for j in range(max(0, i - CTX), min(len(L), i + CTX + 1)):
        mark = '>>' if j == i else '  '
        print('%s %s' % (mark, L[j][:160]))
    print('   ......')