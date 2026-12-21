# -*- coding: utf-8 -*-
"""权威账本：逐局统计「我」的和牌 / 放铳 / 被自摸，按点数归因。

口径（唯一）：
  取所有 logs/replay_*.json 的 score_history，按 ts 去重（多个 replay
  会互相包含同一局），只看 tag=='hule' 的事件：
    · 某个 seat 的 delta > 0 且我 seat 的 delta < 0     ⇒ 我放铳
    · 某个 seat 的 delta > 0 且我 seat 的 delta > 0     ⇒ 我自摸
    · 我 delta == 0 而别人有正/负                           ⇒ 我没参与
    · 三家都负、只有一家正且 delta 均分（自摸摊分）        ⇒ 我可能被自摸

输出：按日期汇总的和牌/放铳/被自摸次数与点数，以及点数分档。
"""
import os, sys, io, json, glob
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')


def load_all():
    seen = {}
    for p in sorted(glob.glob(os.path.join(ROOT, 'logs', 'replay_*_game_end.json'))):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        my = d.get('my_seat_no')
        for g in (d.get('score_history') or []):
            if g.get('tag') != 'hule':
                continue
            ts = g.get('ts')
            if ts is None:
                continue
            key = round(float(ts), 2)
            if key in seen:
                continue
            seen[key] = (my, g)
    return seen


def classify(my, g):
    delta = g.get('delta') or []
    if my is None or not (0 <= my < len(delta)):
        return None
    mine = delta[my]
    others = [d for i, d in enumerate(delta) if i != my]
    pos = [d for d in others if d > 0]
    neg = [d for d in others if d < 0]
    if mine > 0 and not pos:
        return ('自摸', mine)
    if mine > 0 and pos:
        return ('和牌?', mine)     # 罕见：多人变化
    if mine < 0 and pos:
        return ('放铳', -mine)
    if mine < 0 and not pos:
        return ('被自摸', -mine)
    if mine == 0:
        return ('未参与', 0)
    return None


def bucket(v):
    for lo, hi, name in ((0, 1500, '<1500'), (1500, 2500, '1500-2499'),
                         (2500, 4000, '2500-3999'), (4000, 6000, '4000-5999'),
                         (6000, 8000, '6000-7999'), (8000, 12000, '满贯8-12k'),
                         (12000, 18000, '跳满12-18k'),
                         (18000, 99999, '倍满+')):
        if lo <= v < hi:
            return name
    return '?'


def main():
    seen = load_all()
    print('去重后 hule 事件 %d 条' % len(seen))
    by_day = defaultdict(lambda: defaultdict(int))
    vals = defaultdict(list)
    for ts, (my, g) in sorted(seen.items()):
        import datetime
        day = datetime.datetime.fromtimestamp(float(ts)).strftime('%m-%d')
        r = classify(my, g)
        if not r:
            continue
        kind, v = r
        by_day[day][kind] += 1
        by_day[day][kind + '_pts'] += v
        vals[(day, kind)].append(v)

    for day in sorted(by_day):
        d = by_day[day]
        print('\n===== %s =====' % day)
        net = 0
        for kind in ('自摸', '和牌?', '放铳', '被自摸'):
            n = d.get(kind, 0)
            if not n:
                continue
            pts = d.get(kind + '_pts', 0)
            sign = 1 if kind in ('自摸', '和牌?') else -1
            net += sign * pts
            print('  %-6s %2d 次  合计 %+7d  平均 %5d'
                  % (kind, n, sign * pts, pts // n))
        print('  ── 净值 %+d' % net)
        for kind in ('自摸', '和牌?', '放铳', '被自摸'):
            v = vals.get((day, kind))
            if not v:
                continue
            c = Counter(bucket(x) for x in v)
            print('    %s 点数档：%s' % (kind, dict(c)))


if __name__ == '__main__':
    main()
