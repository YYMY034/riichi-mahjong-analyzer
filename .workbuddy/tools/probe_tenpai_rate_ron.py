# -*- coding: utf-8 -*-
"""局面级信号 → 放铳率：验证「对手听牌率」是否比单张牌危险度更可靠。

背景
----
`probe_danger_table_ron.py` 发现单张牌危险度的**可配样本只有 1.4%**
（「候选危险度全表」不是每巡都写），而 `dbg_live_level_ron.py` 显示
97.7% 的手牌落在「无警告」区、放铳率 0.6% —— 基率问题：
**放铳的绝对量集中在低分区，因为低分区的牌基数巨大。**

所以换个问法：不看单张牌，看**局面**。
`[WAIT]` 行里的「上家听牌率97%」是 Akagi 统计表给出的对手听牌概率，
它是**局面级**的，不受单张牌刻度影响。

本脚本统计：出牌前「全场最高听牌率」落在哪一档，实际放铳率多少。
"""
import glob
import io
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

LOOKAHEAD = 8.0

RE_TIME = re.compile(r'^\[(\d\d):(\d\d):(\d\d)\.(\d+)\]')
RE_WAIT = re.compile(r'\[WAIT\] (.+)$')
RE_TP = re.compile(r'听牌率(\d+)%')
RE_PLAY = re.compile(r'\[PLAY\] 注入出牌 (\S+)')

BUCKETS = [(0, 40), (40, 60), (60, 80), (80, 95), (95, 101)]


def secs_of(h, m, s, frac='0'):
    return int(h) * 3600 + int(m) * 60 + int(s) + int((frac + '000')[:3]) / 1000.0


def load_ron_times(day):
    out = set()
    for f in glob.glob('logs/replay_%s_*.json' % day):
        try:
            d = json.load(io.open(f, encoding='utf-8'))
        except Exception:
            continue
        for e in (d.get('events') or []):
            m = (e.get('details') or {}).get('message') or ''
            if not re.match(r'🎉 玩家\d(荣和|自摸)', m):
                continue
            ts = e.get('timestamp') or ''
            if 'T' in ts:
                out.add(secs_of(*ts[11:19].split(':')))
    return out


def bucket_of(v):
    for lo, hi in BUCKETS:
        if lo <= v < hi:
            return '%d~%d' % (lo, min(hi, 100))
    return '?'


def main():
    stat = {b: [0, 0] for b in ('%d~%d' % (lo, min(hi, 100)) for lo, hi in BUCKETS)}
    stat['无数据'] = [0, 0]
    tot = 0
    for lf in sorted(glob.glob('logs/auto_debug_2026102*.log')):
        day = re.search(r'(\d{8})', os.path.basename(lf)).group(1)
        ron_times = load_ron_times(day)
        events = []
        for ln in io.open(lf, encoding='utf-8', errors='ignore'):
            tm = RE_TIME.match(ln)
            if not tm:
                continue
            t = secs_of(*tm.groups())
            mw = RE_WAIT.search(ln)
            if mw:
                rates = [int(x) for x in RE_TP.findall(mw.group(1))]
                events.append((t, 'wait', max(rates) if rates else None))
                continue
            mp = RE_PLAY.search(ln)
            if mp:
                events.append((t, 'play', mp.group(1)))
        events.sort(key=lambda x: x[0])

        last = None
        for t, kind, payload in events:
            if kind == 'wait':
                last = payload
                continue
            tot += 1
            ron = any(0 < rt - t <= LOOKAHEAD for rt in ron_times)
            key = bucket_of(last) if last is not None else '无数据'
            stat[key][0] += 1
            if ron:
                stat[key][1] += 1
            last = None

    print('总出牌 %d' % tot)
    print()
    print('%-10s %8s %7s %9s' % ('最高听牌率', '出牌', '放铳', '放铳率'))
    for k in ['%d~%d' % (lo, min(hi, 100)) for lo, hi in BUCKETS] + ['无数据']:
        n, r = stat[k]
        if not n:
            continue
        print('%-10s %8d %7d %8.1f%%' % (k, n, r, r / max(1, n) * 100))


if __name__ == '__main__':
    main()
