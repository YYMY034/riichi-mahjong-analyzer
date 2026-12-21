# -*- coding: utf-8 -*-
"""r56.87：量化 ⑥.5 / ⑥.5b 两道立直守门的实盘效果

统计口径（全部来自 logs/ 文本，不重跑牌局）：
  1. `_evaluate_riichi` 各 state 的实际分布
  2. dangerous_discard（⑥.5 或 ⑥.5b）拦了多少次
  3. 这些被拦的局，后续有没有真的被荣和（点炮）
  4. noyaku / ok（✅）自动立直成功了多少次
"""
import io
import re
import glob
import collections
import os

FILES = (sorted(glob.glob('logs/auto_debug_*.log')) +
         sorted(glob.glob('logs/archive/auto_debug_*.log')) +
         sorted(glob.glob('logs/工作日志_*.txt')))


def files():
    for f in FILES:
        if os.path.getsize(f) > 0:
            yield f


RE_SKIP = re.compile(r'立直行显示中但裁决 (.+?)（state=([a-z_]+)）')
RE_NOSCHED = re.compile(r'立直评估✅但服务器没给立直权限')
RE_TS = re.compile(r'^\[(\d\d:\d\d:\d\d)')


def main():
    st = collections.Counter()
    dang = []          # (ts, file, verdict, state, line)
    ron_by_other = []  # 我被荣和的行
    my_ron = []        # 我荣和的行
    for f in files():
        for ln in io.open(f, encoding='utf-8', errors='replace'):
            m = RE_SKIP.search(ln)
            if m:
                st[m.group(2)] += 1
                if m.group(2) in ('dangerous_discard', 'noyaku_furiten',
                                  'endgame', 'bad_shape', 'big_hand'):
                    dang.append((ln[1:9], os.path.basename(f),
                                 m.group(1), m.group(2), ln.strip()))
                continue
            if '🎉' in ln:
                if '荣和' in ln and ('玩家' in ln):
                    ron_by_other.append((ln[1:9], ln.strip()))
                elif '我' in ln and '荣和' in ln:
                    my_ron.append((ln[1:9], ln.strip()))
    print('=== 立直裁决 state 分布（立直行显示但非 ✅ 的才会计入）===')
    for k, v in st.most_common():
        print('  %-20s %d' % (k, v))
    print()
    print('=== 非 ✅ 裁决明细（dangerous_discard 等）===')
    for ts, f, v, s, ln in dang:
        print('  %s %-26s %-18s %s' % (ts, f[:26], s, v))
    print('  （共 %d 条）' % len(dang))
    print()
    print('=== 荣和记录 ===')
    print('  他人荣和(含我点炮) %d 条；我荣和 %d 条' %
          (len(ron_by_other), len(my_ron)))


if __name__ == '__main__':
    main()
