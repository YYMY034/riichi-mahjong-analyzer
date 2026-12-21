# -*- coding: utf-8 -*-
"""【r57.84 诊断 v2】进张护栏换牌的 danger 归因 —— **严格同决策块配对**

★为什么必须严格配对★
  「候选危险度全表」只在 `_lifted and _ext_ids` 分支才打印（守门重分区
  且有极端档）⇒ 184 次换牌事件里只有 18 次同一决策块内能配到表。
  v1 脚本用「30 秒内最近的表」做配对 ⇒ **把别的决策的候选表错配进来**
  ⇒ 报出的"39/55 次 danger 变高"是**假的**（测具失效，不是产品问题）。
  本版改为**行距 <= 4 行**（同一次决策的日志块内）⇒ 零错配。

用法：python _audit_uk_cross2.py <log...>
"""
import re
import sys
import os

RE_UK = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[UKEIRE\] 进张护栏：Top1 (?P<a>\S+) → (?P<b>\S+)'
    r'（进张 (?P<ua>\d+) → (?P<ub>\d+)，少 (?P<pct>\d+)%）')
RE_TABLE = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[DEFENSE\] 候选危险度全表\(阈值(?P<thr>\d+),'
    r' 共(?P<n>\d+)张\)：(?P<body>.*)')
RE_GUARD = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[DEFENSE\] 无立直高危牌垫后（阈值(?P<thr>\d+)）'
    r'：危险牌 (?P<nd>\d+) 张被压到 (?P<ns>\d+) 张安全牌之后')
RE_GUARD_R = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[DEFENSE\] 立直局面危险牌垫后（未听牌阈值\d+/听牌(?P<thr>\d+)）'
    r'：危险牌 (?P<nd>\d+) 张被压到 (?P<ns>\d+) 张安全牌之后')
RE_VETO = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[DEFENSE\] 保向听组全是危险牌\((?P<keep>[^)]*)\)'
    r'且明显超线\(危险(?P<dk>\d+) >= 门槛(?P<thr>\d+)\)，'
    r'退向听里有安全牌\(危险(?P<dd>\d+)\) ⇒ 否决向听优先')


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
    g_tot = g_up = g_cross = g_samezone = 0
    g_samples = []
    n_uk = 0
    n_veto_unique = 0
    n_veto = 0
    veto_lines = []
    for f in files:
        if not os.path.exists(f):
            continue
        lines = open(f, encoding='utf-8', errors='replace').read().splitlines()
        for i, ln in enumerate(lines):
            u = RE_UK.search(ln)
            if not u:
                continue
            n_uk += 1
            # ★同决策块：往上找 4 行内的候选危险度全表★
            tbl = None
            thr = None
            for j in range(i - 1, max(-1, i - 5), -1):
                m = RE_TABLE.search(lines[j])
                if m:
                    tbl = parse_table(m.group('body'))
                    thr = int(m.group('thr'))
                    break
            if not tbl:
                continue
            a, b = u.group('a'), u.group('b')
            if a not in tbl or b not in tbl:
                continue
            g_tot += 1
            da, db = tbl[a], tbl[b]
            if db > da:
                g_up += 1
                if da < thr <= db:
                    g_cross += 1
                    if len(g_samples) < 16:
                        g_samples.append((u.group('t'), a, da, b, db, thr))
                else:
                    g_samezone += 1
        for i, ln in enumerate(lines):
            v = RE_VETO.search(ln)
            if v:
                n_veto += 1
                keep = [x for x in v.group('keep').split('/') if x]
                if len(keep) == 1:
                    n_veto_unique += 1
                    veto_lines.append(
                        (os.path.basename(f), v.group('t'), keep[0],
                         v.group('dk'), v.group('thr'), v.group('dd')))
    print('=' * 76)
    print(' 严格同决策块配对的结果')
    print('=' * 76)
    print(' 进张护栏换牌事件总数        ：%d' % n_uk)
    print(' 能严格配到同决策的候选表     ：%d' % g_tot)
    print('   其中 danger 变高           ：%d' % g_up)
    print('     ★跨过守门线★（防守被抵消）：%d' % g_cross)
    print('     同安全区内变高（正常取舍） ：%d' % g_samezone)
    if g_samples:
        print('   --- 跨线样例 ---')
        for s in g_samples:
            print('     %s  %s(%d) → %s(%d)  阈值%d' % s)
    print()
    print(' 「否决向听优先」总数          ：%d' % n_veto)
    print('   保向听组**唯一**（=拆听牌） ：%d' % n_veto_unique)
    print('   --- 明细（时间 / 保向听牌 / 危险 / 门槛 / 退向听最安全）---')
    for v in veto_lines:
        print('     %s %s  保向听=%s 危险%s 门槛%s 退向听最安全%s'
              % (v[0], v[1], v[2], v[3], v[4], v[5]))


if __name__ == '__main__':
    main()
