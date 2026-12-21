# -*- coding: utf-8 -*-
"""【r57.34 诊断】权威和牌/放铳账本 —— 用 score_history.hules[].seat 精确区分自摸与放铳。

为什么必须重做（口径冲突）：
  · `diag_ledger.py`  按 "hule 事件 + delta 负数" 统计 ⇒ 10-27 自摸14/放铳37
  · `diag_win_points.py` 按日志文本统计        ⇒ 10-27 和牌17/放铳17
  两者都不可靠：delta 下标是否对齐 my_seat_no 存疑，日志文本会漏也会重。

本脚本的唯一真相来源：replay JSON 的 `score_history[].hules[]`：
  · 每个 hule 是一条 tag='hule' 的记录，`hules` 是列表（可能多家和/流局不算）
  · `hules[i]['seat']` = **赢家绝对座位号**
  · `delta[j]` = 座位 j 的点数变化
判据：
  · 赢家 == my_seat ⇒ 我赢了（再看有几个输家：3 家都负 = 自摸，1 家负 = 我荣和）
  · 赢家 != my_seat：
      - 我 delta < 0 且**只有我一个**负 ⇒ **我放铳**（荣和）
      - 三家都负 ⇒ 别家自摸（不算我放铳）
★kyotaku/本场 干扰★：荣和时非放铳者 delta 可能是 0 或 +1000(收供托)，
  判据必须允许"非零但为正"的人存在，只看**负的那些人里是不是只有我**。

用法：python audit_r5734_ledger.py [YYYYMMDD ...]
"""

import glob
import json
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def classify(sh, me):
    """从一条 score_history 记录判定 (kind, winner_seat, my_delta)。
    kind ∈ {'my_tsumo','my_ron','deal_in','other_tsumo','other_ron','unknown'}
    """
    delta = sh.get('delta')
    hules = sh.get('hules') or []
    if not delta or len(delta) < 4:
        return 'unknown', None, 0
    winners = [h.get('seat') for h in hules if isinstance(h.get('seat'), int)]
    my_d = delta[me]
    if not winners:
        return 'unknown', None, my_d
    w = winners[0]
    losers = [i for i in range(len(delta)) if delta[i] < 0]
    if w == me:
        # 我是赢家：三家都负 ⇒ 自摸；只有一家负 ⇒ 我荣和
        return ('my_tsumo' if len(losers) >= 3 else 'my_ron'), w, my_d
    # 我不是赢家
    if len(losers) == 1 and losers[0] == me:
        return 'deal_in', w, my_d
    if len(losers) >= 3:
        return 'other_tsumo', w, my_d
    return 'other_ron', w, my_d


