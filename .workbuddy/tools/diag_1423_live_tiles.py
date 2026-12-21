# -*- coding: utf-8 -*-
"""核算 2026-10-27 14:23:38 那一刻 1筒 / 4筒 的真实余张。

用户原话：「直接听个剩0张的一筒」。本脚本从 replay 逐事件重建：
  1筒 的可见消耗 = 我的暗手 + 三家牌河 + 全部副露 + 宝牌指示牌
（known_used 口径不含自家暗手，所以分开列。）

判定依据：14:23:30 振听标注为 `1筒【现物】 4筒【别家上家要】`
⇒ 两门都在听，1筒 是"别家打过的牌"。
"""
import json, os, sys, io, re
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
REPLAY = os.path.join(ROOT, 'logs', 'replay_20261027_142414_game_end.json')

# 那一局的时间窗（14:22:40 起手牌更新 10张 → 14:24:14 结束）
LO, HI = '2026-10-27T14:20:00', '2026-10-27T14:24:15'

d = json.load(open(REPLAY, encoding='utf-8'))
ev = d['events']
mine = d.get('my_seat_no')
print('my_seat_no =', mine)


def tiles_in(msg):
    """从消息里抠出牌名（如 '1筒'），按出现次数计。"""
    return re.findall(r'\d[万筒条]|[东南西北白发中]', msg)


# 该局的出牌 / 副露 / 宝牌（只看我参与的这半局）
river = Counter()
meld = Counter()
dora = Counter()
my_hand_last = None
cut = None

for e in ev:
    ts = e.get('timestamp') or ''
    m = ((e.get('details') or {}).get('message') or '')
    if '手牌更新' in m:
        mm = re.search(r'手牌更新:\s*(\d+)张\s*([0-9a-z ]*)', m)
        if mm:
            my_hand_last = (ts, int(mm.group(1)), mm.group(2).strip())
    if ts < LO or ts > HI:
        continue
    if '出牌' in m and '玩家' in m:
        for t in tiles_in(m.split('出牌')[-1]):
            river[t] += 1
    if '副露' in m:
        for t in tiles_in(m.split('副露')[-1]):
            meld[t] += 1
    if '宝牌指示' in m or 'ドラ' in m:
        for t in tiles_in(m):
            dora[t] += 1
    if '荣和' in m or '自摸' in m:
        cut = (ts, m[:60])

print('\n--- 该局牌河出现次数（全部玩家） ---')
for k in ('1筒', '4筒', '1万', '9筒', '6筒'):
    print('  %s : 牌河%d 副露%d' % (k, river[k], meld[k]))

print('\n--- 最后一条手牌快照 ---')
print(' ', my_hand_last)
print('\n--- 该局和了事件 ---')
print(' ', cut)

# 结论口径：known_used 不含自家暗手
print('\n=== 判定 ===')
for k in ('1筒', '4筒'):
    used = river[k] + meld[k]
    print('  %s 已知消耗(牌河+副露) = %d ⇒ 剩余 %d 张'
          % (k, used, max(0, 4 - used)))
