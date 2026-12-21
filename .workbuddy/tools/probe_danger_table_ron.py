# -*- coding: utf-8 -*-
"""危险度分数 → 实际放铳率（用工作日志的「候选危险度全表」配对）。

为什么不用 dbg_live_level_ron.py 的口径
--------------------------------------
那个脚本用的是**危险切牌警告**（只在超过提示线时才写），
所以绝大多数手牌落在「无警告」里，看不到 0~7 分的分层。
而 `[DEFENSE] 候选危险度全表(阈值8, 共N张)：5万:9 5筒:7 ...`
是**每次分析都写**的完整表 ⇒ 能给出连续刻度上的放铳率。

口径
----
· 分数：取最近一条「候选危险度全表」里这张牌的分数。
· 放铳：该次出牌后 LOOKAHEAD 秒内出现「🎉 玩家N荣和」。
· 输出：分数 → (出牌次数, 放铳次数, 放铳率)，以及 ≥K 的合并倍率。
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
RE_TABLE = re.compile(r'候选危险度全表\(阈值(\d+), 共(\d+)张\)：(.+)$')
RE_PLAY = re.compile(r'\[PLAY\] 注入出牌 (\S+)')
RE_ENTRY = re.compile(r'(\S+?):(\d+)(?:\(|$|\s)')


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
    by_score = {}          # score -> [plays, ron]
    thr_stat = {}          # threshold -> {geq: [n,ron], lt: [n,ron]}
    total_play = 0
    no_table = 0
    for lf in sorted(glob.glob('logs/auto_debug_2026102*.log')):
        day = re.search(r'(\d{8})', os.path.basename(lf)).group(1)
        ron_times = load_ron_times(day)
        events = []
        for ln in io.open(lf, encoding='utf-8', errors='ignore'):
            tm = RE_TIME.match(ln)
            if not tm:
                continue
            t = secs_of(*tm.groups())
            mt = RE_TABLE.search(ln)
            if mt:
                table = {}
                for m in RE_ENTRY.finditer(mt.group(3)):
                    try:
                        table[m.group(1)] = int(m.group(2))
                    except Exception:
                        pass
                events.append((t, 'table', (int(mt.group(1)), table)))
                continue
            mp = RE_PLAY.search(ln)
            if mp:
                events.append((t, 'play', mp.group(1)))
        events.sort(key=lambda x: x[0])

        last = None
        for t, kind, payload in events:
            if kind == 'table':
                last = payload
                continue
            tile = payload
            total_play += 1
            if not last:
                no_table += 1
                continue
            thr, table = last
            score = table.get(tile)
            if score is None:
                no_table += 1
                last = None
                continue
            ron = any(0 < rt - t <= LOOKAHEAD for rt in ron_times)
            d = by_score.setdefault(score, [0, 0])
            d[0] += 1
            if ron:
                d[1] += 1
            ts_ = thr_stat.setdefault(thr, {'geq': [0, 0], 'lt': [0, 0]})
            k = 'geq' if score >= thr else 'lt'
            ts_[k][0] += 1
            if ron:
                ts_[k][1] += 1
            last = None

    print('总出牌 %d，其中无危险度表可配 %d' % (total_play, no_table))
    print()
    print('%-6s %8s %7s %9s' % ('分数', '出牌', '放铳', '放铳率'))
    for s in sorted(by_score):
        n, r = by_score[s]
        print('%-6d %8d %7d %8.1f%%' % (s, n, r, r / max(1, n) * 100))
    print()
    print('按阈值合并：')
    for thr in sorted(thr_stat):
        g = thr_stat[thr]['geq']
        l = thr_stat[thr]['lt']
        rg = g[1] / max(1, g[0]) * 100
        rl = l[1] / max(1, l[0]) * 100
        print('  阈值%d: 达线 %d/%d=%.1f%%   未达线 %d/%d=%.1f%%   倍率 %.2f'
              % (thr, g[1], g[0], rg, l[1], l[0], rl, rg / max(0.01, rl)))


if __name__ == '__main__':
    main()
