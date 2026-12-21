# -*- coding: utf-8 -*-
"""1-6 巡退化归因：把「平均 regret 位移」拆成「换了牌的点」与「没换牌的点」

背景：对手副露修复后（`four_way.json` → `four_way_v3.json`）
    Top1 70.2% → 71.5%，13 巡后 +7.0pp，但 1-6 巡 regret +0.040(ako)/+0.102(mor)。
    两个候选权重（UKEIRE_ABS_W_NEAR / MELD_READ_W）扫参都只能贡献 −0.003，
    与 +0.102 差两个量级 ⇒ 主因不在这两项。

本脚本要回答的是「形状问题」：
    A. 位移是**少数点换牌变差**（尖峰）还是**普遍小幅变差**（整体平移）？
    B. 若为尖峰：那些点的 junme / 对手副露数 / 我方副露数 长什么样？
    C. 若为整体平移：说明不是排序翻转，而是**同一个候选的分数本身变了**
       （即 regret 分母/口径漂移），那是另一类 bug。

用法：
    python diag_early_regress.py --old ../tmp/four_way.json \
        --new ../tmp/four_way_v3.json [--judge ako] [--band 1-6]
"""
import argparse
import io
import json
import os
import statistics as st

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


def load(p):
    if not os.path.isabs(p):
        p = os.path.join(HERE, p)
    return json.load(io.open(p, encoding='utf-8'))


def band_of(j):
    return '1-6' if j <= 6 else ('7-12' if j <= 12 else '13+')


def key_of(p):
    # 实测 (game, junme) 在 4843 点里全唯一（max dup = 1），直接用作配对键
    return (p.get('game'), p.get('junme'))


def regret(p, judge):
    r = (p.get('reg') or {}).get('%s|MY' % judge)
    return r


def pct(xs, q):
    if not xs:
        return float('nan')
    xs = sorted(xs)
    i = min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))
    return xs[i]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--old', default='../tmp/four_way.json')
    ap.add_argument('--new', default='../tmp/four_way_v3.json')
    ap.add_argument('--judge', default='ako')
    ap.add_argument('--band', default='1-6')
    ap.add_argument('--top', type=int, default=15)
    args = ap.parse_args()

    a = {key_of(p): p for p in load(args.old)['points']}
    b = {key_of(p): p for p in load(args.new)['points']}
    common = [k for k in a if k in b]
    print('old 点 %d | new 点 %d | 交集 %d' % (len(a), len(b), len(common)))

    sub = [k for k in common if band_of(a[k].get('junme', 0)) == args.band]
    print('band=%s 内 %d 点' % (args.band, len(sub)))

    rows = []
    for k in sub:
        ra, rb = regret(a[k], args.judge), regret(b[k], args.judge)
        if ra is None or rb is None:
            continue
        ta = a[k].get('my1')
        tb = b[k].get('my1')
        rows.append({'k': k, 'junme': a[k].get('junme', 0),
                     'ra': ra, 'rb': rb, 'd': rb - ra,
                     'ta': ta, 'tb': tb, 'chg': ta != tb,
                     'p': b[k]})
    print('可用配对 %d 点' % len(rows))

    chg = [r for r in rows if r['chg']]
    same = [r for r in rows if not r['chg']]
    print()
    print('=' * 92)
    print('【A】换了牌的点 vs 没换牌的点（%s 判官，%s 巡）' % (args.judge, args.band))
    print('=' * 92)
    print('%-10s %5s %10s %10s %10s %10s' %
          ('分组', 'n', 'Δ均值', 'Δ中位', 'Δ总和', 'Δ>0占比'))
    for name, g in (('换牌', chg), ('未换牌', same), ('全体', rows)):
        ds = [r['d'] for r in g]
        if not ds:
            continue
        print('%-10s %5d %10.4f %10.4f %10.4f %9.1f%%' %
              (name, len(ds), sum(ds) / len(ds), st.median(ds), sum(ds),
               100.0 * sum(1 for x in ds if x > 0) / len(ds)))
    print()
    print('Δ 分位：p10=%+.4f p25=%+.4f p50=%+.4f p75=%+.4f p90=%+.4f p99=%+.4f max=%+.4f'
          % (pct([r['d'] for r in rows], .10), pct([r['d'] for r in rows], .25),
             pct([r['d'] for r in rows], .50), pct([r['d'] for r in rows], .75),
             pct([r['d'] for r in rows], .90), pct([r['d'] for r in rows], .99),
             max(r['d'] for r in rows)))

    # 贡献集中度：把 Δ 从大到小累加，看前 N 个点吃掉多少总位移
    total = sum(r['d'] for r in rows)
    srt = sorted(rows, key=lambda r: -r['d'])
    print()
    print('总位移 ΣΔ = %+.4f（均值 %+.4f）' % (total, total / len(rows)))
    acc = 0.0
    for i, r in enumerate(srt[:args.top], 1):
        acc += r['d']
        print('  %2d. junme=%-3d Δ=%+8.4f  旧=%-4s(%7.3f) → 新=%-4s(%7.3f) %s  累计占比 %5.1f%%'
              % (i, r['junme'], r['d'], r['ta'], r['ra'], r['tb'], r['rb'],
                 'CHG' if r['chg'] else '   ',
                 100.0 * acc / total if total else 0))
    print('  前 %d 个点合计 %+.4f = 总位移的 %.1f%%'
          % (args.top, acc, 100.0 * acc / total if total else 0))

    # 反向：变好的点
    print()
    print('变好的点（Δ<0）共 %d 个，合计 %+.4f' %
          (sum(1 for r in rows if r['d'] < 0),
           sum(r['d'] for r in rows if r['d'] < 0)))
    print('变差的点（Δ>0）共 %d 个，合计 %+.4f' %
          (sum(1 for r in rows if r['d'] > 0),
           sum(r['d'] for r in rows if r['d'] > 0)))

    # 换牌点的牌面
    print()
    print('=' * 92)
    print('【B】换牌明细（前 %d 条，按 |Δ| 降序）' % args.top)
    print('=' * 92)
    for r in sorted(chg, key=lambda r: -abs(r['d']))[:args.top]:
        p = r['p']
        print('  junme=%-3d %-4s→%-4s Δ=%+8.4f  ra=%.3f rb=%.3f | %s'
              % (r['junme'], r['ta'], r['tb'], r['d'], r['ra'], r['rb'],
                 p.get('game')))


if __name__ == '__main__':
    main()
