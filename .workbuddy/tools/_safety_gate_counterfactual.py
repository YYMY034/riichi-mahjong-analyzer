# -*- coding: utf-8 -*-
"""r57.96 反事实审计：守门漏闸门「本来能救下几次放铳」？

`_safety_gate_coverage.py` 只数了「闸门会介入几次」（80 次）。介入 ≠ 有用——
如果那 80 次里没有一次真的放铳，闸门就是白改排序。

本工具做反事实：
  1. 从 events（`mahjong_session_*_on_close.json`）取**我放铳**清单（口径同
     `_dealin_attrib_live.py`：`🎉 玩家N荣和` 前最后一张 `🃏 玩家M出牌`，M==my_seat）。
  2. 从 auto_debug 取每条 `[GUARD] 守门漏` + 它前面最近一张 `候选危险度全表`，
     按 `_safety_gate_coverage.py` 同一套判据算「闸门会不会介入」。
  3. 对每条「会介入」，看它之后 `WINDOW` 秒内有没有一次我放铳：
       · 有 ⇒ 闸门本来会换一张预测危险 < 阈值 的牌 ⇒ **可救**
       · 没有 ⇒ 这次介入是**白介入**（只是排序变好看）

同时给出反方向的数：这些天的放铳里，有多少次落在「守门漏 + 会介入」的决策后。

用法： python .workbuddy/tools/_safety_gate_counterfactual.py 20261030 20261031 20261101
"""
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGDIR = os.path.join(BASE, 'logs')

WINDOW = 25.0          # 秒：一次决策到放铳的最长间隔（含摸切/副露确认）

RE_LEAK = re.compile(r'\[(?P<t>[\d:\.]+)\]\s*\[GUARD\]\s*守门漏：阈值(?P<thr>\d+)'
                     r'\s*但\s*Top1\s*危险\s*(?P<d>\d+)')
RE_TABLE = re.compile(r'\[(?P<t>[\d:\.]+)\]\s*\[DEFENSE\]\s*候选危险度全表'
                      r'\(阈值(?P<thr>\d+)[^)]*\)：(?P<body>.+)')

# events 侧
RE_SEAT = re.compile(r'my_seat=(\d)')
RE_NEWROUND = re.compile(r'新局开始')
RE_DISC = re.compile(r'🃏\s*\[雀魂\]\s*玩家(\d)出牌')
RE_RON = re.compile(r'🎉\s*玩家(\d)荣和')
RE_MERON = re.compile(r'🎉\s*我荣和')
RE_METSUMO = re.compile(r'🎉\s*我自摸')


def hms2s(t):
    """'08:11:28.474' / '08:11:28' → 秒（当天内）。"""
    try:
        p = t.split(':')
        return int(p[0]) * 3600 + int(p[1]) * 60 + float(p[2])
    except Exception:
        return None


def load_dealins(day):
    """[(秒, 'HH:MM:SS', 铳张)]，只算我放铳。"""
    evs = []
    for fp in sorted(glob.glob(os.path.join(LOGDIR,
                                            'mahjong_session_%s_*_on_close.json' % day))):
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        for e in d.get('events') or []:
            msg = ((e.get('details') or {}).get('message') or '')
            ts = e.get('timestamp') or ''
            if msg:
                evs.append((ts, msg))
    evs.sort(key=lambda x: x[0])

    out = []
    seat = None
    last_disc = None
    last_tile = None
    for ts, msg in evs:
        if RE_NEWROUND.search(msg):
            seat = None
            last_disc = None
            last_tile = None
            continue
        m = RE_SEAT.search(msg)
        if m and seat is None:
            seat = int(m.group(1))
            continue
        m = RE_DISC.search(msg)
        if m:
            last_disc = int(m.group(1))
            mt = re.search(r'出牌[:：]\s*(\S+)', msg)
            last_tile = mt.group(1) if mt else '?'
            continue
        if RE_MERON.search(msg) or RE_METSUMO.search(msg):
            last_disc = None
            continue
        m = RE_RON.search(msg)
        if m and seat is not None and last_disc == seat:
            s = hms2s(ts[11:19])
            if s is not None:
                out.append((s, ts[11:19], last_tile))
            last_disc = None
    return out


