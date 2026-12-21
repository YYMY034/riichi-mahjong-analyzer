# -*- coding: utf-8 -*-
"""对比两个 session 的结构性指标（同一个脚本算两边，保证口径一致）。

为什么要有这个：用户说「凌晨打得好、早上不行」，但顺位只有 1位/3位 两场，
靠顺位看不出任何东西。必须看**过程指标**：立直率、听牌到达率、和牌构成、
放铳构成、副露率。

口径（严格遵守 MEMORY.md 统计铁律）：
  * 每个 session 只取 events 最多的那个 replay（replay 是 session 累积快照，
    跨文件相加会放大 5~7 倍）
  * **my_seat 必须取 `摸牌诊断: ... my_seat=N`**，不能取「对局初始化」
    （那里大量是「待定」），更不能假设玩家0=我
  * 放铳判定：`🎉 玩家N荣和`（N≠my_seat）之前最近一条
    `🃏 [雀魂] 玩家M出牌` 的 M==my_seat ⇒ 我放铳
  * 立直：`📌 [雀魂] 我已立直！`（我）/ `🎯 [雀魂] X家宣告立直!`（对手）
  * 听牌：`🛡️ 保向听` 出现过的局数（按 ActionNewRound / 对局初始化 切局）
"""
import collections
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')

DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌')
RON = re.compile(r'🎉 (?:玩家(\d)荣和|我荣和)')
TSUMO = re.compile(r'🎉 (?:玩家(\d)自摸|我自摸)')
MY_SEAT = re.compile(r'my_seat=(\d)')
MY_RIICHI = '📌 [雀魂] 我已立直'
OPP_RIICHI = re.compile(r'🎯 \[雀魂\] \S+?家宣告立直')
MELD = re.compile(r'🀄 \[雀魂\] 玩家(\d)副露')
TENPAI = '🛡️ 保向听'
NEWROUND = 'ActionNewRound'
DORA = '🌟 [雀魂] Dora指示牌'


def analyse(path):
    d = json.load(open(path, encoding='utf-8'))
    ev = d.get('events') or []
    msgs = [((e.get('details') or {}).get('message') or '') for e in ev]

    st = collections.Counter()
    st['rounds'] = 0
    st['my_seat_seen'] = 0
    my_seat = None
    last_disc = None
    tenpai_rounds = set()
    ri = -1
    dealt = []

    for m in msgs:
        ms = MY_SEAT.search(m)
        if ms:
            my_seat = int(ms.group(1))
            st['my_seat_seen'] += 1
        if '对局初始化' in m:
            st['rounds'] += 1
            ri += 1
            last_disc = None
            continue
        if DORA in m:
            st['dora'] += 1
        if MY_RIICHI in m:
            st['my_riichi'] += 1
        if OPP_RIICHI.search(m):
            st['opp_riichi'] += 1
        if TENPAI in m:
            tenpai_rounds.add(ri)
        md = DISCARD.search(m)
        if md:
            last_disc = int(md.group(1))
            continue
        mm = MELD.search(m)
        if mm:
            if my_seat is not None and int(mm.group(1)) == my_seat:
                st['my_meld'] += 1
            else:
                st['opp_meld'] += 1
            continue
        mr = RON.search(m)
        if mr:
            n = mr.group(1)
            if n is None:
                st['my_ron'] += 1
            else:
                n = int(n)
                if my_seat is not None and n == my_seat:
                    st['my_ron'] += 1
                elif last_disc is not None and last_disc == my_seat:
                    st['my_dealin'] += 1
                    dealt.append('RON')
                else:
                    st['opp_ron_other'] += 1
            last_disc = None
            continue
        mt = TSUMO.search(m)
        if mt:
            n = mt.group(1)
            if n is None:
                st['my_tsumo'] += 1
            elif my_seat is not None and int(n) == my_seat:
                st['my_tsumo'] += 1
            else:
                st['opp_tsumo'] += 1
            last_disc = None
            continue

    st['my_wins'] = st['my_ron'] + st['my_tsumo']
    st['tenpai_rounds'] = len(tenpai_rounds)
    st['my_seat'] = my_seat
    st['rank'] = d.get('final_rank')
    st['point'] = d.get('final_point')
    st['session'] = (d.get('session_start') or '')[:19]
    st['file'] = os.path.basename(path)
    st['final_scores'] = d.get('final_scores')
    return st


def best_per_session(day):
    best = {}
    for p in sorted(glob.glob(os.path.join(
            LOGS, 'replay_%s_*_game_end.json' % day))):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        if d.get('final_rank') is None:
            continue
        k = (d.get('session_start') or '')[:19]
        if k not in best or d.get('total_events', 0) > best[k][1]:
            best[k] = (p, d.get('total_events', 0))
    return best


def show(tag, s):
    g = max(1, s['rounds'])
    print('【%s】%s' % (tag, s['session']))
    print('  数据 %s   my_seat=%s（确认 %d 次）' % (
        s['file'], s['my_seat'], s['my_seat_seen']))
    print('  局数 %-3d  末场顺位 %s  终局点 %s  终局分 %s'
          % (s['rounds'], s['rank'], s['point'], s['final_scores']))
    print('  我和牌 %-2d (自摸 %d / 荣和 %d)   和率 %5.1f%%'
          % (s['my_wins'], s['my_tsumo'], s['my_ron'],
             100.0 * s['my_wins'] / g))
    print('  我放铳 %-2d  放铳率 %5.1f%%    对手自摸 %-2d  他家互铳 %-2d'
          % (s['my_dealin'], 100.0 * s['my_dealin'] / g,
             s['opp_tsumo'], s['opp_ron_other']))
    print('  我立直 %-2d  立直率 %5.1f%%    对手立直 %-2d'
          % (s['my_riichi'], 100.0 * s['my_riichi'] / g, s['opp_riichi']))
    print('  到过听牌 %-2d 局 %5.1f%%      我副露 %-2d  对手副露 %-2d'
          % (s['tenpai_rounds'], 100.0 * s['tenpai_rounds'] / g,
             s['my_meld'], s['opp_meld']))
    print('  和-铳 %+d 局 (%.1fpp)'
          % (s['my_wins'] - s['my_dealin'],
             100.0 * (s['my_wins'] - s['my_dealin']) / g))
    print()


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else '20261102'
    best = best_per_session(day)
    for k in sorted(best):
        show('', analyse(best[k][0]))


if __name__ == '__main__':
    main()
