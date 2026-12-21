# -*- coding: utf-8 -*-
"""audit_daily_trend.py —— 逐日趋势面板（r57.67）。

为什么要有这个工具
------------------
r57.66 的结论「版本边界 2026-10-26T19:28」是用**两段对比**得到的
（前段 1565 局 / 后段 802 局）。两段对比有个致命弱点：
**它把"天与天之间的差异"全部记到切点上**。逐日一看就知道问题：
10/21-22 的份额本来就比 10/27-29 高一截，所以任何落在 10/26 的切点
都会"显著"。⇒ 结论必须是逐日曲线，切点只能解释**切点那一刻的台阶**。

★数据源（本版重写，这是唯一可信来源）★
`logs/result_metrics.csv`（2367 局 / 列齐全）：
  my_seat(0-3 均匀) / seat_fixed(0/1) / seat_src / seat_changed
  end(hule|notile|liuju) / hora(ME|0-3|'') / tsumo / deal_in_seat / res
`res` 已经是分类结果：me_ron / me_tsumo / me_deal_in / other_ron /
other_tsumo / ryukyoku / unknown。

★★为什么不再自己从 replay 解析座位（血泪）★★
本工具第 1 版用「`📥 摸牌` 后第一张出牌者 = 我」当锚点。
实测**根本不成立**：`📥 摸牌` 记录的是**所有人**摸牌（四家分布
6000/7572/6531/6767，均匀），锚点投票只能得到噪声；而
`对局初始化: 我的座位=0` 在 142 个文件 2367 局里**恒为 0**，是占位常量。
⇒ 于是我在同一批数据上得到「DISAGREE 53 / agree 23」的假性 30% 一致率，
以及一整版不可信的放铳率。**座位只能取 CSV 里已校验过的 `my_seat`。**
（CSV 的 seat_src 分布：anchor 2352 / state 9 / lock 6 ⇒ 它自己也是从
协议里解的，但已做过场级校准与 seat_fixed 标记，比我的重解可信。）

指标口径
--------
· 局数 R    : CSV 行数
· 份额 share: 我和了(me_ron+me_tsumo) / (我方 + 他家和了)
  分母**只算有人和了的局** ⇒ 自动剔除荒牌率波动（荒率实测 0.65%~12.97%）。
  公平值 = 25%（四家均分）。这是本面板的主指标。
· 放铳率    : me_deal_in / R
· 荒牌率    : ryukyoku / R

★纪律★
1. 逐日曲线出来之前不许下"某个版本害了我们"的结论。
2. 两段对比必须报**按场聚类**的 z（同一场 4~6 局不独立）。
3. share 的 CI 用 Wilson；差值 z 用两比例 + 设计效应修正。
4. **按天/按版本对比一律先按 seat_fixed 分层再报数**（r57.64 第⑧条：
   seat_fixed=1 的 277 局和了率 13.4% vs 其余 26.4%，t=-5.78，是纯记账污染）。

用法：python audit_daily_trend.py [--matches] [--strat]
"""
from __future__ import annotations

import csv
import math
import os
import re
import sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding='utf-8')

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
# ★必须读去重表★（r57.68）：result_metrics.csv 是逐 new_round 事件写的，
# 而 replay 是整会话累积导出 ⇒ 2367 行 = 748 局 × 3.16。直接读原始 CSV 会
# 把后段（10/26 膨胀 5.66 倍）过度加权，算出偏乐观的 z。先跑 audit_ledger_dedup.py --write。
CSV = os.path.join(ROOT, 'logs', 'result_metrics_dedup.csv')
CSV_RAW = os.path.join(ROOT, 'logs', 'result_metrics.csv')

WINS = ('me_ron', 'me_tsumo')
# ★`me_deal_in` 必须算进"他家和了"★：它也是别人荣和、有人和了的局。
# 第 1 版漏了它，于是分母只剩 1887（漏 268），而"漏%"列恰好等于"放铳%"
# —— 这两列完全相等就是分母少了一个类的指纹。
OTHER_WINS = ('other_ron', 'other_tsumo', 'me_deal_in')


