# -*- coding: utf-8 -*-
"""【r58.17 诊断】我的 1~2 番小和，当时**有没有别的选择**？

## 动机（用户 2026-11-02 23:10「为什么我胡的番就这么小呢」）

全量 replay 实测（1593 次我和了）：
    我   平均 3.04 番 / 1 番占 17% / >=6 番 6.2%
    别家 平均 3.74 番 / 1 番占  7% / >=6 番 12.1%
立直和了 892 次平均 3.76 番；默听（未立直）和了 701 次平均 **2.12** 番。
1 番和了 273 次里 **206 次(75%) 只靠一个役牌**。

代码出处：`_maybe_auto_hu` 的 docstring 原话
    「能胡不胡只会亏（立直棒/顺位/听牌金），**无需打点权衡**」
⇒ 打点这个量**完全没进决策**（纪律 #28 的第①问：没进评分）。

## 但改之前必须先确认：不打这手，真的能等来大牌吗？

**不能只看"默听 2.12 番 vs 立直 3.76 番"** —— 那是选择偏差：
能立直的手本来就好形/有打点，被迫默听的手往往本来就没救。

所以本脚本只做**描述性**统计，按"当时手里还有没有别的出路"分层：
  · 这一手之前，服务器给过我立直权限吗？（给了但没立 = 主动放弃）
  · 牌山还剩多少？（越早越值得等）
  · 是荣和还是自摸？（荣和不打 = 这张就过了；自摸不打 = 少 1 番但还在听）

分层输出「1~2 番小和」在各类情形下的占比，用来决定
`WAIT_FOR_BIG` 的生效条件该写多严。

**只读，不改任何源码/配置。**
"""

import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')

RE_MINE = re.compile(r'🎉 我(?:荣和|自摸) (\d+)番(\d+)?符')
RE_LEFTP = re.compile(r'剩余牌: (\d+)')
RE_RIICHI_PERM = re.compile(r'服务器允许的操作:.*立直')
RE_REACH_ON = re.compile(r'reach=True|立直已生效')
RE_YAKU = re.compile(r'[：:]\s*(.+?)（本地推断）')
RE_HAN = re.compile(r'(\d+)番')


def hms2s(s):
    h, m, sec = s.split(':')
    return int(h) * 3600 + int(m) * 60 + float(sec)


def msg(e):
    d = e.get('details') or {}
    return str(d.get('message') or '') if isinstance(d, dict) else ''


def analyze(f):
    """返回每条「我和了」的记录 + 它之前的立直机会信息。"""
    try:
        d = json.load(open(f, encoding='utf-8'))
    except Exception:
        return []
    evs = d.get('events') or []
    cur_left = None
    # 记录每一次立直权限出现（时刻），以及是否真的宣告
    perm_ts = []          # [(秒, 后来是否宣告)]
    rows = []
    for i, e in enumerate(evs):
        m = msg(e)
        ml = RE_LEFTP.search(m)
        if ml:
            cur_left = int(ml.group(1))
        if RE_RIICHI_PERM.search(m):
            t0 = hms2s((e.get('timestamp') or '')[11:19])
            declared = False
            for j in range(i + 1, min(i + 60, len(evs))):
                tj = hms2s((evs[j].get('timestamp') or '')[11:19])
                if tj - t0 > 12:
                    break
                if RE_REACH_ON.search(msg(evs[j])):
                    declared = True
                    break
            perm_ts.append((t0, declared, cur_left))
        mm = RE_MINE.search(m)
        if not mm:
            continue
        t = hms2s((e.get('timestamp') or '')[11:19])
        han = int(mm.group(1))
        is_zimo = '自摸' in m
        has_riichi = '立直' in m
        yk = RE_YAKU.search(m)
        yaku = yk.group(1) if yk else ''
        # 本手之前 40 秒内的立直权限（"我刚有机会立"）
        recent = [p for p in perm_ts if 0 <= t - p[0] <= 40]
        rows.append({
            'day': os.path.basename(f)[7:15],
            't': (e.get('timestamp') or '')[11:19],
            'han': han, 'zimo': is_zimo, 'riichi': has_riichi,
            'yaku': yaku, 'left': cur_left,
            'perm_recent': len(recent),
            'perm_declined': sum(1 for p in recent if not p[1]),
        })
    return rows


