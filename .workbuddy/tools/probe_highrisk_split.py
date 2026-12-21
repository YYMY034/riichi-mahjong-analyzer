# -*- coding: utf-8 -*-
"""局面高危（对手听牌率 ≥80%）时，我的放铳里有多少是「 unavoidable 」的。

判定
----
· 我已立直（`[WAIT]` 行含「我已立直」）⇒ 立直后只能摸切，
  舍牌没有选择权，放铳**不可通过策略避免**（除非拆听牌，负期望）。
· 未立直 ⇒ 有选择权，属于「可修空间」。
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


def main():
    hi_total = hi_ron = 0
    hi_riichi_total = hi_riichi_ron = 0
    hi_open_total = hi_open_ron = 0
    samples = []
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
                body = mw.group(1)
                rates = [int(x) for x in RE_TP.findall(body)]
                events.append((t, 'wait',
                               (max(rates) if rates else None,
                                '我已立直' in body)))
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
            ron = any(0 < rt - t <= LOOKAHEAD for rt in ron_times)
            if last and last[0] is not None and last[0] >= 80:
                hi_total += 1
                if ron:
                    hi_ron += 1
                if last[1]:
                    hi_riichi_total += 1
                    if ron:
                        hi_riichi_ron += 1
                else:
                    hi_open_total += 1
                    if ron:
                        hi_open_ron += 1
                        if len(samples) < 15:
                            samples.append((os.path.basename(lf)[11:19], t,
                                            payload, last[0]))
            last = None

    print('对手听牌率 >=80%% 时的出牌: %d，放铳 %d (%.1f%%)'
          % (hi_total, hi_ron, hi_ron / max(1, hi_total) * 100))
    print()
    print('  我已立直（只能摸切，不可修）: %d 次出牌，放铳 %d (%.1f%%)'
          % (hi_riichi_total, hi_riichi_ron,
             hi_riichi_ron / max(1, hi_riichi_total) * 100))
    print('  未立直（有选择权，可修）    : %d 次出牌，放铳 %d (%.1f%%)'
          % (hi_open_total, hi_open_ron,
             hi_open_ron / max(1, hi_open_total) * 100))
    print()
    print('=== 可修空间里的放铳样本 ===')
    for d, t, tile, rate in samples:
        print('  %s t=%7.1f 打 %s  (对手听牌率 %d%%)' % (d, t, tile, rate))


if __name__ == '__main__':
    main()
