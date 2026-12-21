# -*- coding: utf-8 -*-
"""audit_ledger_dedup.py —— 全局去重台账（r57.68）。

★本工具要解决的是本轮最严重的一个口径错误★
------------------------------------------------
`logs/replay_*_game_end.json` 是**整会话累积导出**的：
同一个 `session_start` 会被反复导出成多个文件，越晚的文件含越多场次
（例：`session_start=2026-10-21T10:02:55` 有 6 个文件，`match_start`
依次是 1,2,3,4,5,6，最后一个含 29 个 new_round）。

`logs/result_metrics.csv` 是**逐行 = 逐 new_round 事件**生成的，
**没有按会话去重** ⇒ 2367 行里
  · 真实局数（每会话取最大那份文件）= **748**
  · 重复冗余 = 1619 行（3.16 倍）
  · `result_metrics_r5764_bak.csv` 只有 1378 行（统计到 10/25 停更），
    恰好也是同样问题。

⇒ 之前所有"按行数"算出来的比例（和了率/放铳率/份额/平均得点）
   只要它不是"同一局被重复计入且重复次数与版本无关"的纯粹比例，
   就有被重复计权带偏的风险。
   **按天/按版本的对比尤其危险**：10/26~10/29 的会话更长、导出的文件更多，
   于是同一个真实局被计入的次数比 10/21 更多（实测 10/26 那条会话 62 局
   被摊到 12 个文件里，累计出现 405 次；10/21 的首个会话 7 局只出现 7 次）。
   这**天然会放大后段的天数权重**，与"下滑"方向同向 —— 必须去重后再看。

去重规则
--------
对每个 `session_start`：
  1. 取该会话内 `new_round` 数最多的那个文件作为"母本"；
  2. 该文件的 场(0..k) 全部保留；
  3. 同会话其它文件的场**全部丢弃**（它们都是母本的前缀）。
为什么不是"取每场第一次出现"：同一场在多个文件里内容一致（累积复制），
取最大文件最省事且不会漏——母本按定义包含该会话全部场次。

用法：
  python audit_ledger_dedup.py            # 打印去重报告
  python audit_ledger_dedup.py --write    # 额外写出 logs/result_metrics_dedup.csv
"""
from __future__ import annotations

import csv
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding='utf-8')

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS = os.path.join(ROOT, 'logs')
OUT = os.path.join(LOGS, 'result_metrics_dedup.csv')


def day_of(name):
    m = re.search(r'replay_\d{4}(\d{2})(\d{2})_', name or '')
    return '%s-%s' % (m.group(1), m.group(2)) if m else '??-??'


def session_map():
    """→ {文件名: (session_start, export_time, new_round 数, match_start 数)}"""
    info = {}
    for p in sorted(glob.glob(os.path.join(LOGS, 'replay_*_game_end.json'))):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception as ex:                      # noqa: BLE001
            print('[skip] %s: %s' % (os.path.basename(p), ex))
            continue
        msgs = [((e.get('details') or {}).get('message') or '')
                for e in (d.get('events') or [])]
        info[os.path.basename(p)] = (
            d.get('session_start') or '',
            d.get('export_time') or '',
            sum(1 for m in msgs if 'ActionNewRound -> new_round' in m),
            sum(1 for m in msgs if 'match_start' in m),
        )
    return info


def dedup():
    """→ (保留的 (file, match_idx) 集合, 每个 session 的信息)"""
    info = session_map()
    by_sess = defaultdict(list)
    for fn, (ss, et, nr, nm) in info.items():
        by_sess[ss].append((nr, et, fn, nm))

    keep, sess_report = set(), []
    for ss, items in by_sess.items():
        items.sort(key=lambda x: (x[0], x[1]))       # 以 new_round 数最大者为准
        nr, et, fn, nm = items[-1]
        keep |= {(fn, str(i)) for i in range(nm)}
        sess_report.append({
            'session': ss, 'files': len(items), 'mother': fn,
            'matches': nm, 'rounds': nr,
            'dup_rounds': sum(x[0] for x in items) - nr,
            'day': day_of(fn),
        })
    sess_report.sort(key=lambda x: (x['session'], x['mother']))
    return keep, sess_report


def main():
    rows = list(csv.DictReader(open(os.path.join(LOGS, 'result_metrics.csv'),
                                   encoding='utf-8-sig')))
    keep, rep = dedup()
    kept_rows = [r for r in rows if (r['source'], r.get('match_idx', '')) in keep]

    print('=' * 96)
    print('A. 会话累积链（%d 个文件 → %d 个真实会话）' % (
        sum(1 + 0 for _ in rep), len(rep)))
    print('=' * 96)
    print('%6s %6s %4s %4s %7s %8s  %s' % ('日', '会话', '文件', '场', '局', '被重复局', '母本文件'))
    tot_dup = 0
    for s in rep:
        tot_dup += s['dup_rounds']
        print('%6s %6s %4d %4d %7d %8d  %s' % (
            s['day'], s['session'][5:16], s['files'], s['matches'],
            s['rounds'], s['dup_rounds'], s['mother'][:44]))
    print('  ---- 合计：真实局 %d，被重复 %d 局，膨胀 %.2f 倍' % (
        sum(s['rounds'] for s in rep), tot_dup,
        (sum(s['rounds'] for s in rep) + tot_dup) / max(1, sum(s['rounds'] for s in rep))))

    print()
    print('=' * 96)
    print('B. 逐日：CSV 行数 vs 去重后真实局数（★这一列以前全部虚高★）')
    print('=' * 96)
    raw = Counter()
    for r in rows:
        raw[day_of(r['source'])] += 1
    ded = Counter()
    for r in kept_rows:
        ded[day_of(r['source'])] += 1
    print('%8s %8s %8s %8s' % ('日', 'CSV行', '真实局', '膨胀'))
    for d in sorted(raw):
        print('%8s %8d %8d %8.2f' % (d, raw[d], ded[d], raw[d] / max(1, ded[d])))
    print('%8s %8d %8d %8.2f' % ('合计', sum(raw.values()), sum(ded.values()),
                                 sum(raw.values()) / max(1, sum(ded.values()))))

    print()
    print('=' * 96)
    print('C. 去重后的逐日份额（公平值 25%）★这才是能拿去下结论的数★')
    print('=' * 96)
    WINS = ('me_ron', 'me_tsumo')
    OTH = ('other_ron', 'other_tsumo', 'me_deal_in')
    print('%8s %5s %6s %6s %9s %7s %7s' % ('日', '局', '我和', '他家', '份额%', '放铳%', '荒%'))
    for d in sorted({day_of(r['source']) for r in kept_rows}):
        rs = [r for r in kept_rows if day_of(r['source']) == d]
        w = sum(1 for r in rs if r['res'] in WINS)
        o = sum(1 for r in rs if r['res'] in OTH)
        dl = sum(1 for r in rs if r['res'] == 'me_deal_in')
        ry = sum(1 for r in rs if r['res'] == 'ryukyoku')
        print('%8s %5d %6d %6d %9.2f %7.2f %7.2f' % (
            d, len(rs), w, o, 100.0 * w / max(1, w + o),
            100.0 * dl / max(1, len(rs)), 100.0 * ry / max(1, len(rs))))

    if '--write' in sys.argv:
        cols = list(rows[0].keys())
        with open(OUT, 'w', encoding='utf-8-sig', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(kept_rows)
        print('\n[写出] %s  (%d 行)' % (os.path.relpath(OUT, ROOT), len(kept_rows)))


if __name__ == '__main__':
    main()
