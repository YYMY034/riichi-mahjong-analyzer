# -*- coding: utf-8 -*-
"""巡目分层 × 判官 × 策略：旧探针 vs 新探针（副露修复后）

为什么要这个脚本：
    上一版报告的分层结论「13–18 巡我方 −0.165 / −0.292 劣于人」是**双判官
    一致**的，被当成 P0 归因。但 2026-10-26 定位到 `replay_game()` 丢了
    对手副露，而副露随时间累积 ⇒ 13 巡之后正是污染最重的区间（修完 +7.0pp）。
    所以在旧数据上得出的"后盘决策比人差"，至少有一部分是重建误差。

本脚本把旧（four_way.json）与新（four_way_v3.json）逐层并排，直接看：
    · 哪些分层结论在修复后**依然成立**（= 真信号）
    · 哪些**消失或反向**（= 原来的结论是 bug 造出来的）

配对口径：
    同判官、同决策点，Δ = regret(前者) − regret(后者)，正 = 前者更优。
    CI 用 bootstrap（10000 次，百分位法），与 ab_compare.py 同法。

用法：
    python layer_report.py --old ../tmp/four_way.json --new ../tmp/four_way_v3.json
"""
import argparse
import io
import json
import random

BANDS = [('1-6', 1, 6), ('7-12', 7, 12), ('13-18', 13, 18), ('19+', 19, 99)]


def band_of(j):
    for name, lo, hi in BANDS:
        if lo <= j <= hi:
            return name
    return '19+'


def load(p):
    d = json.load(io.open(p, encoding='utf-8'))
    return d.get('points') or []


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else 0.0


def boot_ci(xs, n=10000, seed=7):
    if len(xs) < 20:
        return None, None
    rng = random.Random(seed)
    m = len(xs)
    out = []
    for _ in range(n):
        s = 0.0
        for _ in range(m):
            s += xs[rng.randrange(m)]
        out.append(s / m)
    out.sort()
    return out[int(n * 0.025)], out[int(n * 0.975)]


def paired(pts, judge, a, b):
    """同判官同点的配对差；返回 (delta, lo, hi, n, win, lose, tie)"""
    ds = []
    w = l = t = 0
    ka, kb = '%s|%s' % (judge, a), '%s|%s' % (judge, b)
    for p in pts:
        reg = p.get('reg') or {}
        if ka not in reg or kb not in reg:
            continue
        if reg[ka] is None or reg[kb] is None:
            continue
        d = reg[ka] - reg[kb]
        ds.append(d)
        if d > 1e-9:
            w += 1
        elif d < -1e-9:
            l += 1
        else:
            t += 1
    if not ds:
        return None
    lo, hi = boot_ci(ds)
    return mean(ds), lo, hi, len(ds), w, l, t


def band_table(pts, label):
    print('  【%s】' % label)
    print('    %-7s %5s | %-22s | %-22s | %-22s'
          % ('巡目', 'n', 'akochan 判官 regret', 'Mortal 判官 regret', 'Top1 命中实战'))
    print('    %-7s %5s | %6s %6s %6s %6s | %6s %6s %6s %6s | %6s %6s %6s'
          % ('', '', '我方', '实战', 'ako', 'Mortal',
             '我方', '实战', 'ako', 'Mortal', '我方', 'ako', 'Mortal'))
    for name, lo, hi in BANDS:
        sub = [p for p in pts if band_of(p.get('junme') or 0) == name]
        if not sub:
            continue
        cells = []
        for judge in ('ako', 'mortal'):
            for s in ('MY', 'HUMAN', 'AKO', 'MORTAL'):
                k = '%s|%s' % (judge, s)
                cells.append(mean([p['reg'][k] for p in sub if k in p.get('reg')]))
        hits = [mean([1.0 if p.get(h) else 0.0 for p in sub])
                for h in ('m1_hit', 'a1_hit', 'o1_hit')]
        print('    %-7s %5d | %6.3f %6.3f %6.3f %6.3f | %6.3f %6.3f %6.3f %6.3f | %5.1f%% %5.1f%% %5.1f%%'
              % (name, len(sub), cells[0], cells[1], cells[2], cells[3],
                 cells[4], cells[5], cells[6], cells[7],
                 hits[0] * 100, hits[1] * 100, hits[2] * 100))
    print()


def sig_table(pts, label):
    print('  【%s】配对显著性（正 = 我方更优）' % label)
    for name, lo, hi in BANDS + [('ALL', 0, 99)]:
        sub = pts if name == 'ALL' else [
            p for p in pts if band_of(p.get('junme') or 0) == name]
        if not sub:
            continue
        row = []
        for judge in ('ako', 'mortal'):
            r = paired(sub, judge, 'MY', 'HUMAN')
            if not r:
                row.append('—')
                continue
            d, l, h, n, w, ls, t = r
            star = '显著' if (l is not None and (l > 0 or h < 0)) else '不显著'
            row.append('%s Δ=%+.3f [%+.3f,%+.3f] n=%d %d/%d/%d %s'
                       % (judge, d, l or 0, h or 0, n, w, ls, t, star))
        print('    %-7s %s' % (name, row[0]))
        print('    %-7s %s' % ('', row[1]))
    print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--old', required=True)
    ap.add_argument('--new', required=True)
    args = ap.parse_args()

    old, new = load(args.old), load(args.new)
    print('=' * 100)
    print('巡目分层重算：旧探针（副露丢失）vs 新探针（副露修复）')
    print('=' * 100)
    print('旧样本 %d 点 / 新样本 %d 点' % (len(old), len(new)))
    print()
    band_table(old, '旧 · 副露丢失')
    band_table(new, '新 · 副露修复')
    sig_table(old, '旧 · 副露丢失')
    sig_table(new, '新 · 副露修复')

    # ---- 逐层变化摘要 ----
    print('=' * 100)
    print('逐层变化（新 − 旧，regret 越小越好 ⇒ 负数是改善）')
    print('=' * 100)
    print('  %-7s | %-28s | %-28s' % ('巡目', 'akochan 判官', 'Mortal 判官'))
    print('  %-7s | %-28s | %-28s' % ('', '我方 / 实战 / 我方−实战', '我方 / 实战 / 我方−实战'))
    for name, lo, hi in BANDS:
        so = [p for p in old if band_of(p.get('junme') or 0) == name]
        sn = [p for p in new if band_of(p.get('junme') or 0) == name]
        if not so or not sn:
            continue
        parts = []
        for judge in ('ako', 'mortal'):
            km, kh = '%s|MY' % judge, '%s|HUMAN' % judge
            mo = mean([p['reg'][km] for p in so if km in p.get('reg')])
            mn = mean([p['reg'][km] for p in sn if km in p.get('reg')])
            ho = mean([p['reg'][kh] for p in so if kh in p.get('reg')])
            hn = mean([p['reg'][kh] for p in sn if kh in p.get('reg')])
            parts.append('%+.3f / %+.3f / %+.3f'
                         % (mn - mo, hn - ho, (mn - hn) - (mo - ho)))
        print('  %-7s | %-28s | %-28s' % (name, parts[0], parts[1]))


if __name__ == '__main__':
    main()
