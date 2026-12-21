# -*- coding: utf-8 -*-
"""标定「进张枯竭」门槛：用 11:08–11:52 那盘的真实 SNAP 进张分布

## 为什么必须先标定
r58.39 初版把 `DRIED_UKEIRE_MAX` 定为 12，依据是我**手算错的一个 0**。
引擎对同一手给的进张是 **17** ⇒ 12 太严，判据几乎不会触发（探针 E2 红）。

## 方法
从 289 条 SNAP 里取「出推荐」且向听 >= 1 的行，统计进张的分位：
  · p10 / p25 / p50 —— 决定"多少算真的枯"
  · 再看"进张 <= X 的那些巡，最后有没有和/有没有被点"（如果有标签）

## 结论口径
门槛应落在 **p10 附近**：只抓真正垫底的那 10%，不动正常牌。

用法：python -X utf8 .workbuddy/tools/calib_dried_ukeire.py 20261104
"""
import io
import re
import statistics as st
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = __import__('os').path.dirname(__import__('os').path.dirname(
    __import__('os').path.dirname(__import__('os').path.abspath(__file__))))
__import__('os').chdir(ROOT)


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else '20261104'
    p = 'logs/auto_debug_%s.log' % day
    rows = []
    for ln in io.open(p, encoding='utf-8', errors='replace'):
        if '[SNAP]' not in ln or '出推荐' not in ln:
            continue
        m = re.match(r'\[(\d\d:\d\d:\d\d)', ln)
        if not m or m.group(1) < '11:08':
            continue
        sh = re.search(r'向听(-?\d+)', ln)
        uk = re.search(r'进张(\d+)', ln)
        left = re.search(r'剩(\d+)张', ln)
        if not (sh and uk):
            continue
        rows.append((m.group(1), int(sh.group(1)), int(uk.group(1)),
                     int(left.group(1)) if left else 0))
    print('=' * 74)
    print('进张分布（%s，出推荐快照 %d 条）' % (day, len(rows)))
    print('=' * 74)
    # 只看"未听牌"（向听 >= 1）—— 听牌不动
    sub = [r for r in rows if r[1] >= 1]
    print('  未听牌快照：%d 条' % len(sub))
    if not sub:
        return
    uks = sorted(r[2] for r in sub)
    n = len(uks)

    def q(f):
        return uks[min(n - 1, int(n * f))]

    print('  进张分位：p05=%d  p10=%d  p25=%d  p50=%d  p75=%d  p90=%d'
          % (q(0.05), q(0.10), q(0.25), q(0.50), q(0.75), q(0.90)))
    print('  均值 %.1f  中位 %d  最小 %d  最大 %d'
          % (st.mean(uks), st.median(uks), uks[0], uks[-1]))

    # 样本量在各门槛下
    print()
    print('  各门槛会触发的巡数：')
    for thr in (6, 8, 10, 12, 14, 16, 18, 20, 24, 28):
        c = sum(1 for u in uks if u <= thr)
        print('    进张 <= %-3d ⇒ %4d 巡 (%4.1f%%)'
              % (thr, c, 100.0 * c / n))

    # 按向听分层看进张（枯竭在不同向听含义不同）
    print()
    print('  按向听分层的进张中位：')
    for s in sorted(set(r[1] for r in sub)):
        v = sorted(r[2] for r in sub if r[1] == s)
        if len(v) >= 3:
            print('    向听 %d：n=%-3d 中位 %-3d p10 %-3d'
                  % (s, len(v), v[len(v) // 2], v[max(0, int(len(v) * .1))]))

    print()
    print('  ★建议★ 门槛取 p10 附近，只抓真正垫底的那批；'
          '同时不低于 8（3 种牌各 2~3 张）')


if __name__ == '__main__':
    main()
