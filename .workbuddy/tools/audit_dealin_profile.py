# -*- coding: utf-8 -*-
"""全量放铳画像：我放铳那一刻**向听数 / 巡目 / 副露 / 谁在立直**。

回答用户 11-04 的「怎么老被点炮啊」：
  到底是「起手差 ⇒ 这局注定被点」，还是「任何起手都可能被点，
  问题出在某一巡的押し引き」？

口径与 `_dealin_audit.py` 一致（`🎉 玩家N荣和` 前最后一条出牌是我），
但**按 session_start 去重**（replay_* 与 mahjong_session_* 是同一局两份盘），
并把结果按 向听 × 巡目 交叉，看是不是集中在特定阶段。

用法：python -X utf8 .workbuddy/tools/audit_dealin_profile.py
"""
import collections
import glob
import io
import json
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
os.chdir(ROOT)
sys.path.insert(0, '.workbuddy/tools')
from _shanten_ref import parse, shanten                     # noqa: E402

RE_ROUND = re.compile(r'新局开始|对局初始化')
RE_SEAT = re.compile(r'新局状态: my_seat=(\d)')
RE_H13 = re.compile(r'手牌更新: 13张 ([0-9mpsz ]+)')
RE_H14 = re.compile(r'手牌更新: 14张 ([0-9mpsz ]+)')
RE_RON = re.compile(r'🎉 (?:玩家(\d)|我)荣和')
RE_OUT = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (\S+)')
# 实盘写的是 `🎯 [雀魂] 南家宣告立直!`（方位名），不是 `玩家N立直`
RE_RIICHI = re.compile(r'(东|南|西|北)家宣告立直')
RE_MELD = re.compile(r'🤖 自动(吃|碰|大明杠|暗杠)')


def all_files():
    fs = sorted(glob.glob('logs/replay_*_game_end.json'))
    fs += sorted(glob.glob('logs/mahjong_session_*_on_close.json'))
    fs += sorted(glob.glob('logs/archive/replay_*.json'))
    fs += sorted(glob.glob('logs/archive/mahjong_session_*.json'))
    return fs


def main():
    seen = set()
    shans = []
    turns = []
    riichi_flag = collections.Counter()
    meld_flag = collections.Counter()
    mydealin = 0
    others = 0
    per_round = 0
    for p in all_files():
        try:
            d = json.load(io.open(p, encoding='utf-8'))
        except Exception:
            continue
        sk = d.get('session_start')
        if sk in seen:
            continue
        seen.add(sk)
        cur = None
        my_seat = None
        last_out = None
        for e in d.get('events', []):
            m = (e.get('details') or {}).get('message') or ''
            if RE_ROUND.search(m):
                cur = dict(sh=None, turn=0, meld=0, riichi=set(),
                           my_discards=0)
                last_out = None
                per_round += 1
                continue
            if cur is None:
                continue
            ms = RE_SEAT.search(m)
            if ms:
                my_seat = int(ms.group(1))
            mh = RE_H13.search(m) or RE_H14.search(m)
            if mh:
                try:
                    cur['sh'] = shanten(mh.group(1))
                except Exception:
                    pass
            if RE_RIICHI.search(m):
                cur['riichi'].add(1)      # 只数"有人立直过"，不区分谁
            if RE_MELD.search(m):
                cur['meld'] += 1
            mo = RE_OUT.search(m)
            if mo:
                cur['turn'] += 1
                if my_seat is not None and int(mo.group(1)) == my_seat:
                    cur['my_discards'] += 1
                last_out = int(mo.group(1))
                continue
            mro = RE_RON.search(m)
            if mro:
                mine = mro.group(1) is None
                if (not mine) and last_out is not None \
                        and my_seat is not None and last_out == my_seat:
                    mydealin += 1
                    if cur['sh'] is not None:
                        shans.append(cur['sh'])
                        turns.append((cur['sh'], cur['my_discards']))
                    riichi_flag['有人立直' if cur['riichi']
                                 else '无人立直'] += 1
                    meld_flag['有副露' if cur['meld'] else '门清'] += 1
                else:
                    others += 1
                last_out = None

    n = mydealin + others
    print('=' * 78)
    print('全量放铳画像（%d 个 session，%d 局，%d 个荣和事件）'
          % (len(seen), per_round, n))
    print('=' * 78)
    if n:
        print('  我放铳 %d / %d = %.1f%%（每次荣和有 1/4 概率轮到我，'
              '基准 25%%）' % (mydealin, n, 100.0 * mydealin / n))
    print('  放铳时：', dict(meld_flag), dict(riichi_flag))

    if shans:
        shans.sort()
        b = collections.Counter()
        for x in shans:
            b['听牌(0)' if x <= 0 else '%d 向听' % min(x, 3)
              if x < 3 else '3 向听+'] += 1
        print('\n  放铳时我的手牌向听（n=%d，中位 %d）'
              % (len(shans), shans[len(shans) // 2]))
        for k in ('听牌(0)', '1 向听', '2 向听', '3 向听+'):
            if b[k]:
                print('      %-8s %3d (%.0f%%)' % (k, b[k],
                                                  100.0 * b[k] / len(shans)))
        risky = sum(1 for x in shans if x >= 2)
        print('  ★2 向听以上还放铳 = %d/%d = %.0f%%'
              % (risky, len(shans), 100.0 * risky / len(shans)))

    if turns:
        print('\n  放铳时已进行巡目（按我的出牌次数计）：')
        tb = collections.Counter()
        for sh, t in turns:
            k = '1-6 巡' if t <= 6 else '7-11 巡' if t <= 11 \
                else '12-15 巡' if t <= 15 else '16 巡+'
            tb[k] += 1
        for k in ('1-6 巡', '7-11 巡', '12-15 巡', '16 巡+'):
            if tb[k]:
                print('      %-10s %3d (%.0f%%)' % (k, tb[k],
                                                    100.0 * tb[k] / len(turns)))


if __name__ == '__main__':
    main()
