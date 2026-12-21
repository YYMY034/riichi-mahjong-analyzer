# -*- coding: utf-8 -*-
"""审计：待牌和率重排把「更危险的牌」顶成 Top1 的频次

用户 2026-11-01 23:47："知道别人是要7筒的，然后怎么还打出了……这个时候
就要危险度介入吧"。

本脚本只读 `auto_debug_*.log`，统计两件事：
  A `[WAIT] 待牌和率重排：X（…）顶替 Y（…）…｜危险度 a vs b` —— 头名被换掉
    时，新头名的危险度 **大于** 旧头名（= 拿更危险的牌换更安全的牌）有多少次。
  B `[GUARD] 守门漏：阈值N 但 Top1 危险 X（最安全候选 Y）⇒ …` —— 闸门看到了
    「Top1 比最安全候选更危险」却选择不介入的次数（含 `全候选都超线` 口径）。

用法： <python314> .workbuddy/tools/audit_wait_rerank_danger.py [天数=3]
"""
import io
import os
import re
import sys
from collections import Counter

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGDIR = os.path.join(ROOT, 'logs')

DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 3


def main():
    files = sorted(
        [f for f in os.listdir(LOGDIR) if f.startswith('auto_debug_')]
    )[-DAYS:]
    print('审计文件：' + ', '.join(files))

    re_wait = re.compile(
        r'待牌和率重排：(?P<new>[^（]+)（[^）]*）顶替 (?P<old>[^（]+)（[^）]*）')
    re_dg = re.compile(r'危险度 (?P<a>\d+) vs (?P<b>\d+)')
    re_furi = re.compile(r'振听 (?P<a>[是否]) vs (?P<b>[是否])')
    re_guard = re.compile(
        r'守门漏：阈值(?P<thr>\d+) 但 Top1 危险 (?P<top>\d+)'
        r'（最安全候选 (?P<safe>\d+)）⇒ (?P<why>.+)$')

    n_wait = 0
    n_moved = 0          # 头名被换掉
    n_worse = 0          # 换成了更危险的
    n_better = 0         # 换成了更安全的
    n_equal = 0          # 危险度相同
    worse_detail = []
    furi_moved = 0       # 重排涉及振听（r58.1 会改这些）
    guard_cnt = Counter()
    guard_top_worse = 0  # 闸门看到 Top1 比最安全候选更危险
    guard_examples = []

    for fn in files:
        path = os.path.join(LOGDIR, fn)
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                mw = re_wait.search(line)
                if mw:
                    n_wait += 1
                    if mw.group('new').strip() != mw.group('old').strip():
                        n_moved += 1
                    md = re_dg.search(line)
                    if md:
                        a, b = int(md.group('a')), int(md.group('b'))
                        if a > b:
                            n_worse += 1
                            if len(worse_detail) < 12:
                                worse_detail.append(
                                    (fn, line.strip()[:150]))
                        elif a < b:
                            n_better += 1
                        else:
                            n_equal += 1
                    if re_furi.search(line):
                        furi_moved += 1
                    continue
                mg = re_guard.search(line)
                if mg:
                    why = mg.group('why').strip()
                    key = ('全候选都超线'
                           if '全候选都超线' in why else why[:24])
                    guard_cnt[key] += 1
                    if int(mg.group('top')) > int(mg.group('safe')):
                        guard_top_worse += 1
                        if len(guard_examples) < 8:
                            guard_examples.append((fn, line.strip()[:150]))

    print()
    print('=== A 待牌和率重排 ===')
    print(f'  重排记录（头名被换掉才留痕）：{n_wait} 次')
    print(f'    危险度 变差（新 > 旧）：{n_worse}')
    print(f'    危险度 变好（新 < 旧）：{n_better}')
    print(f'    危险度 相同：{n_equal}')
    print(f'  留痕里带「振听」标记的：{furi_moved} 次  ← r58.1 会改这一批')
    if worse_detail:
        print('  --- 变差的样本 ---')
        for fn, ln in worse_detail:
            print(f'    {fn}: {ln}')

    print()
    print('=== B 守门漏闸门 ===')
    tot = sum(guard_cnt.values())
    print(f'  触发 {tot} 次；其中 Top1 比最安全候选更危险 {guard_top_worse} 次')
    for k, v in guard_cnt.most_common(6):
        print(f'    {v:5d}  {k}')
    if guard_examples:
        print('  --- Top1 更危险的样本 ---')
        for fn, ln in guard_examples:
            print(f'    {fn}: {ln}')

    print()
    if n_wait:
        print(f'⇒ 重排导致危险度变差的比例：{n_worse}/{n_wait} = '
              f'{100.0 * n_worse / n_wait:.1f}%')
    if tot:
        print(f'⇒ 闸门看到「Top1 更危险」仍放行的比例：{guard_top_worse}/{tot}'
              f' = {100.0 * guard_top_worse / tot:.1f}%')


if __name__ == '__main__':
    main()
