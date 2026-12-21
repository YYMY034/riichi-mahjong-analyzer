# -*- coding: utf-8 -*-
"""【r57.84 诊断】量化「进张护栏把安全牌换成超线牌」的次数

这是第二层根因的真实危害面：
  · 护栏只比进张不比 danger ⇒ 可能把守门刚选出的**安全牌**换成
    **超线危险牌** ⇒ 守门的防守效果被下游层抵消（"两头不讨好"）。
判据：旧牌 danger < 守门阈值 <= 新牌 danger ⇒ **跨过守门线**。
同安全区内变高（如 0→3，阈值 8）**不算**抵消防守 —— 那些是正常取舍。

用法：python _audit_uk_cross.py <log...>
"""
import re
import sys
import os

RE_UK = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[UKEIRE\] 进张护栏：Top1 (?P<a>\S+) → (?P<b>\S+)')
RE_TABLE = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[DEFENSE\] 候选危险度全表\(阈值(?P<thr>\d+),'
    r' 共(?P<n>\d+)张\)：(?P<body>.*)')


def ts(t):
    h, m, s = t.split(':')
    return int(h) * 3600 + int(m) * 60 + float(s)


def parse_table(body):
    out = {}
    for tok in body.split():
        if ':' not in tok:
            continue
        n, v = tok.split(':', 1)
        v = v.split('(')[0].strip()
        try:
            out[n] = int(v)
        except ValueError:
            pass
    return out


def main():
    files = sys.argv[1:] or [
        'logs/auto_debug_20261028.log',
        'logs/auto_debug_20261029.log',
        'logs/auto_debug_20261030.log',
    ]
    tot = up = cross = samezone = unk = 0
    samples = []
    for f in files:
        if not os.path.exists(f):
            continue
        lines = open(f, encoding='utf-8', errors='replace').read().splitlines()
        tables = []
        for ln in lines:
            m = RE_TABLE.search(ln)
            if m:
                tables.append((ts(m.group('t')), int(m.group('thr')),
                               parse_table(m.group('body'))))
            u = RE_UK.search(ln)
            if not u:
                continue
            t = ts(u.group('t'))
            a, b = u.group('a'), u.group('b')
            best = None
            for t2, thr, tbl in tables:
                if t2 <= t + 0.5 and t - t2 <= 30:
                    if best is None or t2 > best[0]:
                        best = (t2, thr, tbl)
            if best is None:
                unk += 1
                continue
            thr, tbl = best[1], best[2]
            if a not in tbl or b not in tbl:
                unk += 1
                continue
            tot += 1
            da, db = tbl[a], tbl[b]
            if db > da:
                up += 1
                if da < thr <= db:
                    cross += 1
                    if len(samples) < 16:
                        samples.append((u.group('t'), a, da, b, db, thr))
                else:
                    samezone += 1
    print('可归因换牌        : %d' % tot)
    print('  danger 变高      : %d' % up)
    print('    ★跨过守门线★  : %d   (旧<阈值<=新 ⇒ 守门的防守被抵消)'
          % cross)
    print('    同安全区内变高  : %d   (正常取舍，不算问题)' % samezone)
    print('  不可归因        : %d' % unk)
    if samples:
        print()
        print('跨线样例（时间 / 旧(危险)→新(危险) / 守门阈值）:')
        for s in samples:
            print('  %s  %s(%d) → %s(%d)  阈值%d' % s)


if __name__ == '__main__':
    main()
