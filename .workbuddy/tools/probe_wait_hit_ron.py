# -*- coding: utf-8 -*-
"""读牌榜命中 vs 实际放铳：为「12% 档线」找真实刻度。

口径
----
· 命中：注入出牌的那张牌，出现在最近一条 [WAIT] 的「要」列表里。
· 放铳：该次出牌后 LOOKAHEAD 秒内出现「🎉 玩家N荣和」。
  荣和事件来自 **回放 events**（工作日志里不写和牌行），
  按「同日期 + HH:MM:SS」与工作日志对齐。
· 分组：命中且份额 <12% / 命中且份额 >=12% / 未命中 / 无参照。

用法
----
    python probe_wait_hit_ron.py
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
RE_WAIT = re.compile(r'\[WAIT\] .*?要: (.+)$')
RE_PLAY = re.compile(r'\[PLAY\] 注入出牌 (\S+)')
RE_SHARE = re.compile(r'([0-9]|[东南西北白发中])[万筒条]?\s*(\d+)%')


def secs_of(h, m, s, frac='0'):
    return int(h) * 3600 + int(m) * 60 + int(s) + int((frac + '000')[:3]) / 1000.0


def load_ron_times(day):
    """从该日所有回放里取「玩家N荣和」的时间点（秒），去重。"""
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
            if 'T' not in ts:
                continue
            hh, mm, ss = ts[11:19].split(':')
            out.add(secs_of(hh, mm, ss))
    return out


def run():
    groups = {k: [0, 0, []] for k in
              ('hit_lt12', 'hit_ge12', 'hit_lt8', 'hit_8_11', 'miss', 'nowait')}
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
                events.append((t, 'wait', mw.group(1)))
                continue
            mp = RE_PLAY.search(ln)
            if mp:
                events.append((t, 'play', mp.group(1)))
        events.sort(key=lambda x: x[0])

        last_wait = None
        for t, kind, payload in events:
            if kind == 'wait':
                last_wait = (t, payload)
                continue
            tile = payload
            ron = any(0 < rt - t <= LOOKAHEAD for rt in ron_times)
            share = None
            if not last_wait:
                key = 'nowait'
            elif tile not in last_wait[1]:
                key = 'miss'
            else:
                for m in RE_SHARE.finditer(last_wait[1]):
                    if m.group(1) == tile[0]:
                        share = int(m.group(2))
                        break
                if share is None:
                    key = 'miss'
                elif share >= 12:
                    key = 'hit_ge12'
                else:
                    key = 'hit_lt12'
            g = groups[key]
            g[0] += 1
            if ron:
                g[1] += 1
                g[2].append((os.path.basename(lf)[11:19], t, tile, share))
            if share is not None:
                sub = 'hit_lt8' if share < 8 else 'hit_8_11'
                g2 = groups[sub]
                g2[0] += 1
                if ron:
                    g2[1] += 1
                    g2[2].append((os.path.basename(lf)[11:19], t, tile, share))
            last_wait = None
    return groups


def main():
    groups = run()
    print('%-12s %7s %6s %9s' % ('组', '出牌', '放铳', '放铳率'))
    for k in ('hit_lt8', 'hit_8_11', 'hit_ge12', 'miss', 'nowait'):
        n, r, _ = groups[k]
        print('%-12s %7d %6d %8.1f%%' % (k, n, r, r / max(1, n) * 100))
    print()
    for k in ('hit_lt8', 'hit_8_11', 'hit_ge12'):
        n, r, rows = groups[k]
        if not r:
            continue
        print('=== %s 实际放铳 %d 次 ===' % (k, r))
        for d, t, tile, share in rows[:15]:
            print('  %s  t=%7.1f  打 %s  份额 %s%%' % (d, t, tile, share))
        print()


if __name__ == '__main__':
    main()
