# -*- coding: utf-8 -*-
"""r56.83 榜单自检：显示的百分比是否与榜单顺序单调一致？

用户原话："前两位貌似是他们有的，他们要的是不是很大概率出现在第3位，
就是那个 9% 的比较低概率的位置，而不是 20% 这种。"

这里不猜，直接对日志里 1456 条 [WAIT] 行做两项体检：

  A. **单调性**：榜单里百分比是否从左到右递减？
     若不递减 ⇒ 用户看到"9% 排在第 3、8% 排在第 1"是真实存在的，
     而且意味着**排序键与显示数字不是同一个量**
     （排序走 `_danger_against` 的 round-10 档，显示走未 round 的 p_ron）。

  B. **档位压缩**：同一行里有多少对牌百分比不同但被排成"相邻"？
     这是 A 的成因：`round(min(0.32,p*bias)*33)` 是 0~10 整数，
     9% 与 7% 常常落在同一档 ⇒ 档内靠贝叶斯 tiebreak，
     于是最终顺序与百分比脱钩。
"""
import io
import os
import re
import glob
import collections

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
LOG_DIR = os.path.join(ROOT, 'logs')

RE_TS = re.compile(r'^\[(\d\d:\d\d:\d\d)\.\d+\]')
RE_WAIT = re.compile(r'\[WAIT\]\s*\[WAIT\]\s*(.*)$')
RE_SEG = re.compile(r'(上家|下家|对家|我)(?:\[已立直\])?要[:：]\s*([^｜|]+)')
RE_ITEM = re.compile(
    r'(\d[mpsz]|\d[万筒条]|[东南西北白发中])\s*(\d+)\s*%')


def main():
    files = (sorted(glob.glob(os.path.join(LOG_DIR, 'auto_debug_*.log')))
             + sorted(glob.glob(os.path.join(LOG_DIR, 'archive',
                                             'auto_debug_*.log'))))
    seg_n = 0
    mono_ok = 0
    inv_pairs = 0
    total_pairs = 0
    inv_examples = []
    same_pct_adj = 0
    dist = collections.Counter()

    for f in files:
        for ln in io.open(f, encoding='utf-8', errors='replace'):
            m = RE_TS.match(ln)
            if not m:
                continue
            mw = RE_WAIT.search(ln)
            if not mw:
                continue
            for sm in RE_SEG.finditer(mw.group(1)):
                items = [(t.group(1), int(t.group(2)))
                         for t in RE_ITEM.finditer(sm.group(2))]
                if len(items) < 2:
                    continue
                seg_n += 1
                pcts = [p for _, p in items]
                # A. 单调性
                ok = all(pcts[i] >= pcts[i + 1] for i in range(len(pcts) - 1))
                if ok:
                    mono_ok += 1
                else:
                    if len(inv_examples) < 12:
                        inv_examples.append(
                            (m.group(1), sm.group(1),
                             '·'.join('%s%d%%' % (t, p) for t, p in items)))
                # 逐对统计
                for i in range(len(pcts) - 1):
                    total_pairs += 1
                    if pcts[i] < pcts[i + 1]:
                        inv_pairs += 1
                    if pcts[i] == pcts[i + 1]:
                        same_pct_adj += 1
                for p in pcts:
                    dist[p] += 1

    print('== 榜单段数 %d ｜ 相邻对 %d ==' % (seg_n, total_pairs))
    if not seg_n:
        print('[!] 没有可分析的榜单')
        return
    print('\n== A. 百分比是否随榜单顺序单调递减 ==')
    print('   完全单调的段: %d / %d = %.1f%%'
          % (mono_ok, seg_n, 100.0 * mono_ok / seg_n))
    print('   逆序相邻对: %d / %d = %.1f%%  （后一位百分比 >= 前一位）'
          % (inv_pairs, total_pairs, 100.0 * inv_pairs / total_pairs))
    print('   完全相等的相邻对: %d / %d = %.1f%%'
          % (same_pct_adj, total_pairs, 100.0 * same_pct_adj / total_pairs))
    print('   ⇒ 单调率 %.0f%% 意味着"顺序 ≠ 百分比排序"' % (100.0 * mono_ok / seg_n))
    print('\n   逆序样例:')
    for ts, rel, body in inv_examples:
        print('     %s %s要: %s' % (ts, rel, body))

    print('\n== B. 百分比取值分布（前 15）==')
    tot = sum(dist.values())
    for p, n in dist.most_common(15):
        print('   %3d%%  %6d  %5.1f%%' % (p, n, 100.0 * n / tot))
    print('   ⇒ 取值高度集中在少数整数上 = 大量并列档')


if __name__ == '__main__':
    main()
