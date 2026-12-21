# -*- coding: utf-8 -*-
"""_diag_new_lines.py —— 10/26 到底上了什么？用"新日志行型"反推

思路
----
程序每改一处几乎都会打新日志。所以：
  ① 把每条 system_log 消息**归一化**（数字→N、牌名→*），得到"行型"；
  ② 按天统计每个行型出现的次数；
  ③ 找**第一次出现于 10/26（或 10/26~10/28）** 的行型 —— 那就是这段时间上线的东西。
  ④ 反过来找**最后出现于 10/25** 的行型 —— 那是被删掉/替换掉的。

局限（先说清）：埋点行能证明"这段代码新上了"，不能证明"它就是原因"。
它只负责把范围从"整个程序"缩到"这几行"。
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
from collections import Counter, defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')

# 归一化：数字、牌名、十六进制 id、时间
_RE_NUM = re.compile(r'\d+')
_RE_PAI = re.compile(r'\b[0-9]?[mpsz]\b|东|南|西|北|白|发|中')
_RE_HEX = re.compile(r'0x[0-9a-fA-F]+')


def shape(m):
    s = _RE_HEX.sub('<H>', m)
    s = _RE_NUM.sub('N', s)
    return s.strip()[:110]


def main():
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    per_day = defaultdict(Counter)      # day -> shape -> count
    day_order = []

    for lp in files:
        day = os.path.basename(lp).split('_')[1]
        if day not in per_day:
            day_order.append(day)
        d = json.load(io.open(lp, encoding='utf-8'))
        for e in (d.get('events') or []):
            m = ((e.get('details') or {}).get('message') or '')
            if not m:
                continue
            per_day[day][shape(m)] += 1
    day_order.sort()

    print('=' * 100)
    print('按天的日志"行型"变化 ｜ %d 天' % len(day_order))
    print('=' * 100)
    print('\n【0】每天的行型数与消息数')
    for d in day_order:
        print('    %s  行型 %4d  消息 %7d' % (d, len(per_day[d]), sum(per_day[d].values())))

    all_days = day_order
    def first_day(s):
        for d in all_days:
            if per_day[d].get(s):
                return d
        return None

    print('\n【1】★第一次出现于 10/26 及之后的行型（= 那几天上线的东西）★')
    rows = []
    for d in all_days:
        for s, c in per_day[d].items():
            if first_day(s) == d and d >= '20261026':
                rows.append((d, s, c))
    rows.sort(key=lambda x: (x[0], -x[2]))
    if not rows:
        print('    （无）')
    for d, s, c in rows[:40]:
        print('    %s  %5d 次  %s' % (d, c, s))
    print('    合计 %d 个行型' % len(rows))

    print('\n【2】最后出现于 10/25 及之前的行型（= 被删掉/替换掉的）')
    def last_day(s):
        for d in reversed(all_days):
            if per_day[d].get(s):
                return d
        return None
    gone = []
    for s in set().union(*[set(per_day[d]) for d in all_days]):
        ld = last_day(s)
        if ld and ld <= '20261025':
            gone.append((ld, s, sum(per_day[d].get(s, 0) for d in all_days)))
    gone.sort(key=lambda x: (x[0], -x[2]))
    for d, s, c in gone[:40]:
        print('    末次 %s  共 %5d 次  %s' % (d, c, s))
    print('    合计 %d 个行型' % len(gone))

    print('\n【3】只在 10/26~10/28 出现、10/29 又消失的（= 临时性改动，最可疑）')
    tmp = []
    for s in per_day['20261026']:
        if per_day['20261026'].get(s, 0) and not per_day['20261029'].get(s):
            if sum(per_day[d].get(s, 0) for d in ('20261026', '20261027', '20261028')) >= 5:
                tmp.append((s, [per_day[d].get(s, 0) for d in day_order]))
    tmp.sort(key=lambda x: -sum(x[1]))
    for s, cs in tmp[:30]:
        print('    %-70s  按日 %s' % (s[:70], cs))
    print('    合计 %d 个行型' % len(tmp))
    print('=' * 100)


if __name__ == '__main__':
    main()
