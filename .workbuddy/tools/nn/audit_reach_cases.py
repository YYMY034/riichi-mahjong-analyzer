# -*- coding: utf-8 -*-
"""看 15 个「Mortal 说别立、引擎说✅」的具体行，找失效模式。"""
import collections
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROWS = json.load(open(os.path.join(HERE, 'buffer/reach_meld_audit.json'),
                      encoding='utf-8'))


def pr(v):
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


R = [r for r in ROWS if r['kind'] == 'reach']
for r in R:
    r['eng'] = pr(r['verdict'])

print('=' * 90)
print('A. 误立直（Mortal no / 引擎 yes）15 条 —— 按损失排序')
print('=' * 90)
bad = [r for r in R if r['mortal'] == 'no' and r['eng'] == 'yes']
for r in sorted(bad, key=lambda x: (x['q_yes'] - x['q_no'])):
    print('  %s#%-3d  q立 %+7.2f  q打 %+7.2f  差 %+7.2f'
          % (r['game'][-14:], r['idx'], r['q_yes'], r['q_no'],
             r['q_yes'] - r['q_no']))
    print('      %s' % r['verdict'].replace('\n', ' | ')[:150])

print()
print('=' * 90)
print('B. maybe 但该立（Mortal yes / 引擎 ⚠️）6 条 —— 引擎过度谨慎')
print('=' * 90)
mb = [r for r in R if r['mortal'] == 'yes' and r['eng'] == 'maybe']
for r in sorted(mb, key=lambda x: -(x['q_yes'] - x['q_no'])):
    print('  %s#%-3d  q立 %+7.2f  q打 %+7.2f  差 %+7.2f'
          % (r['game'][-14:], r['idx'], r['q_yes'], r['q_no'],
             r['q_yes'] - r['q_no']))
    print('      %s' % r['verdict'].replace('\n', ' | ')[:150])

print()
print('=' * 90)
print('C. maybe 但该过（Mortal no / 引擎 ⚠️）7 条')
print('=' * 90)
mc = [r for r in R if r['mortal'] == 'no' and r['eng'] == 'maybe']
for r in sorted(mc, key=lambda x: (x['q_yes'] - x['q_no'])):
    print('  %s#%-3d  q立 %+7.2f  q打 %+7.2f  差 %+7.2f'
          % (r['game'][-14:], r['idx'], r['q_yes'], r['q_no'],
             r['q_yes'] - r['q_no']))
    print('      %s' % r['verdict'].replace('\n', ' | ')[:150])

print()
print('=' * 90)
print('D. 裁决理由短语频次（方括号后第一句）')
print('=' * 90)


def head(v):
    v = str(v or '')
    i = v.find(']')
    if i < 0:
        return '(no bracket)'
    s = v[i + 1:].strip()
    s = s.split('\n')[0]
    for sep in ('（', '，', '；', '。', '：'):
        s = s.split(sep)[0]
    return s.strip()[:24]


for tag, sub in (('全部 yes', [r for r in R if r['eng'] == 'yes']),
                 ('全部 maybe', [r for r in R if r['eng'] == 'maybe'])):
    print('  %s: %s' % (tag, collections.Counter(head(r['verdict'])
                                               for r in sub).most_common(8)))