def main():
    files = sorted(glob.glob(os.path.join(LOGS, 'replay_*_game_end.json')))
    rows = []
    for f in files:
        rows.extend(analyze(f))
    if not rows:
        print('没数据')
        return 1
    # 去重（同一 session 的 replay 是累积快照，见 MEMORY 铁律 #1）
    seen = set()
    uniq = []
    for r in rows:
        k = (r['day'], r['t'], r['han'], r['zimo'])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(r)
    rows = uniq

    print('=' * 86)
    print(' 我的和了 · 小和（1~2番）当时有没有别的出路')
    print('=' * 86)
    print(' 去重后 %d 条' % len(rows))

    small = [r for r in rows if r['han'] <= 2]
    big = [r for r in rows if r['han'] > 2]
    print(' 1~2番 %d (%.0f%%)   /   >=3番 %d' %
          (len(small), 100.0 * len(small) / len(rows), len(big)))

    print('\n--- 按"这一手之前 40 秒内有没有放弃过立直机会"分层 ---')
    for lb, pred in (('放弃过立直机会', lambda r: r['perm_declined'] > 0),
                     ('没有立直机会', lambda r: r['perm_declined'] == 0)):
        sub = [r for r in small if pred(r)]
        if not sub:
            print('  %s: 0 条' % lb)
            continue
        print('  %s: %d 条 (占小和 %.0f%%)' %
              (lb, len(sub), 100.0 * len(sub) / len(small)))
        # 这些手当时牌山还剩多少
        ls = [r['left'] for r in sub if r['left'] is not None]
        if ls:
            ls.sort()
            print('     当时牌山剩余: 中位 %d ／ <=25 张占 %.0f%%'
                  % (ls[len(ls) // 2], 100.0 * sum(1 for x in ls if x <= 25) / len(ls)))

    print('\n--- 小和按番种构成 ---')
    import collections
    c = collections.Counter()
    for r in small:
        key = ('自摸' if r['zimo'] else '荣和') + '｜' + (
            '立直' if r['riichi'] else '默听')
        c[key] += 1
    for k, v in c.most_common():
        print('  %-14s %4d (%.0f%%)' % (k, v, 100.0 * v / len(small)))

    print('\n--- 小和按牌山剩余分层（越早越"亏"）---')
    buck = collections.Counter()
    for r in small:
        L = r['left']
        if L is None:
            buck['未知'] += 1
        elif L > 40:
            buck['序盘>40'] += 1
        elif L > 25:
            buck['中盘26-40'] += 1
        elif L > 13:
            buck['晚盘14-25'] += 1
        else:
            buck['终盘<=13'] += 1
    for k in ('序盘>40', '中盘26-40', '晚盘14-25', '终盘<=13', '未知'):
        if buck[k]:
            print('  %-12s %4d (%.0f%%)' % (k, buck[k],
                                            100.0 * buck[k] / len(small)))

    print('\n--- 大和（>=3番）对照：牌山剩余分布 ---')
    b2 = collections.Counter()
    for r in big:
        L = r['left']
        if L is None:
            b2['未知'] += 1
        elif L > 40:
            b2['序盘>40'] += 1
        elif L > 25:
            b2['中盘26-40'] += 1
        elif L > 13:
            b2['晚盘14-25'] += 1
        else:
            b2['终盘<=13'] += 1
    for k in ('序盘>40', '中盘26-40', '晚盘14-25', '终盘<=13', '未知'):
        if b2[k]:
            print('  %-12s %4d (%.0f%%)' % (k, b2[k],
                                            100.0 * b2[k] / len(big)))

    print('\n' + '=' * 86)
    print(' 只读诊断，不改任何东西。样本 <30 的分项不当定案（MEMORY 测量学）。')
    print('=' * 86)
    return 0


if __name__ == '__main__':
    sys.exit(main())
