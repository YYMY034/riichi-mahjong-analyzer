# -*- coding: utf-8 -*-
"""【审计】"我的牌河里的牌 ⇒ 危险度 0" 这条捷径的实际代价。

背景（r57.93 排查）：
`_danger_against` L13907-13919 有一条
    if tile in self.public_discards.get(my_pos, []): return 0
注释理由是「X 在我河里 ⇒ 他若听 X 早就荣和了 ⇒ 已振听」。

这个理由把**振听的方向搞反了**：振听是「我自己的舍牌我不能荣和」，
不是「对手不能荣和我打出的牌」。我河里出现过 X，只说明我打过 X 一次；
对手完全可能在那之后才听 X，我再打第二张照样被荣和。

本脚本量化这条捷径的代价：
  1. 全部"我打出"的牌里，有多少是「本局我自己的河里已经出现过」的重打；
  2. 这些重打里有多少放了铳；
  3. 全部放铳里有多少张属于"我河里已有的重打"。

用法：python .workbuddy/tools/_river_repeat_dealin.py [日期，默认全部]
"""
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load(fn):
    with open(fn, encoding='utf-8') as f:
        return json.load(f)


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else None
    pat = os.path.join(ROOT, 'logs',
                       'mahjong_session_%s*_on_close.json' % (day or ''))
    files = sorted(glob.glob(pat))
    if not files:
        print('没找到 session on_close 文件：%s' % pat)
        return

    n_disc = 0          # 我全部出牌
    n_repeat = 0        # 其中"本局我河里已有"的重打
    n_deal = 0          # 我放铳（事件侧）
    n_deal_repeat = 0   # 放铳张属于"我河里已有"的重打
    detail = []

    for fn in files:
        ev = load(fn).get('events') or []
        my = None
        river = []
        last_disc = None      # (seat, tile) 最近一次出牌
        for e in ev:
            m = ((e.get('details') or {}).get('message') or '').strip()
            ts = (e.get('timestamp') or '')[11:19]
            if '对局初始化' in m:
                river = []
                my = None
                last_disc = None
                continue
            mm = re.search(r'my_seat=(\d+)', m)
            if mm:
                my = int(mm.group(1))
                continue
            m2 = re.match(r'🃏 \[雀魂\] 玩家(\d+)出牌: (.+)', m)
            if m2:
                seat, tile = int(m2.group(1)), m2.group(2).strip()
                if my is not None and seat == my:
                    n_disc += 1
                    if tile in river:
                        n_repeat += 1
                        last_disc = (seat, tile, True)
                    else:
                        last_disc = (seat, tile, False)
                    river.append(tile)
                else:
                    last_disc = (seat, tile, False)
                continue
            # ★只认「别人和了」的真实事件★
            # 不能只写 '荣和' in m：会误收
            #   📡 [雀魂] 服务器允许的操作: 荣和   （服务器给我荣和权）
            #   🤖 自动荣和已注入 / 🎉 我荣和     （我自己和）
            _m_win = re.match(r'🎉 玩家(\d+)(荣和|自摸)', m)
            if _m_win and my is not None and last_disc:
                # 点炮者 = 荣和之前最后一条出牌的人
                if last_disc[0] == my and _m_win.group(2) == '荣和':
                    n_deal += 1
                    if last_disc[2]:
                        n_deal_repeat += 1
                        detail.append((ts, last_disc[1], m[:60]))
                last_disc = None

    print('=' * 66)
    print('我的牌河「重打」审计  %s' % (day or '全部'))
    print('=' * 66)
    print('  我的出牌总数            %d' % n_disc)
    print('  其中「河里已有」的重打    %d (%.1f%%)'
          % (n_repeat, 100.0 * n_repeat / max(1, n_disc)))
    print('  我放铳（事件侧）         %d' % n_deal)
    print('  其中放铳张是「重打」      %d (%.0f%%)'
          % (n_deal_repeat, 100.0 * n_deal_repeat / max(1, n_deal)))
    if detail:
        print('\n  重打放铳明细：')
        for ts, tile, msg in detail:
            print('    %s  %s  ← %s' % (ts, tile, msg))
    print('\n  解读：这些牌在引擎里 `_danger_against` 直接 return 0，')
    print('        即被判「绝对安全」，守门/垫后/读牌榜全部放行。')


if __name__ == '__main__':
    main()