def main():
    files = sorted(glob.glob(os.path.join(ROOT, 'logs', 'replay_*.json')))
    stat = defaultdict(lambda: {'n': 0, 'pts': 0, 'items': []})
    per_day = defaultdict(lambda: defaultdict(lambda: {'n': 0, 'pts': 0}))
    seat_hist = defaultdict(int)
    # ★去重必须按**全局 ts**，不能按 (文件, ts)★
    # 同一个 replay 里导出的 score_history 是**累积快照**，且不同 replay 文件
    # 会重复导出同一局 —— 首版按 (文件, ts) 去重得出"34 局 148 次和牌"
    # （每局 4.4 次），明显是同一批事件被多个文件重复计数。
    #
    # ★而且不能"先到先得"★：同一事件在不同文件里带的 `my_seat_no` 可能不同
    # （座位反解失败的那份会给出错的座位号）。先到先得等于随机挑一个座位去
    # 判自摸/放铳 ⇒ 结论随机。这里改成**按 ts 收集所有 (座位, 记录) 投票**，
    # 座位一致才计入，不一致记 conflict 并跳过。
    events = {}          # ts -> {'me': Counter, 'rec': 第一次见到的记录, 'file': ...}
    for fp in files:
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        me = d.get('my_seat_no')
        if not isinstance(me, int) or not (0 <= me < 4):
            seat_hist['待定'] += 1
            continue
        seat_hist[me] += 1
        fs = d.get('final_scores') or []
        # 座位号自校验：final_scores[me] 应等于 final_point（若存在）
        fpnt = d.get('final_point')
        if isinstance(fpnt, int) and len(fs) == 4 and fpnt != fs[me]:
            seat_hist['final_point不符'] += 1
        sh = d.get('score_history') or []
        for rec in sh:
            if rec.get('tag') != 'hule':
                continue
            key = round(rec.get('ts') or 0, 1)
            slot = events.setdefault(key, {'me': [], 'rec': rec, 'file': fp})
            slot['me'].append(me)

    import datetime
    for ts in sorted(events):
        slot = events[ts]
        mes = set(slot['me'])
        if len(mes) != 1:
            seat_hist['座位冲突(跳过)'] += 1
            continue
        me = mes.pop()
        rec = slot['rec']
        kind, w, my_d = classify(rec, me)
        if kind == 'unknown':
            continue
        stat[kind]['n'] += 1
        stat[kind]['pts'] += my_d
        stat[kind]['items'].append((os.path.basename(slot['file']), my_d, w, ts))
        try:
            day = datetime.datetime.fromtimestamp(ts).strftime('%m-%d')
        except Exception:
            day = '?'
        per_day[day][kind]['n'] += 1
        per_day[day][kind]['pts'] += my_d

    print('=' * 74)
    print(' 权威账本（replay JSON · hules[].seat 判据）')
    print('=' * 74)
    print(f'  扫描 replay 文件 {len(files)} 个；可判定座位 '
          f'{sum(v for k, v in seat_hist.items() if isinstance(k, int))} 局，'
          f'待定 {seat_hist["待定"]} 局，最终点数不符 {seat_hist["final_point不符"]} 局')
    print(f'  去重后唯一和了事件 {len(events)} 条，'
          f'座位冲突丢弃 {seat_hist["座位冲突(跳过)"]} 条')
    print()

    my_win_n = stat['my_tsumo']['n'] + stat['my_ron']['n']
    my_win_p = stat['my_tsumo']['pts'] + stat['my_ron']['pts']
    print(f'  【我】自摸 {stat["my_tsumo"]["n"]:>4} 次  合计 {stat["my_tsumo"]["pts"]:>+8}  '
          f'均 {safe_avg(stat["my_tsumo"]["pts"], stat["my_tsumo"]["n"])}')
    print(f'  【我】荣和 {stat["my_ron"]["n"]:>4} 次  合计 {stat["my_ron"]["pts"]:>+8}  '
          f'均 {safe_avg(stat["my_ron"]["pts"], stat["my_ron"]["n"])}')
    print(f'  【我】放铳 {stat["deal_in"]["n"]:>4} 次  合计 {stat["deal_in"]["pts"]:>+8}  '
          f'均 {safe_avg(stat["deal_in"]["pts"], stat["deal_in"]["n"])}')
    print(f'  ─────  和牌共 {my_win_n} 次  平均 {safe_avg(my_win_p, my_win_n)}'
          f'   ｜  放铳共 {stat["deal_in"]["n"]} 次  平均 {safe_avg(stat["deal_in"]["pts"], stat["deal_in"]["n"])}')
    print(f'  【净】{my_win_p + stat["deal_in"]["pts"]:+}'
          f'（和牌 {my_win_p:+} / 放铳 {stat["deal_in"]["pts"]:+}）')
    print(f'  参考：别家自摸 {stat["other_tsumo"]["n"]} 次（我也付钱，均 '
          f'{safe_avg(stat["other_tsumo"]["pts"], stat["other_tsumo"]["n"])}）'
          f' / 别家荣和 {stat["other_ron"]["n"]} 次')
    print()

    # 打点档位
    win_items = stat['my_tsumo']['items'] + stat['my_ron']['items']
    print('=' * 74)
    print(' 我在和牌时的打点分布')
    print('=' * 74)
    buckets = [('倍满+ ≥16000', 16000, 10 ** 9), ('跳满 12000-15999', 12000, 15999),
               ('满贯 8000-11999', 8000, 11999), ('5200-7999', 5200, 7999),
               ('3900-5199', 3900, 5199), ('≤3899', 0, 3899)]
    for name, lo, hi in buckets:
        sel = [x for x in win_items if lo <= x[1] <= hi]
        print(f'  {name:<20} {len(sel):>4} 次'
              + (f'  ({len(sel) * 100.0 / len(win_items):.1f}%)' if win_items else ''))
    print()
    print('=' * 74)
    print(' 我放铳时的失点分布')
    print('=' * 74)
    di = stat['deal_in']['items']
    for name, lo, hi in buckets:
        sel = [x for x in di if lo <= -x[1] <= hi]
        print(f'  {name:<20} {len(sel):>4} 次'
              + (f'  ({len(sel) * 100.0 / len(di):.1f}%)' if di else ''))
    print()

    print('=' * 74)
    print(' 分日')
    print('=' * 74)
    for day in sorted(per_day):
        r = per_day[day]
        w = r['my_tsumo']['n'] + r['my_ron']['n']
        wp = r['my_tsumo']['pts'] + r['my_ron']['pts']
        print(f'  {day}  和牌 {w:>3}(均{safe_avg(wp, w):>6})  放铳 {r["deal_in"]["n"]:>3}'
              f'(均{safe_avg(r["deal_in"]["pts"], r["deal_in"]["n"]):>6})'
              f'  净值 {wp + r["deal_in"]["pts"]:+}')


def safe_avg(tot, n):
    return f'{tot / n:+.0f}' if n else 'n/a'


if __name__ == '__main__':
    main()
