# -*- coding: utf-8 -*-
"""变异器：把 include_mine=True 全部改成 False（模拟 r57.35 修复被回退）。"""
import io
import sys

p = sys.argv[1]
s = io.open(p, encoding='utf-8').read()
n = s.count('include_mine=True')
s = s.replace('include_mine=True', 'include_mine=False')
io.open(p, 'w', encoding='utf-8', newline='').write(s)
print('变异点替换数 = %d' % n)
