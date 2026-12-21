# -*- coding: utf-8 -*-
"""放铳归因：把「实际放铳的那张牌」和「当时 [WAIT] 预测表」对齐

问题
────
用户：「最近都没怎么赢，不是运气，是机会没把握住」。
前面 diag_r5752_rounds.py 已证明：漏和 0、立直转化 62%、放铳率只有公平值的
43% —— 机会本身没丢。那剩下的只能问一句：**放铳的那张牌，引擎当时知不知
道它危险？**

判据
────
auto_debug 里每次出牌前都会打一张 [WAIT] 表：
    [WAIT] 上家要: 4万6%·3条1% ｜ 对家要: 6条4% ｜ 下家要: 4万6%
以及真正注入的那张：
    [PLAY] 注入出牌 5条 → 5s（摸切声明=False, seq=...）
把「我方打出的牌」按 ±WINDOW 秒与 replay 里「放铳的那次出牌」对齐，
然后比较：
    · 放铳组的「该牌在 WAIT 表里的最高概率」
    · 全部出牌组的同一指标
若两组分布无差别 ⇒ 引擎事前没有更多信息 ⇒ 归运气；
若放铳组显著偏高 ⇒ 引擎知道危险还打 ⇒ 可修。

★口径坑★
1. `[WAIT]` 是**出牌之后**打出来的（在「落地确认」之后）。所以要取「该次
   注入出牌之前**最后一条** [WAIT]」，不能取之后。
2. 同一张牌名在 [WAIT] 与 [PLAY] 里写法一致（`4万` / `3条`），可直接比；
   不要拿 wire 编码（`5s`）去比。
3. `(预测表为空)` 表示三家都没给结论 ⇒ 记 None，**不能当 0%**（混桶会读出
   假的"低危"结论）。

用法
────
  python diag_r5752_deal.py                 # 全量
  python diag_r5752_deal.py --since 20261027
  python diag_r5752_deal.py --list          # 逐条列出放铳现场
"""
import os
import re
import sys
import glob
import json
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LOG_DIR = os.path.join(ROOT, 'logs')

WINDOW = 15.0          # 秒：注入出牌 与 实际出牌 的最大时间差

RE_TS = re.compile(r'^\[(\d{2}):(\d{2}):(\d{2})\.(\d{3})\]')
RE_WAIT = re.compile(r'\[WAIT\]\s*\[WAIT\]\s*(.+)$')
RE_WHICH = re.compile(r'(上家|对家|下家)要:\s*([^｜]+)')
RE_TILEP = re.compile(r'(\d[万筒条]|[东南西北白发中])(\d+(?:\.\d+)?)%')
RE_PLAY = re.compile(r'\[PLAY\] 注入出牌\s*(\S+?)\s*→')
RE_D = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (\S+)')
RE_INJ = re.compile(r'🤖 自动出牌：(\S+?)(?:（摸切）)?\s*已注入')
RE_H = re.compile(r'🎉 (我|玩家(\d))(荣和|自摸)')


