# -*- coding: utf-8 -*-
"""【r57.35 诊断】按事件流重建一局，逐张核算某个牌种的"已见/剩余"。

起因（用户 2026-10-27）：
  「我自己看到的还能不知道吗，肯定被吃了或者在宝牌指示器上，因为我点系统上
    那个听什么牌的时候是可以看到听一筒但是写着剩0张」

上一轮 `diag_1423_live_tiles.py` 得出结论"1筒剩2张"，与用户在雀魂客户端
听牌面板看到的"剩0张"冲突。用户是现场目击者 ⇒ **优先假定我的探针漏了**。
本脚本按完整事件流（`🃏 [雀魂] 玩家N出牌: X` / 副露 / 宝牌指示牌 / 手牌更新）
逐条列证，把"1筒在哪儿"数到张。

★两种「剩余」口径必须分开，混了就会自相矛盾★
  · B 口径（客户端听牌面板）：4 − (全场牌河 + 所有副露含自家 + 宝牌指示牌
                                  + 我自己暗手)   ⇒ 「我还能摸到几张」
  · A 口径（本项目 `_get_known_used_counter`）：4 − (全场牌河 + **别家**副露
                                  + 宝牌指示牌)   ⇒ 既不含我手牌，也不含我副露
  差额 = 我手里的 + 我副露里的。这就是两边数字对不上的唯一来源之一。

用法：python diag_r5735_tile_census.py [牌=1p] [起点=14:20:31] [终点=14:23:10]
"""

import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REPLAY = os.path.join(ROOT, 'logs', 'replay_20261027_145223_game_end.json')

TILE = sys.argv[1] if len(sys.argv) > 1 else '1p'
T_START = sys.argv[2] if len(sys.argv) > 2 else '14:20:31'
T_END = sys.argv[3] if len(sys.argv) > 3 else '14:23:10'

_CN = {'1': '1', '2': '2', '3': '3', '4': '4', '5': '5', '6': '6',
       '7': '7', '8': '8', '9': '9'}
_SUIT = {'m': '万', 'p': '筒', 's': '条', 'z': 'z'}
TILE_CN = _CN[TILE[0]] + _SUIT[TILE[1]]
HONOR = {'1': '东', '2': '南', '3': '西', '4': '北',
         '5': '白', '6': '发', '7': '中'}
if TILE[1] == 'z':
    TILE_CN = HONOR[TILE[0]]

RE_DISC = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (\S+)')
RE_HAND = re.compile(r'🀄 手牌更新: (\d+)张 (.*?) \(回合=(True|False)\)')
RE_DORA2 = re.compile(r'Dora指示牌: (\S+)')
RE_DORA = re.compile(r'🌟 宝牌: (.+?)(?:\(|$)')
RE_MELD = re.compile(r'^(吃|碰|大明杠|暗杠|加杠)')
RE_NEWROUND = re.compile(r'新局开始|对局初始化')
RE_MY_MELD = re.compile(r'🀄 \[雀魂\] 玩家(\d)副露: (\S+)')

_NUM = '123456789'


def expand_hand(text):
    """把雀魂合写手牌文本展开成 [(num, suit)] 列表。

    ★这是上一轮结论出错的地方★
    手牌文本是 `1123p 123788s 67z` 这种**按花色合写**的形式：
      `1123p` ⇒ 1p,1p,2p,3p（不是 "1筒1张 + 123p"）
      `139p`  ⇒ 1p,3p,9p
      `23788s`⇒ 2s,3s,7s,8s,8s
    上一版用 `ht.count('1筒')` 直接数子串 ⇒ 恒 0 ⇒ 得出"手里没有 1筒"，
    进而推出"1筒剩 2 张"，与用户现场看到的"剩 0 张"冲突。
    用户是目击者，**错的是我的解析**。
    """
    out = []
    for tok in text.split():
        if not tok:
            continue
        suit = tok[-1]
        for ch in tok[:-1]:
            if ch in _NUM:
                out.append((int(ch), suit))
    return out


def count_kind(hand_tiles, num, suit):
    return sum(1 for v, s in hand_tiles if v == num and s == suit)