def day_of(src):
    m = re.search(r'replay_\d{4}(\d{2})(\d{2})_(\d{2})(\d{2})', src or '')
    if not m:
        return '??-??', ''
    g = m.groups()
    return '%s-%s' % (g[0], g[1]), '2026-%s-%sT%s:%s' % (g[0], g[1], g[2], g[3])


def load():
    if not os.path.exists(CSV):
        sys.exit('缺少 %s\n请先运行：python audit_ledger_dedup.py --write' % CSV)
    rows = []
    with open(CSV, encoding='utf-8-sig') as fh:
        for r in csv.DictReader(fh):
            day, iso = day_of(r.get('source'))
            res = (r.get('res') or '').strip()
            rows.append({
                'day': day, 'iso': iso,
                'match': (r.get('source'), r.get('match_idx')),
                'fixed': r.get('seat_fixed') == '1',
                'seat': r.get('my_seat'),
                'res': res,
                'mywin': res in WINS,
                'othwin': res in OTHER_WINS,
                'dealin': res == 'me_deal_in',
                'ryu': res == 'ryukyoku',
            })
    return rows


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - r) / d, (c + r) / d)


def summarize(rows):
    c = Counter()
    c['R'] = len(rows)
    for r in rows:
        c['mywin'] += r['mywin']
        c['othwin'] += r['othwin']
        c['dealin'] += r['dealin']
        c['ryu'] += r['ryu']
    c['den'] = c['mywin'] + c['othwin']
    return c


def by_match(rows):
    g = defaultdict(list)
    for r in rows:
        g[r['match']].append(r)
    return [summarize(v) for v in g.values()]


def deff(ms):
    """场内聚类设计效应 = 场间 share 方差 / 二项方差。"""
    s = [m['mywin'] / m['den'] for m in ms if m['den'] >= 2]
    if len(s) < 3:
        return 1.0
    mu = sum(s) / len(s)
    var = sum((x - mu) ** 2 for x in s) / (len(s) - 1)
    nbar = sum(m['den'] for m in ms) / max(1, len(ms))
    vbin = mu * (1 - mu) / max(1.0, nbar)
    return max(1.0, var / vbin) if vbin > 0 else 1.0


def contrast(name, ra, rb):
    ca, cb = summarize(ra), summarize(rb)
    na, nb = ca['den'], cb['den']
    if na == 0 or nb == 0:
        return
    pa, pb = ca['mywin'] / na, cb['mywin'] / nb
    d = (deff(by_match(ra)) + deff(by_match(rb))) / 2
    pool = (ca['mywin'] + cb['mywin']) / (na + nb)
    se = math.sqrt(pool * (1 - pool) * (1 / na + 1 / nb) * d)
    z = (pa - pb) / se if se else 0.0
    star = '  ★显著' if abs(z) > 2.4 else ''
    print('  %-24s %6.2f%% (%4d/%4d) vs %6.2f%% (%4d/%4d)  Δ%+6.2fpp  z=%+5.2f  deff=%.2f%s'
          % (name, 100 * pa, ca['mywin'], na, 100 * pb, cb['mywin'], nb,
             100 * (pa - pb), z, d, star))


def panel(rows, title):
    print('=' * 100)
    print(title)
    print('=' * 100)
    print('%8s %5s %6s %6s %8s %16s %7s %7s %7s' % (
        '日', '局', '我和', '他家', '份额%', '95%CI', '放铳%', '荒%', '漏%'))
    days = sorted({r['day'] for r in rows})
    for d in days:
        dr = [r for r in rows if r['day'] == d]
        c = summarize(dr)
        lo, hi = wilson(c['mywin'], c['den'])
        print('%8s %5d %6d %6d %8.2f [%6.2f,%6.2f] %7.2f %7.2f %7.2f' % (
            d, c['R'], c['mywin'], c['othwin'],
            100.0 * c['mywin'] / max(1, c['den']), 100 * lo, 100 * hi,
            100.0 * c['dealin'] / max(1, c['R']),
            100.0 * c['ryu'] / max(1, c['R']),
            100.0 * (c['R'] - c['den'] - c['ryu']) / max(1, c['R'])))
    print()


