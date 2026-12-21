# -*- coding: utf-8 -*-
"""顺位分布统计 —— 用户的验收标准（2026-10-29 原话）：

  「我要的是排第一的比例大于第4的，排第2的大于第3的，
    总体1+2大于3+4的比例的」

即三条硬指标：
  ① 1位 > 4位
  ② 2位 > 3位
  ③ 1+2 > 3+4

数据源：`logs/replay_YYYYMMDD_HHMMSS_game_end.json` 的
`final_rank` / `final_point` / `my_seat_no` / `final_scores`。
（2026-10-21~25 那批老文件只有 events、没有结算字段，无法计入。）

用法：
  python .workbuddy/tools/rank_stats.py            # 全部
  python .workbuddy/tools/rank_stats.py 20261029   # 只看某天
  python .workbuddy/tools/rank_stats.py 5          # 只看最近 5 场
"""
import collections
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')


def load():
    rows = []
    skipped = 0
    for p in sorted(glob.glob(os.path.join(LOGS, 'replay_*_game_end.json'))):
        m = re.search(r'replay_(\d{8})_(\d{6})', os.path.basename(p))
        if not m:
            continue
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            skipped += 1
            continue
        rk, pt = d.get('final_rank'), d.get('final_point')
        if rk is None or pt is None:
            skipped += 1
            continue
        rows.append({
            'date': m.group(1),
            'time': m.group(2),
            'rank': int(rk),
            'point': int(pt),
            'seat': d.get('my_seat_no'),
            'scores': d.get('final_scores'),
            'file': os.path.basename(p),
        })
    rows.sort(key=lambda r: (r['date'], r['time']))
    return rows, skipped


def report(rows, title):
    n = len(rows)
    if not n:
        print('（无数据）')
        return None
    c = collections.Counter(r['rank'] for r in rows)
    g = {k: c.get(k, 0) for k in (1, 2, 3, 4)}
    a12, a34 = g[1] + g[2], g[3] + g[4]
    net = sum(r['point'] - 25000 for r in rows)
    avg_rank = sum(r['rank'] for r in rows) / n

    print('=' * 66)
    print(title + '    共 %d 场' % n)
    print('=' * 66)
    bar = lambda v: '█' * int(round(100.0 * v / n / 2))
    for k in (1, 2, 3, 4):
        print('  %d位  %3d  %5.1f%%  %s' % (k, g[k], 100.0 * g[k] / n, bar(g[k])))
    print()
    print('  1+2 = %d (%.1f%%)      3+4 = %d (%.1f%%)'
          % (a12, 100.0 * a12 / n, a34, 100.0 * a34 / n))
    print('  平均顺位 %.3f（理论均值 2.500，越小越好）' % avg_rank)
    print('  净收支 %+d 点（均 %+.0f/场）' % (net, net / n))
    print()
    print('  【验收标准】')
    ok = []

    def chk(name, lhs, rhs, note=''):
        good = lhs > rhs
        ok.append(good)
        print('    %s %-22s %d %s %d   %s'
              % ('✅' if good else '❌', name, lhs,
                 '>' if good else '≤', rhs, note))

    chk('① 1位 > 4位', g[1], g[4])
    chk('② 2位 > 3位', g[2], g[3])
    chk('③ 1+2 > 3+4', a12, a34)
    print('    → %s' % ('三条全达标' if all(ok)
                        else '达标 %d/3' % sum(ok)))
    return {'n': n, 'g': g, 'a12': a12, 'a34': a34,
            'avg_rank': avg_rank, 'net': net, 'ok': ok}


def by_day(rows):
    d = collections.defaultdict(list)
    for r in rows:
        d[r['date']].append(r)
    print()
    print('=' * 66)
    print('按日趋势')
    print('=' * 66)
    print('  日期        场次   1   2   3   4   1+2  3+4  均顺位   净收支')
    for k in sorted(d):
        v = d[k]
        c = collections.Counter(x['rank'] for x in v)
        n = len(v)
        net = sum(x['point'] - 25000 for x in v)
        mark = ''
        if (c.get(1, 0) > c.get(4, 0) and c.get(2, 0) > c.get(3, 0)
                and c.get(1, 0) + c.get(2, 0) > c.get(3, 0) + c.get(4, 0)):
            mark = '  ✅'
        print('  %s  %3d  %3d %3d %3d %3d  %3d  %3d   %.3f  %+7d%s'
              % (k, n, c.get(1, 0), c.get(2, 0), c.get(3, 0), c.get(4, 0),
                 c.get(1, 0) + c.get(2, 0), c.get(3, 0) + c.get(4, 0),
                 sum(x['rank'] for x in v) / n, net, mark))


def main():
    rows, skipped = load()
    arg = sys.argv[1] if len(sys.argv) > 1 else ''
    if arg.isdigit() and len(arg) == 8:
        rows = [r for r in rows if r['date'] == arg]
        title = '顺位分布（%s）' % arg
    elif arg.isdigit():
        rows = rows[-int(arg):]
        title = '顺位分布（最近 %s 场）' % arg
    else:
        title = '顺位分布（全部可解析场次）'
    report(rows, title)
    if not (arg.isdigit() and len(arg) == 8):
        by_day(rows)
    if skipped:
        print()
        print('注：%d 个 replay 文件没有结算字段（2026-10-21~25 那批只有 events），未计入。'
              % skipped)


if __name__ == '__main__':
    main()
