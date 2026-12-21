# -*- coding: utf-8 -*-
"""自然实验：r56.91「做牌窗口」（2026-10-24 上线）前后的实际战绩。

数据源：logs/replay_*_game_end.json
  · 顶层有 `session_start` / `final_point` / `final_rank` / `events`；
  · ★replay 是**累积快照**★：同一 `session_start` 会有多个文件，后面的文件
    包含全部历史 ⇒ 必须先按 session_start 只保留 events 最多的那一个，
    否则和牌数会被重复累加（首版实测每局 4.2 次"我荣和"，明显是重复计数）。

指标（全部是**程序自己打出来的真实结果**，不依赖 ako / Mortal）：
  · 平均顺位（越低越好，2.5 = 完全随机）
  · 一位率 / 四位率、平均终局点数
  · 每局「我荣和+我自摸」与「别家荣和+别家自摸」的次数

⚠ 口径：时间对齐的描述统计，不是因果。作用面证据请另看
   `audit_craft_window.py`（CRAFT 定向覆盖的触发次数与向听代价）。
"""
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict

WORKDIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
FILES = sorted(glob.glob(os.path.join(WORKDIR, 'logs', 'replay_*_game_end.json')))

MY_ANCHORS = ('我荣和', '我自摸')
OTHER_ANCHORS = ('玩家1荣和', '玩家2荣和', '玩家3荣和', '玩家4荣和',
                 '玩家1自摸', '玩家2自摸', '玩家3自摸', '玩家4自摸')


def load_dedup():
    """按 session_start 去重，每个 session 只留 events 最多的文件。"""
    best = {}
    for fp in FILES:
        try:
            with open(fp, 'r', encoding='utf-8', errors='replace') as fh:
                d = json.load(fh)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        key = d.get('session_start') or os.path.basename(fp)
        n = len(d.get('events') or [])
        if key not in best or n > best[key][0]:
            best[key] = (n, fp, d)
    return best


def iter_event_lines(d):
    """从 events 里抽出可读文本行（events 元素可能是 str 也可能是 dict）。"""
    for ev in (d.get('events') or []):
        if isinstance(ev, str):
            for ln in ev.split('\n'):
                yield ln
        elif isinstance(ev, dict):
            for v in ev.values():
                if isinstance(v, str):
                    for ln in v.split('\n'):
                        yield ln


def main():
    best = load_dedup()
    print('=' * 80)
    print('r56.91 做牌窗口自然实验    文件 %d → session 去重后 %d 局'
          % (len(FILES), len(best)))
    print('=' * 80)

    per_day = defaultdict(lambda: Counter())
    for key, (n, fp, d) in best.items():
        day = (d.get('session_start') or '')[:10].replace('-', '')
        if not day:
            m = re.search(r'replay_(\d{8})_', os.path.basename(fp))
            day = m.group(1) if m else '????'
        c = per_day[day]
        c['game'] += 1
        fp_pt = d.get('final_point')
        rk = d.get('final_rank')
        if isinstance(fp_pt, (int, float)):
            c['pt'] += fp_pt
            c['pt_n'] += 1
        if isinstance(rk, int) and 1 <= rk <= 4:
            c['rank%d' % rk] += 1
        for ln in iter_event_lines(d):
            if any(a in ln for a in MY_ANCHORS):
                c['my_win'] += 1
            elif any(a in ln for a in OTHER_ANCHORS):
                c['other_win'] += 1

    hdr = ('%-9s %4s %6s %5s %5s %7s %6s %6s %7s'
           % ('日期', '局数', '均顺位', '一位', '四位', '均终局点', '我和', '被和', '和/被和'))
    print(hdr)
    print('-' * 80)

    tot = Counter()
    for day in sorted(per_day):
        c = per_day[day]
        g = max(1, c['game'])
        ranksum = sum(i * c['rank%d' % i] for i in range(1, 5))
        rankn = sum(c['rank%d' % i] for i in range(1, 5))
        avg_rank = ranksum / rankn if rankn else float('nan')
        avg_pt = c['pt'] / c['pt_n'] if c['pt_n'] else float('nan')
        ratio = c['my_win'] / max(1, c['other_win'])
        mark = '  ← r56.91 上线' if day == '20261024' else ''
        print('%-9s %4d %6.2f %5d %5d %7.0f %6d %6d %7.3f%s'
              % (day, c['game'], avg_rank, c['rank1'], c['rank4'], avg_pt,
                 c['my_win'], c['other_win'], ratio, mark))
        for k in c:
            tot[k] += c[k]

    print('-' * 80)
    ranksum = sum(i * tot['rank%d' % i] for i in range(1, 5))
    rankn = sum(tot['rank%d' % i] for i in range(1, 5))
    print('%-9s %4d %6.2f %5d %5d %7.0f %6d %6d %7.3f'
          % ('合计', tot['game'], ranksum / max(1, rankn), tot['rank1'],
             tot['rank4'], tot['pt'] / max(1, tot['pt_n']),
             tot['my_win'], tot['other_win'],
             tot['my_win'] / max(1, tot['other_win'])))

    print('\n分段（以 2026-10-24 = r56.91 做牌窗口上线为界）')
    for label, pred in (('10-24 之前 ', lambda d: d < '20261024'),
                        ('10-24 及之后', lambda d: d >= '20261024')):
        c = Counter()
        for d in per_day:
            if pred(d):
                for k in per_day[d]:
                    c[k] += per_day[d][k]
        rn = sum(c['rank%d' % i] for i in range(1, 5))
        rs = sum(i * c['rank%d' % i] for i in range(1, 5))
        print('  %s 局 %3d  均顺位 %.2f  一位率 %.0f%%  四位率 %.0f%%  '
              '均终局点 %.0f  和/被和 %.3f'
              % (label, c['game'], rs / max(1, rn),
                 100.0 * c['rank1'] / max(1, rn),
                 100.0 * c['rank4'] / max(1, rn),
                 c['pt'] / max(1, c['pt_n']),
                 c['my_win'] / max(1, c['other_win'])))

    print('\n' + '=' * 80)
    return 0


if __name__ == '__main__':
    sys.exit(main())
