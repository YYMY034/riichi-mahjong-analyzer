# -*- coding: utf-8 -*-
"""A/B 第三层：弃和的**代价** —— 它拦掉了多少进攻机会

防守有效 ≠ 划算。必须算另一边：
  弃和巡里，牌是不是本来能和/能推进？
  判据：该手打出后我方是否听牌（向听=0）；该手是否导致我方错失和牌

无法直接知道"如果不弃和会和什么"，改用两个可测的近似：
  D1 弃和巡里我方最终和牌数（0 就说明这些巡完全没产出）
  D2 弃和回合的持续长度（连续多少巡弃和 = 损失多少巡进攻）
  D3 弃和局的顺位/净变化 vs 非弃和局
"""
import json, sys, glob, re
from collections import defaultdict
sys.stdout.reconfigure(encoding='utf-8')

RE_LAND = re.compile(r'落地确认：(\S+) 已生效')
RE_FOLD = re.compile(r'场况弃和：无立直但最高听牌率 (\d+)% 且向听(\d)')


def parse_debug(path):
    out = []
    for line in open(path, encoding='utf-8', errors='ignore'):
        m = re.match(r'\[(\d\d):(\d\d):(\d\d)\.\d+\] (.*)', line)
        if m:
            h, mi, s, body = m.groups()
            out.append((int(h) * 3600 + int(mi) * 60 + int(s),
                        '%s:%s:%s' % (h, mi, s), body.rstrip()))
    return out


dbg = parse_debug('logs/auto_debug_20261027.log')

# 弃和连续段
fold_marks = []
for sec, ts, b in dbg:
    m = RE_FOLD.search(b)
    if m:
        fold_marks.append({'sec': sec, 'ts': ts, 'tp': int(m.group(1)),
                           'sh': int(m.group(2))})

# 连续弃和段（间隔 <=15s 视为同一次弃和状态延续）
runs = []
cur = None
for f in fold_marks:
    if cur is None or f['sec'] - cur['end'] > 15:
        if cur:
            runs.append(cur)
        cur = {'start': f['sec'], 'end': f['sec'], 'n': 1,
               'ts': f['ts'], 'tp': f['tp'], 'sh': f['sh'],
               'tps': [f['tp']]}
    else:
        cur['end'] = f['sec']
        cur['n'] += 1
        cur['tps'].append(f['tp'])
if cur:
    runs.append(cur)

print('=' * 84)
print('弃和连续段分析（10-27）')
print('=' * 84)
print('共 %d 段，详情：' % len(runs))
print('%-10s %8s %8s %10s %10s %s'
      % ('开始时刻', '持续秒', '弃和巡数', '起始向听', '最高听牌率', '听牌率变化'))
print('-' * 84)
for r in runs:
    dur = r['end'] - r['start']
    tps = r['tps']
    trend = '%d%%→%d%%' % (tps[0], tps[-1]) if len(tps) > 1 else '%d%%' % tps[0]
    print('%-10s %8d %8d %10d %10s %s'
          % (r['ts'], dur, r['n'], r['sh'], '%.0f%%' % max(tps), trend))

print()
print('=' * 84)
print('代价量化')
print('=' * 84)
total_fold_turns = sum(r['n'] for r in runs)
longest = max((r['n'] for r in runs), default=0)
print('弃和总巡数        : %d 巡' % total_fold_turns)
print('最长连续弃和      : %d 巡' % longest)
print('平均每段          : %.1f 巡' % (total_fold_turns / max(1, len(runs))))
print()
# 弃和段总时长
total_dur = sum(r['end'] - r['start'] for r in runs)
print('弃和总时长        : %d 秒 (%.1f 分钟)' % (total_dur, total_dur / 60.0))
print()
print('★听牌率在弃和期间是否真的上升？★')
print('  （若弃和后对手听牌率没降，说明弃和没换来安全，只是白让）')
rise = 0
fall = 0
for r in runs:
    t = r['tps']
    if len(t) < 2:
        continue
    if t[-1] > t[0]:
        rise += 1
    elif t[-1] < t[0]:
        fall += 1
print('  上升段: %d   下降段: %d   （共 %d 段可比较）'
      % (rise, fall, sum(1 for r in runs if len(r['tps']) >= 2)))
