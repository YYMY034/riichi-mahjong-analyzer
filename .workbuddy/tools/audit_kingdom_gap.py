# -*- coding: utf-8 -*-
"""金间策略差距体检：把用户 2026-10-30 给的整套金间打法逐条对到实盘上。

为什么要有这个工具
──────────────────
用户给了一整套金间打法（进攻优先、先制为王、二向听不强制弃、亲家积极立直、
落后追分…）。改代码之前必须先回答三个问题：
  **哪几条已经做到？哪几条代码里根本没有？哪几条与现口径正面冲突？**
r57.77 的教训就是"代码改对了、前提判断错了"，不能再靠印象开工。

★口径（只用实盘工作日志，不靠仿真）★
· 局边界 = `🧹 [雀魂] 新局开始`（**只有工作日志有**；auto_debug 没有局边界，
  拿 auto_debug 数立直率会把整会话累积行当独立事件 —— r57.68 那个坑）。
· 立直   = `📌 [雀魂] 我已立直`，**按局去重**（一局最多立一次；重连重放会重复写）。
· 弃和   = `[DEFENSE]` 且含 `全弃|场况弃和|大番豁免`，按 (局, 文本) 去重。
· 立直判断 = `🎲 立直判断 [<verdict>]`，连续同文本去重（同一巡重复刷新）。

用法
────
  python audit_kingdom_gap.py
  python audit_kingdom_gap.py -n 4
  python audit_kingdom_gap.py --files 工作日志_20261030_001424.txt
"""
import os
import re
import sys
import glob
import argparse
from collections import Counter

sys.stdout.reconfigure(encoding='utf-8')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LOG_DIR = os.path.join(ROOT, 'logs')

RE_NEWROUND = re.compile(r'新局开始')
RE_RIICHI_OK = re.compile(r'📌\s*\[雀魂\]\s*我已立直')
RE_JUDGE = re.compile(r'🎲\s*立直判断\s*[\[【](.+?)[\]】]')
RE_DEFENSE = re.compile(r'\[DEFENSE\]')
RE_DEF_FULL = re.compile(r'全弃|场况弃和|大番豁免')
RE_MELD = re.compile(r'[碰吃杠]')


def read_lines(p):
    try:
        with open(p, 'r', encoding='utf-8', errors='replace') as f:
            return f.read().split('\n')
    except Exception:
        return []


def scan(path):
    """按局分组的统计。返回 dict。"""
    lines = read_lines(path)
    st = {
        'file': os.path.basename(path),
        'rounds': 0,
        'riichi_rounds': 0,      # 发生了立直的局数（按局去重）
        'def_full_rounds': 0,    # 发生过全弃的局数
        'def_events': 0,         # 去重后的全弃事件数
        'judge': Counter(),
        'def_detail': [],
    }
    in_round = False
    round_riichi = False
    round_def = set()
    last_judge = None

    def close_round():
        nonlocal round_riichi, round_def
        if not in_round:
            return
        if round_riichi:
            st['riichi_rounds'] += 1
        if round_def:
            st['def_full_rounds'] += 1
            st['def_events'] += len(round_def)
        round_riichi = False
        round_def = set()

    for l in lines:
        if RE_NEWROUND.search(l):
            close_round()
            st['rounds'] += 1
            in_round = True
            last_judge = None
            continue
        if not in_round:
            continue
        if RE_RIICHI_OK.search(l):
            round_riichi = True
        m = RE_JUDGE.search(l)
        if m:
            v = m.group(1).strip()
            if v != last_judge:
                st['judge'][v] += 1
                last_judge = v
        if RE_DEFENSE.search(l) and RE_DEF_FULL.search(l):
            # 去掉时间戳前缀做去重键（同一巡可能重复刷新）
            key = re.sub(r'^\[[^\]]*\]\s*', '', l.strip())[:90]
            if key not in round_def:
                round_def.add(key)
                if len(st['def_detail']) < 400:
                    st['def_detail'].append(l.strip()[:115])
    close_round()
    return st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-n', type=int, default=4, help='最近 N 份工作日志')
    ap.add_argument('--files', nargs='*')
    a = ap.parse_args()

    if a.files:
        files = [f if os.path.isabs(f) else os.path.join(LOG_DIR, f)
                 for f in a.files]
    else:
        files = sorted(glob.glob(os.path.join(LOG_DIR, '工作日志_*.txt')))[-a.n:]

    if not files:
        print('没有工作日志')
        return 1

    tot = {'rounds': 0, 'riichi_rounds': 0, 'def_full_rounds': 0,
           'def_events': 0}
    judge_all = Counter()
    details = []

    print('=' * 80)
    print('金间策略差距体检   工作日志 %d 份（局边界 = 新局开始）' % len(files))
    print('=' * 80)
    print('%-32s %6s %6s %7s %8s %7s' %
          ('文件', '小局', '有立直', '立直率', '有全弃', '弃率'))
    print('-' * 80)
    for p in files:
        s = scan(p)
        for k in tot:
            tot[k] += s[k]
        judge_all.update(s['judge'])
        details.extend(s['def_detail'])
        R = s['rounds'] or 1
        print('%-32s %6d %6d %6.1f%% %8d %6.1f%%' %
              (s['file'][:32], s['rounds'], s['riichi_rounds'],
               100.0 * s['riichi_rounds'] / R,
               s['def_full_rounds'],
               100.0 * s['def_full_rounds'] / R))
    print('-' * 80)
    R = tot['rounds'] or 1
    print('%-32s %6d %6d %6.1f%% %8d %6.1f%%' %
          ('合计', tot['rounds'], tot['riichi_rounds'],
           100.0 * tot['riichi_rounds'] / R,
           tot['def_full_rounds'],
           100.0 * tot['def_full_rounds'] / R))

    print()
    print('【金间目标对照】')
    rr = 100.0 * tot['riichi_rounds'] / R
    if 22 <= rr <= 26:
        tag = '✅ 达标（金间 22~26%）'
    elif rr > 26:
        tag = '↑ 高于金间区间'
    else:
        tag = '↓ 低于金间区间，先制没吃满'
    print('  立直率   %5.1f%%   %s' % (rr, tag))
    fr = 100.0 * tot['def_full_rounds'] / R
    print('  全弃局   %5.1f%%（%.2f 次事件/局）  金间口径：不强制弃，'
          '只有裸奔二向听才弃' % (fr, tot['def_events'] / float(R)))

    print()
    print('【立直裁决分布】（连续同文本去重）')
    tj = sum(judge_all.values()) or 1
    for v, c in judge_all.most_common():
        print('  %-26s %4d   %5.1f%%' % (v[:26], c, 100.0 * c / tj))
    warn = sum(c for v, c in judge_all.items() if not v.startswith('✅'))
    print('  ⇒ 非✅ %d / %d = %.1f%%   （这些就是"该立不立"的池子）' %
          (warn, tj, 100.0 * warn / tj))

    if details:
        print()
        print('【全弃现场抽样（末 10 条）】')
        for d in details[-10:]:
            print('  ' + d)
    print('=' * 80)
    return 0


if __name__ == '__main__':
    sys.exit(main())