def main():
    show_matches = '--matches' in sys.argv
    strat = '--strat' in sys.argv
    rows = load()
    print('数据源 %s\n总局数 %d  场数 %d\n' % (
        os.path.relpath(CSV, ROOT), len(rows),
        len({r['match'] for r in rows})))

    # ---- 0. 口径自证 ----
    c = summarize(rows)
    print('=' * 100)
    print('0. 口径自证')
    print('=' * 100)
    print('  有人和了 %d + 荒牌 %d + 其它(unknown/仅鸣无和) %d = %d 局' % (
        c['den'], c['ryu'], c['R'] - c['den'] - c['ryu'], c['R']))
    print('  座位字段分布 %s   seat_fixed=1 占 %.1f%%' % (
        dict(Counter(r['seat'] for r in rows)),
        100.0 * sum(1 for r in rows if r['fixed']) / len(rows)))
    print()

    panel(rows, 'A. ★逐日面板（全样本）★ share = 我和了 / 有人和了的局（公平值 25%）')

    if strat:
        panel([r for r in rows if not r['fixed']],
              'A2. 逐日面板（seat_fixed=0 干净样本，2090 局）')
        panel([r for r in rows if r['fixed']],
              'A3. 逐日面板（seat_fixed=1 污染样本，277 局 —— 只做对照，不当结论）')

    print('=' * 100)
    print('C. 计划对比（份额口径；|z|>2.4 才算过 9 天多重比较）')
    print('=' * 100)

    def sel(days, fixed=None):
        return [r for r in rows if r['day'] in days and (fixed is None or r['fixed'] == fixed)]

    D = ['10-%02d' % i for i in range(21, 30)]
    contrast('10/21-22 vs 10/24-25', sel({'10-21', '10-22'}), sel({'10-24', '10-25'}))
    contrast('10/24-25 vs 10/27-29', sel({'10-24', '10-25'}), sel({'10-27', '10-28', '10-29'}))
    contrast('10/21-22 vs 10/27-29', sel({'10-21', '10-22'}), sel({'10-27', '10-28', '10-29'}))
    contrast('10/21-25 vs 10/26-29', sel(D[:5]), sel(D[5:]))
    print()
    print('  —— 同样对比，仅取 seat_fixed=0（剔除座位污染）——')
    contrast('10/21-22 vs 10/24-25', sel({'10-21', '10-22'}, False), sel({'10-24', '10-25'}, False))
    contrast('10/24-25 vs 10/27-29', sel({'10-24', '10-25'}, False), sel({'10-27', '10-28', '10-29'}, False))
    contrast('10/21-22 vs 10/27-29', sel({'10-21', '10-22'}, False), sel({'10-27', '10-28', '10-29'}, False))
    contrast('10/21-25 vs 10/26-29', sel(D[:5], False), sel(D[5:], False))

    print()
    print('=' * 100)
    print('D. ★切点检验已下线★ 为什么：`iso` 取的是"母本文件的 export_time"，')
    print('   而母本必然是会话链尾（最晚导出）⇒ 一整个会话的局全被贴上同一个时间戳。')
    print('   实测后果：10/26 的 94 局全部落在 22:47，于是"19:28 之前 = 0 局"。')
    print('   真实每局时间只能取自 score_history[].ts（仅 10/26 16:31 之后有）。')
    print('=' * 100)
    print('   ⇒ r57.66 的「版本边界 10/26 19:28」据此撤回：那个"台阶"是 10/25→10/26 跨夜。')

    if show_matches:
        print()
        print('=' * 100)
        print('E. 逐场（日 / 局 / 座 / fixed / 我 / 他 / 铳）')
        print('=' * 100)
        g = defaultdict(list)
        for r in rows:
            g[r['match']].append(r)
        for (src, mi), rs in sorted(g.items(), key=lambda kv: (kv[0][0], kv[0][1])):
            c3 = summarize(rs)
            print('  %-44s m%s %s 座%s%s 局%2d 我%2d 他%2d 铳%2d' % (
                (src or '?')[:44], mi, rs[0]['day'], rs[0]['seat'],
                'F' if rs[0]['fixed'] else ' ', c3['R'],
                c3['mywin'], c3['othwin'], c3['dealin']))


if __name__ == '__main__':
    main()
