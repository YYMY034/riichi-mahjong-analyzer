# -*- coding: utf-8 -*-
"""r57.96 覆盖率审计：守门漏闸门在实盘会介入几次？

对每条 `守门漏：阈值T 但 Top1 危险 D（最安全候选 S）`，
回看同一决策的 `候选危险度全表`，判断：

  · 有没有**非 dead**（危险 < T）的候选？
  · 那些非 dead 候选里，有没有**不退向听**的（表里不带 `Δ向听+1`）？
    （表里带 `Δ向听+1` = 打它会退向听；Top1 自己通常不带）

两者都成立 ⇒ 本闸门**会介入**（这就是它要救的那批）。
只有前者 ⇒ 会撞上 r57.47/r57.56/r57.95 的"保向听 vs 躲危险"权衡，
            本闸门**按设计不介入**（正确）。
"""
import glob
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGDIR = os.path.join(BASE, 'logs')

RE_LEAK = re.compile(r'\[GUARD\]\s*守门漏：阈值(?P<thr>\d+)\s*但\s*Top1\s*危险\s*(?P<d>\d+)')
RE_TABLE = re.compile(r'候选危险度全表\(阈值(?P<thr>\d+)[^)]*\)：(?P<body>.+)')


def main():
    days = sys.argv[1:] or ['20261030', '20261031', '20261101']
    grand = {'fire': 0, 'blocked': 0, 'alldead': 0, 'notable': 0, 'n': 0}
    for day in days:
        path = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
        if not os.path.exists(path):
            continue
        lines = open(path, 'r', encoding='utf-8', errors='replace').readlines()
        last_table = None
        c = {'fire': 0, 'blocked': 0, 'alldead': 0, 'notable': 0, 'n': 0}
        for ln in lines:
            m = RE_TABLE.search(ln)
            if m:
                tbl = {}
                for part in m.group('body').split():
                    mm = re.match(r'^(\S+?):(\d+)(\(Δ向听\+1\))?$', part)
                    if mm:
                        tbl[mm.group(1)] = (int(mm.group(2)),
                                            bool(mm.group(3)))
                last_table = tbl
                continue
            m = RE_LEAK.search(ln)
            if not m:
                continue
            c['n'] += 1
            if last_table is None:
                c['notable'] += 1
                continue
            thr = int(m.group('thr'))
            d_top = int(m.group('d'))
            alive = {k: v for k, v in last_table.items() if v[0] < thr}
            if not alive:
                c['alldead'] += 1
                continue
            # 非 dead 且不退向听
            keep = {k: v for k, v in alive.items() if not v[1]}
            if keep:
                c['fire'] += 1
            else:
                c['blocked'] += 1
        print('%-10s 守门漏 %3d 次 ⇒ 闸门会介入 %2d / 撞向听权衡 %2d / '
              '全 dead %2d / 无表 %2d'
              % (day, c['n'], c['fire'], c['blocked'], c['alldead'], c['notable']))
        for k in grand:
            grand[k] += c[k]

    n = grand['n']
    print('\n' + '-' * 78)
    print('合计 %d 次守门漏：' % n)
    if n:
        for k, label in (('fire', '★闸门会介入（安全且不退向听）'),
                         ('blocked', '安全牌全部退向听 ⇒ 按设计不介入'),
                         ('alldead', '全候选都 dead ⇒ 按设计不介入'),
                         ('notable', '找不到危险度全表 ⇒ 无法判定')):
            print('  %-34s %3d  (%.0f%%)'
                  % (label, grand[k], 100.0 * grand[k] / n))
    print('\n解读：')
    print('  「会介入」才是本闸门真正救的那批。若这个数是 0，说明闸门是死代码，')
    print('  该做的不是加闸门，而是回到「档7 盲区」那条（改阈值 8→7）。')


if __name__ == '__main__':
    main()
