#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""【r57.95 审计】「否决向听优先」到底拆了多少次听牌？

背景（用户实锤 2026-11-01 17:57:16）：
    手牌 `8筒8筒 2万2万 3万3万 8万8万 6条6条 8条8条 3筒 4万`
    = 七对子听牌（6 对 + 3筒/4万 双碰单骑，6 张活牌）
    打 3筒 → 听 4万（危险 9）
    打 4万 → 听 3筒（危险 9）
    打 8筒 → 5 对（1 向听，危险 3）
    引擎打了 8筒 ⇒ **拆掉七对子听牌**。

    日志：`保向听组全是危险牌(3筒/4万)且明显超线(危险9 >= 门槛9)，
           退向听里有安全牌(危险1) ⇒ 否决向听优先，保持安全牌打头
           ｜局面高危(最高对手听牌率98%)⇒ 门槛由档10 回落到档9`
    —— 注意**没有**「保向听组唯一(否决=拆听牌)」标签。

r57.84 的立论是「保向听组有多张时，否决只是换另一张保向听牌，听牌没丢」。
本脚本要验证这句话**是否成立**。

口径：
  · 门槛 == 10 ⇒ base_shanten<=0（听牌）且未回落
  · 门槛 == 9  ⇒ base_shanten<=0（听牌）且 r57.56 回落到档9   ← 本次 bug 档
  · 门槛 <= 8  ⇒ base_shanten>=1（未听牌），不关心
  · 「推荐」不在 保向听组 里 ⇒ **听牌被拆**
"""
import os
import re
import sys
import glob
from collections import Counter, defaultdict

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGDIR = os.path.join(BASE, 'logs')

RE_VETO = re.compile(
    r'\[(?P<t>\d\d:\d\d:\d\d)[^\]]*\]\s*\[DEFENSE\]\s*'
    r'保向听组全是危险牌\((?P<keep>[^)]*)\)且明显超线'
    r'\(危险(?P<dk>\d+) >= 门槛(?P<thr>\d+)\)'
    r'.*?退向听里有安全牌\(危险(?P<dd>\d+)\)')
RE_REC = re.compile(r'\[(?P<t>\d\d:\d\d:\d\d)[^\]]*\]\s*\[PLAY\]\s*排程检查：推荐=(?P<rec>\S+)')
RE_RIICHI = re.compile(r'🎧\s*听牌')
RE_WIN = re.compile(r'🎉\s*(?:我荣和|我自摸|玩家\d+荣和|玩家\d+自摸)')


def parse_log(path):
    """返回该日志里所有 veto 事件，附带紧随其后的推荐。"""
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
    except Exception:
        return []
    ev = []
    for i, ln in enumerate(lines):
        m = RE_VETO.search(ln)
        if not m:
            continue
        # 往后找 12 行内的「推荐=」
        rec = None
        for j in range(i + 1, min(i + 12, len(lines))):
            mr = RE_REC.search(lines[j])
            if mr:
                rec = mr.group('rec')
                break
        keep = [x.strip() for x in m.group('keep').split('/') if x.strip()]
        ev.append({
            'file': os.path.basename(path),
            'time': m.group('t'),
            'keep': keep,
            'd_keep': int(m.group('dk')),
            'thr': int(m.group('thr')),
            'd_drop': int(m.group('dd')),
            'rec': rec,
            'uniq_tag': '保向听组唯一(否决=拆听牌)' in ln,
            'high_risk': '局面高危' in ln,
            'lineno': i + 1,
        })
    return ev


def main():
    days = sys.argv[1:] or None
    files = sorted(glob.glob(os.path.join(LOGDIR, 'auto_debug_*.log')))
    if days:
        files = [f for f in files
                 if any(d in os.path.basename(f) for d in days)]
    all_ev = []
    for f in files:
        all_ev.extend(parse_log(f))

    if not all_ev:
        print('没找到「否决向听优先」事件')
        return

    print('=' * 78)
    print('「否决向听优先」全量审计（%d 天 / %d 次）' % (len(files), len(all_ev)))
    print('=' * 78)

    # 按 门槛 分档
    buckets = defaultdict(list)
    for e in all_ev:
        if e['thr'] >= 10:
            buckets['A_听牌_档10'].append(e)
        elif e['thr'] == 9:
            buckets['B_听牌_回落档9'].append(e)
        else:
            buckets['C_未听牌'].append(e)

    print('\n【一】按门槛分档')
    print('-' * 78)
    print('%-16s %6s  %s' % ('档位', '次数', '含义'))
    print('%-16s %6s  %s' % ('A_听牌_档10', len(buckets['A_听牌_档10']),
                             '已听牌，门槛=max(thr+1,10)=10，未回落'))
    print('%-16s %6s  %s' % ('B_听牌_回落档9', len(buckets['B_听牌_回落档9']),
                             '已听牌，r57.56 回落到 9  ← 用户质疑的档'))
    print('%-16s %6s  %s' % ('C_未听牌', len(buckets['C_未听牌']),
                             '向听>=1，门槛=thr+1<=8'))

    print('\n【二】听牌档（A+B）里，否决后听牌还在不在？')
    print('-' * 78)
    print('%-8s %-8s %-24s %-10s %-10s %s'
          % ('门槛', '保向听组', '推荐', '听牌还在?', '唯一标签', '时间'))
    broken = kept = unknown = 0
    for key in ('A_听牌_档10', 'B_听牌_回落档9'):
        for e in buckets[key]:
            rec = e['rec']
            if rec is None:
                status = '未知(无推荐行)'
                unknown += 1
            elif rec in e['keep']:
                status = '在（换保向听牌）'
                kept += 1
            else:
                status = '**拆掉**'
                broken += 1
            print('%-8d %-8s %-24s %-10s %-10s %s %s'
                  % (e['thr'], '/'.join(e['keep']), str(rec), status,
                     'Y' if e['uniq_tag'] else 'N', e['time'], e['file'][-12:]))

    print('\n【三】结论')
    print('-' * 78)
    tot = broken + kept + unknown
    print('听牌档共 %d 次：拆掉 %d / 换保向听牌 %d / 未知 %d'
          % (tot, broken, kept, unknown))
    if kept == 0 and broken > 0:
        print('⇒ **r57.84 的立论不成立**：')
        print('   「保向听组有多张时，否决只是换另一张保向听牌，听牌没丢」——')
        print('   实测一次都没发生。原因在代码里：')
        print('     `_d_keep = min(danger for r in _keep2)`')
        print('     否决条件 `_d_keep >= _min_keep(>=9)`')
        print('     ⇒ keep2 **每一张**都 >= 9 > 守门阈值 ⇒ 全部被压到队尾')
        print('     ⇒ 否决分支又**不重分区** `results` ⇒ Top1 必是 drop2')
        print('   ⇒ 「否决」和「拆听牌」是同一件事，`keep_unique=len(_keep2)==1`')
        print('     这个判据漏掉了 len>=2 的全部情形。')

    # 未听牌档里也拆向听的情况
    print('\n【四】未听牌档（C）里，否决后是否退了向听')
    print('-' * 78)
    c_broken = sum(1 for e in buckets['C_未听牌']
                   if e['rec'] is not None and e['rec'] not in e['keep'])
    print('未听牌档 %d 次，其中推荐不在保向听组 = %d 次（退向听）'
          % (len(buckets['C_未听牌']), c_broken))


if __name__ == '__main__':
    main()
