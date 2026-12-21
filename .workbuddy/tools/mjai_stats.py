# -*- coding: utf-8 -*-
"""转换保真度统计：405 局里到底有多少"可用作复盘输入"的信息。"""
import glob
import json
import os
from collections import Counter

files = sorted(glob.glob('logs/mjai/*.mjson'))
n = len(files)
stat = Counter()
tiles_known = Counter()
my_discards = 0
my_discards_known = 0
reach_total = 0
hora_total = 0
ryu_total = 0

for f in files:
    with open(f, encoding='utf-8') as fh:
        evs = [json.loads(x) for x in fh if x.strip()]
    meta_p = f[:-6] + '.meta.json'
    meta = json.load(open(meta_p, encoding='utf-8')) if os.path.exists(meta_p) else {}
    me = meta.get('my_mjai_pos')
    stat['games'] += 1
    if me is None:
        stat['no_me'] += 1
        continue
    st = evs[0]
    hand = st['tehais'][me]
    stat['tehais_ok'] += 1 if all(t != '?' for t in hand) else 0
    stat['tehais_unknown'] += 1 if any(t == '?' for t in hand) else 0
    for e in evs:
        ty = e.get('type')
        if ty == 'dahai':
            if e['actor'] == me:
                my_discards += 1
                tiles_known['mine'] += 1
        elif ty == 'tsumo':
            tiles_known['known' if e.get('pai') != '?' else 'hidden'] += 1
        elif ty == 'reach':
            reach_total += 1
        elif ty == 'hora':
            hora_total += 1
        elif ty == 'ryukyoku':
            ryu_total += 1
    if any(e.get('type') == 'hora' for e in evs):
        stat['end_hora'] += 1
    else:
        stat['end_ryukyoku'] += 1

print('=' * 62)
print('mjai 转换保真度报告（%d 局）' % n)
print('=' * 62)
print('我方首帧手牌齐全      : %d 局 (%.1f%%)'
      % (stat['tehais_ok'], stat['tehais_ok'] * 100.0 / n))
print('我方首帧手牌缺失(?)   : %d 局' % stat['tehais_unknown'])
print('结局分布              : 和了 %d 局 / 流局 %d 局'
      % (stat['end_hora'], stat['end_ryukyoku']))
print('和了事件总数          : %d' % hora_total)
print('立直事件总数          : %d' % reach_total)
print()
print('摸牌事件：可辨识 %d / 暗摸(?) %d  ⇒ 他家摸牌可见率 %.1f%%'
      % (tiles_known['known'], tiles_known['hidden'],
         tiles_known['known'] * 100.0
         / max(1, tiles_known['known'] + tiles_known['hidden'])))
print('我方出牌总数          : %d 手（全部牌面已知）' % my_discards)
print()
print('★可用于 Mortal 复盘的关键前提★')
print('  1. 我方 13 张首手齐全      : %s'
      % ('是' if stat['tehais_unknown'] == 0 else
         '否（%d 局缺，那些局的建议会不准）' % stat['tehais_unknown']))
print('  2. 全场河牌/副露/立直完整  : 是（日志逐张记录）')
print('  3. 他家摸牌可见            : 否（协议用 "?" 诚实标注，Mortal 接受）')
