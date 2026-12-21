# -*- coding: utf-8 -*-
"""r58.72 离线回放 —— 弃和时能否找到「全员现物」。

用 11-08 实时日志里的真实弃和时点，检查新增的「绝对现物优先」能覆盖多少。

限制（必须明说）
----------------
日志的 `[LAYOUT]` 行只记牌河前 11 张，**不是完整牌河** ⇒
本脚本只能用这 11 张做下界估计（真实可用的现物 >= 这里统计到的）。
所以输出是「**至少**能覆盖多少」，不是精确值。

用法：
    python .workbuddy/tools/replay_r5872_fold_genbutsu.py
"""
import io
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace',
                           line_buffering=True)
except Exception:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

ROOT = Path(__file__).resolve().parent.parent.parent
LOG = ROOT / 'logs' / 'auto_debug_20261108.log'

# [LAYOUT] 上家[south] 舍11 ... 河[2筒·南·发·南·1条·白·3条·4万·北·9万·6筒·1筒]
LAYOUT_RE = re.compile(
    r'\[LAYOUT\]\s*\S+?\[(\w+)\]\s+舍(\d+).*?河\[([^\]]*)\]')
FOLD_RE = re.compile(r'弃和排序：(\S+?)\(危(\d+)\)')


def main():
    lines = LOG.read_text(encoding='utf-8', errors='replace').splitlines()
    # 扫一遍：维护最近一次 3 家的河（LAYOUT 行）
    rivers = {}
    fold_points = []          # (行号, 时刻, 弃和改打的牌, 原Top1)
    for i, ln in enumerate(lines):
        m = LAYOUT_RE.search(ln)
        if m:
            pos, n, river = m.group(1), m.group(2), m.group(3)
            rivers[pos] = [t for t in river.split('·') if t]
        mf = re.search(r'\[DECIDE\]\s*弃和排序：(\S+?)\(危(\d+)\)\s*→\s*(\S+?)\(危(\d+)\)',
                       ln)
        if mf and len(rivers) >= 3:
            t = ln[1:9]
            fold_points.append((i, t, mf.group(3), mf.group(1),
                                {k: list(v) for k, v in rivers.items()}))
    print('=' * 66)
    print('r58.72 离线回放 —— 弃和时能否找到「全员现物」')
    print('=' * 66)
    print('识别到弃和时点：%d 个（要求该时刻 3 家河都有记录）' % len(fold_points))
    if not fold_points:
        print('（日志里 LAYOUT 行不足，无法回放）')
        return

    hit = 0
    already = 0
    detail = []
    for idx, t, newpick, oldpick, rv in fold_points:
        sets = [set(v) for v in rv.values() if v]
        if len(sets) < 3:
            continue
        inter = set.intersection(*sets)
        if newpick in inter:
            already += 1
            continue
        if inter:
            hit += 1
            detail.append((t, oldpick, newpick, sorted(inter)[:4]))
    n = len(fold_points)
    print('  改打的那张本来就是全员现物：%d（%.0f%%）' % (already, 100.0 * already / n))
    print('  ★ 存在其他全员现物、可改打：%d（%.0f%%）' % (hit, 100.0 * hit / n))
    print('  没有全员现物可选          ：%d（%.0f%%）'
          % (n - already - hit, 100.0 * (n - already - hit) / n))
    print()
    if detail:
        print('可改打的样例（前 12 个）：')
        print('  %-10s %-6s → %-6s %s' % ('时刻', '原打', '现物', '交集样例'))
        for t, op, np_, ex in detail[:12]:
            print('  %-10s %-6s → %-6s %s'
                  % (t, op, np_, '·'.join(ex)))
    print()
    print('注：日志只记牌河前 11 张 ⇒ 以上是**下界**（真实可用现物更多）')


if __name__ == '__main__':
    main()
