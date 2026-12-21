# -*- coding: utf-8 -*-
"""Top1 演化留痕统计器（配合主程序 r57.44 的 [TOPTRACE]）

## 为什么要有这个

`_smart_discard_analysis_core()` 里同一份 `results` 被十余层依次改写：

  排序 → 役可达性 → 死待换听 → 向听硬约束 → 国士 → 危险守门 → 弃和排序
  → 守门重分区 → 死待过滤 → 否决级危险 → 做牌窗口 → 进张护栏 → NN重排

每层只读当前顺序，不知道上层为什么这么排，也不知道下层会不会推翻它。
用户 2026-10-28 19:22 原话：「直接塞了两套代码然后互相冲突」。

主程序现在每次分析都会（在 Top1 真的变过时）打一行：

  [TOPTRACE] 排序 北 → 进张护栏 3筒
  [TOPTRACE] 排序 6万 → 做牌窗口 3条 → 进张护栏 2万  ↩回退:进张护栏

`↩回退` = 某层把 Top1 改回了**更早某层选过的牌** ⇒ 两层直接打架。

## 用法

  python audit_toptrace.py                      # 扫最新一份 auto_debug 日志
  python audit_toptrace.py --log logs/xxx.log
  python audit_toptrace.py --since 19:00        # 只看这个时间之后
  python audit_toptrace.py --top 12             # 多列几条链
"""
import argparse
import glob
import os
import re
from collections import Counter

PROJ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TRACE_RE = re.compile(r'\[TOPTRACE\]\s+(.+?)(?:\s+↩回退:(\S+))?\s*$')
CHECK_RE = re.compile(r'排程检查：推荐=')
TS_RE = re.compile(r'^\[(\d\d):(\d\d):(\d\d\.\d+)\]')


def latest_log():
    cands = glob.glob(os.path.join(PROJ, 'logs', 'auto_debug_*.log'))
    if not cands:
        return None
    return max(cands, key=os.path.getmtime)


def parse_chain(text):
    """'排序 北 → 进张护栏 3筒' -> [('排序','北'), ('进张护栏','3筒')]"""
    out = []
    for seg in text.split('→'):
        seg = seg.strip()
        if not seg:
            continue
        parts = seg.split()
        if len(parts) < 2:
            continue
        out.append((' '.join(parts[:-1]), parts[-1]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--log', default='')
    ap.add_argument('--since', default='')
    ap.add_argument('--top', type=int, default=8)
    args = ap.parse_args()

    path = args.log or latest_log()
    if not path or not os.path.exists(path):
        print('找不到 auto_debug 日志')
        return 2

    chains = []
    reverts = []
    n_decisions = 0
    total = 0
    for ln in open(path, encoding='utf-8', errors='replace'):
        m = TS_RE.match(ln)
        if m:
            hhmm = '%s:%s' % (m.group(1), m.group(2))
            if args.since and hhmm < args.since:
                continue
        if CHECK_RE.search(ln):
            n_decisions += 1
            continue
        mt = TRACE_RE.search(ln)
        if not mt:
            continue
        total += 1
        chain = parse_chain(mt.group(1))
        if len(chain) < 2:
            continue
        chains.append(chain)
        if mt.group(2):
            reverts.append((mt.group(2), chain))

    try:
        rel = os.path.relpath(path, PROJ)
    except Exception:
        rel = path
    # 跨盘/临时目录的 relpath 会长成一串 `..\..\..\`，那还不如给绝对路径
    shown = path if rel.startswith('..') else rel
    print('日志：%s' % shown)
    print('分析次数（排程检查行）：%d' % n_decisions)
    print('带演化链的分析：%d（%.1f%%）'
          % (len(chains),
             (100.0 * len(chains) / n_decisions) if n_decisions else 0.0))
    if not chains:
        print('\n（没有 Top1 被改写过的记录 —— 要么这局没跑，要么各层一致）')
        return 0

    print('\n── 各层「改写 Top1」次数 ──────────────────────────────')
    cnt = Counter()
    for ch in chains:
        for stage, _t in ch[1:]:
            cnt[stage] += 1
    for stage, n in cnt.most_common():
        print('  %-12s %4d 次  (%.1f%% 的分析里改写过)'
              % (stage, n, 100.0 * n / len(chains)))

    print('\n── 链长分布 ────────────────────────────────────────')
    lc = Counter(len(ch) for ch in chains)
    for k in sorted(lc):
        print('  %d 段：%d 次' % (k, lc[k]))
    avg = sum(len(ch) for ch in chains) / float(len(chains))
    print('  平均链长 %.2f 段' % avg)

    print('\n── ↩回退（A→B→A：两层直接打架）──────────────────────')
    if not reverts:
        print('  0 次')
    else:
        rc = Counter(st for st, _ch in reverts)
        print('  共 %d 次，按"回退到哪一层"统计：' % len(reverts))
        for stage, n in rc.most_common():
            print('    %-12s %d 次' % (stage, n))
        print('  样例：')
        for stage, ch in reverts[:5]:
            print('    %s  ← %s'
                  % (' → '.join('%s %s' % (s, t) for s, t in ch), stage))

    print('\n── 最常见的链（前 %d）────────────────────────────────' % args.top)
    cc = Counter(' → '.join('%s %s' % (s, t) for s, t in ch) for ch in chains)
    for line, n in cc.most_common(args.top):
        print('  %3d×  %s' % (n, line))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
