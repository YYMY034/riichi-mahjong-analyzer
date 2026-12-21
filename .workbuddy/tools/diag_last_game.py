# -*- coding: utf-8 -*-
"""最新一局（13:24）放铳归因：谁放的、牌是什么、引擎当时怎么判断的"""
import json, sys, re, os
sys.stdout.reconfigure(encoding='utf-8')

FP = 'logs/replay_20261027_132429_game_end.json'
d = json.load(open(FP, encoding='utf-8'))
evs = d.get('events') or []
my = d.get('my_seat_no')

print('局: rank=%s  pts=%s  my_seat=%s' %
      (d.get('final_rank'), d.get('final_point'), my))
print()

# 逐次荣和 → 往前找最近的出牌
for i, e in enumerate(evs):
    m = str((e.get('details') or {}).get('message') or '')
    if not (m.startswith('🎉') and '荣和' in m):
        continue
    ts = (e.get('timestamp') or '')[11:19]
    print('=' * 76)
    print('%s  %s' % (ts, m[:76]))
    cnt = 0
    for j in range(i - 1, -1, -1):
        mm = str((evs[j].get('details') or {}).get('message') or '')
        if any(k in mm for k in ('出牌', '碰', '吃', '杠', '立直')):
            jts = (evs[j].get('timestamp') or '')[11:19]
            mark = ' <<< 我' if '玩家%d出牌' % my in mm else ''
            print('   %s  %s%s' % (jts, mm[:66], mark))
            cnt += 1
            if cnt >= 5:
                break
    print()

# 时间轴对齐 auto_debug
print('=' * 76)
print('auto_debug 中 13:14~13:25 的 RE 相关记录')
print('=' * 76)
lp = 'logs/auto_debug_20261027.log'
if os.path.exists(lp):
    for line in open(lp, encoding='utf-8', errors='ignore'):
        m = re.match(r'\[(\d\d:\d\d:\d\d)\.\d+\] (.*)', line)
        if not m:
            continue
        t = m.group(1)
        if not ('13:14' <= t <= '13:25'):
            continue
        b = m.group(2)
        if any(k in b for k in ('场况弃和', 'danger', '极端', '否决', '维持向听',
                                '立直局面', '无立直高危', '弃和排序')):
            print('%s  %s' % (t, b[:120]))