def sec(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def parse_auto(path):
    """返回 [(t, 'play', tile)] 与 [(t, 'wait', {tile: pct})]，按时间排序。"""
    evs = []
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            for line in f:
                mt = RE_TS.match(line)
                if not mt:
                    continue
                t = sec(*mt.groups())
                mp = RE_PLAY.search(line)
                if mp:
                    evs.append((t, 'play', mp.group(1)))
                    continue
                mw = RE_WAIT.search(line)
                if mw:
                    body = mw.group(1)
                    if '预测表为空' in body:
                        evs.append((t, 'wait', None))
                        continue
                    tab = {}
                    for who, seg in RE_WHICH.findall(body):
                        for tile, p in RE_TILEP.findall(seg):
                            tab[tile] = max(tab.get(tile, 0.0), float(p))
                    evs.append((t, 'wait', tab or None))
    except Exception:
        return []
    evs.sort(key=lambda x: x[0])
    return evs


def my_discards_with_deal(replay):
    """返回 (放铳列表, 全部我方出牌列表)，元素为 (hh:mm:ss 秒, tile)。"""
    out_deal, out_all = [], []
    try:
        with open(replay, 'r', encoding='utf-8', errors='replace') as f:
            d = json.load(f)
    except Exception:
        return out_deal, out_all
    evs = []
    for e in d.get('events') or []:
        ts = e.get('timestamp') or ''
        if len(ts) < 19:
            continue
        evs.append((ts[11:19], (e.get('details') or {}).get('message') or ''))
    pend = None
    last = None
    for hms, m in evs:
        mi = RE_INJ.search(m)
        if mi:
            pend = mi.group(1)
            continue
        md = RE_D.search(m)
        if md:
            t = md.group(2)
            mine = (pend is not None and t == pend)
            if mine:
                pend = None
                h, mi2, s = hms.split(':')
                rec = (int(h) * 3600 + int(mi2) * 60 + int(s), t)
                out_all.append(rec)
                last = rec
            else:
                last = None
            continue
        mh = RE_H.search(m)
        if mh and mh.group(3) == '荣和' and last is not None:
            out_deal.append(last)
            last = None
    return out_deal, out_all


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--since', default='')
    ap.add_argument('--list', action='store_true')
    a = ap.parse_args()

    # 1. auto_debug 的 play / wait 时间线（按天）
    timeline = {}
    for p in sorted(glob.glob(os.path.join(LOG_DIR, 'auto_debug_*.log'))):
        day = os.path.basename(p)[11:19]
        if a.since and day < a.since:
            continue
        timeline[day] = parse_auto(p)

    # 2. replay 的我方出牌 + 放铳
    dealt, alls = [], []
    for p in sorted(glob.glob(os.path.join(LOG_DIR, 'replay_*_game_end.json'))):
        day = os.path.basename(p)[7:15]
        if a.since and day < a.since:
            continue
        dd, aa = my_discards_with_deal(p)
        dealt += [(day, t, tile) for t, tile in dd]
        alls += [(day, t, tile) for t, tile in aa]

    # 去重（同一出牌会出现在多份累积快照里）
    def dedup(seq):
        seen, out = set(), []
        for day, t, tile in seq:
            k = (day, t, tile)
            if k in seen:
                continue
            seen.add(k)
            out.append((day, t, tile))
        return out
    dealt, alls = dedup(dealt), dedup(alls)

    # 3. 给每次出牌打「事前危险分」
    def score(day, t, tile):
        evs = timeline.get(day) or []
        best = None
        for te, kind, payload in evs:
            if te > t:
                break
            if kind == 'wait' and t - te <= 120:
                best = payload
        if best is None:
            return None
        return best.get(tile, 0.0)

    ds = [(d, t, tile, score(d, t, tile)) for d, t, tile in dealt]
    as_ = [(d, t, tile, score(d, t, tile)) for d, t, tile in alls]

    def stats(rows, label):
        v = [r[3] for r in rows if r[3] is not None]
        none = sum(1 for r in rows if r[3] is None)
        if not v:
            print('  %-12s 无有效样本（None=%d）' % (label, none))
            return
        v.sort()
        n = len(v)
        hit = sum(1 for x in v if x > 0)
        print('  %-12s n=%-5d None=%-4d 上榜率 %5.1f%%  均值 %5.2f%%  '
              '中位 %5.2f%%  P90 %5.2f%%' %
              (label, n, none, 100.0 * hit / n, sum(v) / n,
               v[n // 2], v[int(n * 0.9) if n else 0]))

    print('== 放铳组 vs 全部出牌组：该牌在事前 [WAIT] 表里的最高概率 ==')
    stats(as_, '全部出牌')
    stats(ds, '放铳出牌')

    if a.list and ds:
        print()
        print('== 放铳现场（%d 条）==' % len(ds))
        for d, t, tile, p in sorted(ds, key=lambda x: x[1]):
            hh = '%02d:%02d:%02d' % (t // 3600, t % 3600 // 60, t % 60)
            print('  %s %s  打 %-3s  事前危险 %s' %
                  (d, hh, tile, '无预测表' if p is None else '%.0f%%' % p))
    return 0


if __name__ == '__main__':
    sys.exit(main())
