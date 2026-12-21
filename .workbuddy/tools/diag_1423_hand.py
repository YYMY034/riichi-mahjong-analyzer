# -*- coding: utf-8 -*-
"""重建 2026-10-27 14:23 那手听牌，验证「无役死听」。

用户原话：「你看看现在直接听个剩0张的一筒，还有无役的四筒是什么意思，还被点炮」
日志线索：
  14:22:56 排程自动吃 9条 → 7条8条9条（做混全带幺九），向听 1→0
  14:23:02 振听标注: 1筒【现物】 4筒      ← 听牌成立，待牌 {1筒,4筒}
  14:23:39 摸到 4筒 却「摸切声明=True」把它打掉   ← 自己的待牌被摸切
  14:23:41 振听标注: 1筒【现物】 4筒(振听)
摸到待牌却打掉 = 和不了 = 无役。本脚本从 replay 重建暗手实证。
"""
import sys, os, json, io

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

REPLAY = os.path.join(ROOT, 'logs', 'replay_20261027_142414_game_end.json')


def load():
    return json.load(open(REPLAY, encoding='utf-8'))


def show_window(d):
    ev = d['events']
    print('total', len(ev), 'my_seat_no', d.get('my_seat_no'),
          'final_rank', d.get('final_rank'))
    lo, hi = '2026-10-27T14:22:40', '2026-10-27T14:23:50'
    for i, e in enumerate(ev):
        ts = e.get('timestamp') or ''
        if lo <= ts <= hi:
            det = e.get('details') or {}
            msg = det.get('message') or ''
            print('%-4d %s %-14s %-10s tile=%-6s %s'
                  % (i, ts[11:23], e.get('type'), e.get('actor'),
                     e.get('tile'), msg[:90]))


if __name__ == '__main__':
    d = load()
    show_window(d)
