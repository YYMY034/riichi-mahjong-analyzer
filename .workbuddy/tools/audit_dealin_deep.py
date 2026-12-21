# -*- coding: utf-8 -*-
"""挖「2 向听以上还放铳」这 22 次：当时有没有人立直？我在冲还是在守？

这是用户 11-04 抱怨的**真正落点**：
  · 起手向听不是放铳的预测因子（p=0.58，见 audit_start_shanten）；
  · 但放铳时 41% 是 2 向听+ —— 这些是**押し引き的漏**，不是运气。

本脚本对每次「2向听+ 放铳」输出：巡目 / 副露 / 立直家数 /
我打出的牌 / 那巡的 SNAP（若有）。

用法：python -X utf8 .workbuddy/tools/audit_dealin_deep.py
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
from _shanten_ref import shanten                          # noqa: E402

RE_ROUND = re.compile(r'新局开始|对局初始化')
RE_SEAT = re.compile(r'新局状态: my_seat=(\d)')
RE_H13 = re.compile(r'手牌更新: 13张 ([0-9mpsz ]+)')
RE_RON = re.compile(r'🎉 (?:玩家(\d)|我)荣和')
RE_OUT = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (\S+)')
RE_RIICHI = re.compile(r'(东|南|西|北)家宣告立直')
RE_MELD = re.compile(r'🤖 自动(吃|碰|大明杠|暗杠)')


def main():
    fs = sorted(glob.glob('logs/replay_*_game_end.json'))
    fs += sorted(glob.glob('logs/mahjong_session_*_on_close.json'))
    fs += sorted(glob.glob('logs/archive/replay_*.json'))
    fs += sorted(glob.glob('logs/archive/mahjong_session_*.json'))
    seen = set()
    cases = []
    for p in fs:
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
        last_tile = None
        for e in d.get('events', []):
            m = (e.get('details') or {}).get('message') or ''
            if RE_ROUND.search(m):
                cur = dict(sh=None, mydisc=0, meld=0, riichi=0)
                last_out = None
                last_tile = None
                continue
            if cur is None:
                continue
            ms = RE_SEAT.search(m)
            if ms:
                my_seat = int(ms.group(1))
            mh = RE_H13.search(m)
            if mh:
                try:
                    cur['sh'] = shanten(mh.group(1))
                except Exception:
                    pass
            if RE_RIICHI.search(m):
                cur['riichi'] += 1
            if RE_MELD.search(m):
                cur['meld'] += 1
            mo = RE_OUT.search(m)
            if mo:
                if my_seat is not None and int(mo.group(1)) == my_seat:
                    cur['mydisc'] += 1
                last_out = int(mo.group(1))
                last_tile = mo.group(2)
                continue
            mro = RE_RON.search(m)
            if mro:
                mine = mro.group(1) is None
                if (not mine) and last_out is not None \
                        and my_seat is not None and last_out == my_seat \
                        and cur['sh'] is not None and cur['sh'] >= 2:
                    cases.append(dict(
                        sh=cur['sh'], turn=cur['mydisc'],
                        tile=last_tile, riichi=cur['riichi'],
                        meld=cur['meld'], file=os.path.basename(p)))
                last_out = None
                last_tile = None

    print('=' * 78)
    print('「2 向听以上还放铳」明细（%d 次）' % len(cases))
    print('=' * 78)
    for c in cases:
        print('  向听%d 第%2d巡 打「%s」 立直%d家 %s  %s'
              % (c['sh'], c['turn'], c['tile'], c['riichi'],
                 '有副露' if c['meld'] else '门清', c['file'][:38]))

    if not cases:
        return
    print('-' * 78)
    n = len(cases)
    print('  无人立直：%d (%.0f%%)   有人立直：%d (%.0f%%)'
          % (sum(1 for c in cases if not c['riichi']),
             100.0 * sum(1 for c in cases if not c['riichi']) / n,
             sum(1 for c in cases if c['riichi']),
             100.0 * sum(1 for c in cases if c['riichi']) / n))
    late = sum(1 for c in cases if c['turn'] >= 10)
    print('  第 10 巡及以后：%d (%.0f%%)' % (late, 100.0 * late / n))
    meld = sum(1 for c in cases if c['meld'])
    print('  有副露：%d (%.0f%%)' % (meld, 100.0 * meld / n))


if __name__ == '__main__':
    main()