def parse_gate(dbg):
    """[(秒, 'HH:MM:SS', thr, d_top, 会不会介入)]"""
    out = []
    last_table = None
    with open(dbg, 'r', encoding='utf-8', errors='replace') as f:
        for ln in f:
            m = RE_TABLE.search(ln)
            if m:
                tbl = {}
                for part in m.group('body').split():
                    mm = re.match(r'^(\S+?):(\d+)(\(Δ向听\+1\))?$', part)
                    if mm:
                        tbl[mm.group(1)] = (int(mm.group(2)), bool(mm.group(3)))
                last_table = tbl
                continue
            m = RE_LEAK.search(ln)
            if not m:
                continue
            s = hms2s(m.group('t'))
            if s is None:
                continue
            thr = int(m.group('thr'))
            d_top = int(m.group('d'))
            if last_table is None:
                fire = None                       # 无表 ⇒ 判不了
            else:
                alive = {k: v for k, v in last_table.items() if v[0] < thr}
                if not alive:
                    fire = False                  # 全 dead
                else:
                    fire = any(not v[1] for v in alive.values())
            out.append((s, m.group('t')[:8], thr, d_top, fire))
    return out


def main():
    days = sys.argv[1:] or ['20261030', '20261031', '20261101']
    tot = {'fire': 0, 'fire_hit': 0, 'nofire_hit': 0, 'dealins': 0, 'covered': 0}
    for day in days:
        dbg = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
        if not os.path.exists(dbg):
            continue
        dis = load_dealins(day)
        gates = parse_gate(dbg)
        used = set()
        fire = fire_hit = nofire_hit = 0
        for s, hhmmss, thr, d_top, f in gates:
            if f is None:
                continue
            # 这条决策之后 WINDOW 秒内的第一次我放铳
            hit = None
            for i, (ds, dhh, tile) in enumerate(dis):
                if i in used:
                    continue
                if s <= ds <= s + WINDOW:
                    hit = (i, dhh, tile)
                    break
            if f:
                fire += 1
                if hit:
                    fire_hit += 1
                    used.add(hit[0])
            else:
                if hit:
                    nofire_hit += 1
                    used.add(hit[0])
        covered = len(used)
        print('%-10s 我放铳 %2d 次 ｜ 守门漏(可判) %3d ｜ 闸门会介入 %2d '
              '⇒ 其中真的放铳 %d 次（%.0f%%）'
              % (day, len(dis), sum(1 for g in gates if g[4] is not None),
                 fire, fire_hit, (100.0 * fire_hit / fire) if fire else 0.0))
        print('%-10s   闸门不介入的守门漏里也有放铳 %d 次 ｜ '
              '被本闸门覆盖到的放铳 %d/%d'
              % ('', nofire_hit, covered, len(dis)))
        tot['fire'] += fire
        tot['fire_hit'] += fire_hit
        tot['nofire_hit'] += nofire_hit
        tot['dealins'] += len(dis)
        tot['covered'] += covered

    print('\n' + '=' * 88)
    print('合计：闸门会介入 %d 次，其中**紧跟一次放铳** %d 次 ⇒ 命中率 %.0f%%'
          % (tot['fire'], tot['fire_hit'],
             (100.0 * tot['fire_hit'] / tot['fire']) if tot['fire'] else 0.0))
    if tot['dealins']:
        print('      同期我放铳 %d 次，本闸门能覆盖 %d 次（%.0f%%）'
              % (tot['dealins'], tot['covered'],
                 100.0 * tot['covered'] / tot['dealins']))
    print('\n解读：')
    print('  · 命中率高 ⇒ 守门漏确实是放铳的直接来源，闸门值得留。')
    print('  · 命中率低（<15%）⇒ 闸门只是把排序改好看，收益可疑，')
    print('    应改走「阈值 8→7」（档7 盲区占放铳 20%）。')
    print('  · 注意 WINDOW=%ds 的口径：抓的是「这条决策之后紧接着放铳」，'
          '不区分是打出去的牌被荣和还是后续巡目。' % WINDOW)


if __name__ == '__main__':
    main()
