# -*- coding: utf-8 -*-
"""14:24 那局：找放铳点 + 我方的听牌/无役状态

用户口径："直接听个剩0张的一筒，还有无役的四筒...还被点炮"
⇒ 要回答三件事：
  1) 哪几炮是我放的？
  2) 那些时候我方的待牌是什么（是不是 1筒/4筒）
  3) 待牌剩余张数是不是 0
"""
import json
import sys
import re
sys.stdout.reconfigure(encoding='utf-8')

FP = 'logs/replay_20261027_142414_game_end.json'
d = json.load(open(FP, encoding='utf-8'))
evs = d.get('events') or []
my = d.get('my_seat_no')
print('rank=%s pts=%s my=%s' % (d.get('final_rank'), d.get('final_point'), my))
print()

# 1) 逐次荣和 → 找最近出牌
print('=' * 78)
print('1) 逐次和牌 + 最近出牌')
print('=' * 78)
for i, e in enumerate(evs):
    m = str((e.get('details') or {}).get('message') or '')
    if not (m.startswith('🎉')):
        continue
    ts = (e.get('timestamp') or '')[11:19]
    print()
    print('%s  %s' % (ts, m[:76]))
    cnt = 0
    for j in range(i - 1, -1, -1):
        mm = str((evs[j].get('details') or {}).get('message') or '')
        if any(k in mm for k in ('出牌', '碰', '吃', '杠', '立直')):
            jts = (evs[j].get('timestamp') or '')[11:19]
            tag = '  <<< 我' if ('玩家%d出牌' % my) in mm else ''
            print('   %s  %s%s' % (jts, mm[:64], tag))
            cnt += 1
            if cnt >= 4:
                break

# 2) 我方每次出牌前的手牌与推荐（从 system_log 的"智能分析"抓）
print()
print('=' * 78)
print('2) 我方"智能分析完成 - 推荐"记录（含无役/死待提示）')
print('=' * 78)
for e in evs:
    msg = str((e.get('details') or {}).get('message') or '')
    if '智能分析完成' in msg or '无役' in msg or '剩 0' in msg or '死待' in msg:
        ts = (e.get('timestamp') or '')[11:19]
        print('%s  %s' % (ts, msg[:150]))

# 3) 手牌更新序列（看有没有 1筒/4筒 在听）
print()
print('=' * 78)
print('3) 手牌更新序列（最后 15 条）')
print('=' * 78)
hs = [((e.get('timestamp') or '')[11:19],
       str((e.get('details') or {}).get('message') or ''))
      for e in evs
      if '手牌更新' in str((e.get('details') or {}).get('message') or '')]
for t, m in hs[-15:]:
    print('%s  %s' % (t, m[:90]))