def main():
    d = json.load(io.open(REPLAY, encoding='utf-8'))
    ev = d.get('events') or []

    disc = []      # (ts, player, tile)
    melds = []     # (ts, player, kind, tiles_text)
    doras = []     # (ts, text)
    hands = []     # (ts, n, hand_text)
    my_seat = None

    for e in ev:
        ts = (e.get('timestamp') or '')[11:19]
        if not (T_START <= ts <= T_END):
            continue
        m = (e.get('details') or {}).get('message') or ''
        if '我的座位=' in m:
            mm = re.search(r'我的座位=(\d)', m)
            if mm:
                my_seat = int(mm.group(1))
        if 'my_seat=' in m:
            mm = re.search(r'my_seat=(\d)', m)
            if mm:
                my_seat = int(mm.group(1))
        g = RE_DISC.search(m)
        if g:
            disc.append((ts, int(g.group(1)), g.group(2)))
            continue
        g = RE_DORA2.search(m) or RE_DORA.search(m)
        if g:
            doras.append((ts, g.group(1).strip()))
            continue
        g = RE_HAND.search(m)
        if g:
            hands.append((ts, int(g.group(1)), g.group(2)))
            continue
        # 副露：日志里的吃/碰/杠提示行
        if ('吃到' in m or '碰到' in m or '已副露' in m
                or re.search(r'(吃|碰|杠)\s*[:：]', m)) and '不推荐' not in m:
            if '副露' in m or '吃' in m or '碰' in m or '杠' in m:
                melds.append((ts, None, m[:70], ''))

    print('=' * 78)
    print(' 牌种 %s（%s） 的逐条普查    窗口 %s ~ %s'
          % (TILE, TILE_CN, T_START, T_END))
    print('=' * 78)
    print(' 我的座位（日志自报）= %r' % (my_seat,))
    print(' 事件数：出牌 %d / 手牌更新 %d / 宝牌行 %d'
          % (len(disc), len(hands), len(doras)))

    # ---- 各家牌河里的这一张 ----
    river = {}
    for ts, p, t in disc:
        if t == TILE_CN:
            river.setdefault(p, []).append(ts)
    print('\n--- 牌河命中（出牌消息里等于 %s）' % TILE_CN)
    tot_river = 0
    for p in sorted(river):
        print('   玩家%d: %d 张  %s' % (p, len(river[p]), ' '.join(river[p])))
        tot_river += len(river[p])
    if not river:
        print('   （无）')
    print('   小计 %d 张' % tot_river)

    # ---- 宝牌指示牌 ----
    print('\n--- 宝牌指示牌行')
    for ts, txt in doras:
        hit = TILE_CN in txt or TILE in txt
        print('   %s  %s%s' % (ts, txt, '   ← 命中' if hit else ''))
    if not doras:
        print('   （本窗口无宝牌行 —— 若整局都没记到，说明指示牌没进本项目）')

    # ---- 我自己的暗手 ----
    # ★必须按花色合写解析，不能数子串（上一轮的错就在这里）★
    num = int(TILE[0])
    suit = TILE[1]
    print('\n--- 我的手牌更新（这张在我手里的张数，按合写解析）')
    seen = set()
    last_cnt = None
    last_ts = None
    for ts, n, ht in hands:
        if (n, ht) in seen:
            continue
        seen.add((n, ht))
        tiles = expand_hand(ht)
        cnt = count_kind(tiles, num, suit)
        mark = '   ← 有!' if cnt else ''
        print('   %s  %2d张  %-28s 展开%d张 含%s ×%d%s'
              % (ts, n, ht, len(tiles), TILE_CN, cnt, mark))
        last_cnt, last_ts = cnt, ts
    if not hands:
        print('   （无）')

    # ---- 我自己的副露 ----
    print('\n--- 我方副露（含自己暗杠，也在自己手里之外）')
    my_melds = []
    for e in ev:
        ts = (e.get('timestamp') or '')[11:19]
        if not (T_START <= ts <= T_END):
            continue
        m = (e.get('details') or {}).get('message') or ''
        g = RE_MY_MELD.search(m)
        if g and my_seat is not None and int(g.group(1)) == my_seat:
            my_melds.append((ts, g.group(2)))
            print('   %s  玩家%s 副露: %s' % (ts, g.group(1), g.group(2)))
    if not my_melds:
        print('   （本窗口无我方副露）')

    print('\n' + '=' * 78)
    print(' 两种「剩余」口径对账')
    print('=' * 78)
    print('  牌河已见                : %d 张' % tot_river)
    print('  我手里（最后一帧）      : %d 张%s'
          % (last_cnt or 0, '' if last_cnt is None else '  @%s' % last_ts))
    print('  B 口径 = 雀魂听牌面板   : 4 − 牌河 − 我手牌 − 我副露 − 别家副露 − 指示牌')
    print('  A 口径 = 本项目 known_used: 4 − 牌河 − **别家**副露 − 指示牌')
    print('  ⇒ 两口径的差 = 我手牌 + 我副露（本项目刻意不含，见 _get_known_used_counter）')
    print('=' * 78)


if __name__ == '__main__':
    main()
