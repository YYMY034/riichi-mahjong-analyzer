# -*- coding: utf-8 -*-
"""实盘待牌「持续性」分析：一条听牌被刷新多少次 = 它撑了多久没和

为什么必须去重
──────────────
原始 157 条 `🎧 听牌` 里，`1万(无役) 南(无役)` 一条就占 24 条、`1万(活张1)
2万 3万 4万 7万` 又占 24 条 —— 都是**同一个听牌状态被每巡刷新一次**。
按 157 条算牌种占比是错的（把"听了很久的同一手牌"当成 24 个独立样本）。

去重口径
────────
同一天内，**连续出现相同待牌文本**视为一次听牌事件，`run_len` = 刷新次数
（≈ 听牌状态持续时长 / 分析间隔）。一旦文本变化或换天，就开新事件。

★run_len 本身就是结论★
   听 4567 的事件 run_len 平均值若明显高于听幺九 ⇒ 「听了更久还没和」
   = 用户说的"这些牌别人都要，打出的概率很小"的**直接量化**。

用法
────
  python analyze_wait_persist.py
  python analyze_wait_persist.py --verbose
"""
import argparse
import glob
import os
import re
import sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding='utf-8')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))

RE_WAIT = re.compile(r'\[(\d\d:\d\d:\d\d)\.\d+\] \[AUTO\] \S+ 听牌\s*(.+?)\s*$')
TILE_RE = re.compile(r'(\d)([万筒条])|([东南西北白发中])')
SUIT = {'万': 'man', '筒': 'pin', '条': 'sou'}
HONOR = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}
# 引擎自己打的读牌标记 —— 用来验证「有没有读别人的牌」
MARK_RE = re.compile(r'【([^】]+)】')


def parse_tiles(s):
    out = []
    for m in TILE_RE.finditer(s):
        if m.group(2):
            out.append((SUIT[m.group(2)], int(m.group(1))))
        else:
            out.append(('honor', HONOR[m.group(3)]))
    return out


def bucket(tv):
    suit, val = tv
    if suit == 'honor':
        return '字牌'
    if val in (1, 9):
        return '幺九'
    if val in (3, 7):
        return '偏中37'
    return '中张456'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--verbose', action='store_true')
    a = ap.parse_args()

    events = []          # (day, text, tiles, run_len, marks)
    marks_ct = Counter()  # 标记类型 -> 次数
    for f in sorted(glob.glob(os.path.join(ROOT, 'logs', 'auto_debug_*.log'))):
        day = os.path.basename(f)[11:19]
        cur = None
        with open(f, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                mm = RE_WAIT.search(line)
                if not mm:
                    continue
                text = mm.group(2)
                for mk in MARK_RE.findall(text):
                    marks_ct[mk] += 1
                if cur and cur[0] == text:
                    cur[1] += 1
                    continue
                if cur:
                    events.append((day, cur[0], cur[2], cur[1],
                                   cur[3]))
                toks = parse_tiles(text)
                cur = [text, 1, toks, tuple(MARK_RE.findall(text))]
        if cur:
            events.append((day, cur[0], cur[2], cur[1], cur[3]))

    print('=' * 66)
    print('去重后独立听牌事件 %d 个（原始刷新行 %d 条）'
          % (len(events), sum(e[3] for e in events)))
    if not events:
        return 1

    # ── 按主推第一张的牌种 ──
    by = defaultdict(list)
    for day, text, toks, n, marks in events:
        if toks:
            by[bucket(toks[0])].append(n)
    print('\n【按主推待牌牌种 · 事件数 / 平均刷新次数（越大=越久没和）】')
    print('%-9s %6s %8s %8s %8s' % ('牌种', '事件', '均值', '中位', '最大'))
    for k in ('中张456', '偏中37', '幺九', '字牌'):
        v = sorted(by.get(k, []))
        if not v:
            print('%-9s %6d %8s %8s %8s' % (k, 0, '-', '-', '-'))
            continue
        print('%-9s %6d %8.1f %8.1f %8d'
              % (k, len(v), sum(v) / len(v), v[len(v) // 2], v[-1]))

    # ── 事件级牌种占比（去重后的真实分布）──
    ev_ct = Counter()
    for day, text, toks, n, marks in events:
        if toks:
            ev_ct[bucket(toks[0])] += 1
    tot = sum(ev_ct.values())
    print('\n【去重后 · 主推牌种占比】')
    for k in ('中张456', '偏中37', '幺九', '字牌'):
        c = ev_ct.get(k, 0)
        print('  %-8s %4d  %5.1f%%' % (k, c, 100.0 * c / max(tot, 1)))

    # ── 引擎自己的「读牌标记」出现频率 ──
    print('\n【引擎在待牌行上打的读牌标记（证明"有没有读别人的牌"）】')
    if marks_ct:
        for k, v in marks_ct.most_common(20):
            print('  %-22s %4d' % (k, v))
        n_mark = sum(1 for e in events if e[4])
        print('  带标记的事件 %d / %d = %.1f%%'
              % (n_mark, len(events), 100.0 * n_mark / len(events)))
    else:
        print('  （无）')

    # ── 听几个牌种 ──
    nk = Counter(len(set(e[2])) for e in events)
    print('\n【每次听的牌种数】', dict(sorted(nk.items())))

    if a.verbose:
        print('\n--- 全部事件 ---')
        for day, text, toks, n, marks in events:
            print('%s x%-3d %s' % (day, n, text))
    print('=' * 66)
    return 0


if __name__ == '__main__':
    sys.exit(main())
