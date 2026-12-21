# -*- coding: utf-8 -*-
"""_diag_tool_activity.py —— ★10/26~10/28 凹陷：工具那几天到底"帮了几手"★

为什么换这个指标
----------------
上一版想量"座位锁定滞后"，但只有 ~28% 的局有 `对局初始化` 行，
同日对照 lag>=1 只有 14 局 ⇒ 指标不合格，已弃用。

改用**行为量**（不依赖任何座位字段，也不依赖解析成功率）：
  每局里，程序到底自动打了几手牌？
    · `🤖 自动出牌：X 已注入`          = 自动打牌
    · `🤖 自动碰/吃/杠已注入`          = 自动副露
    · `🤖 自动跳过吃/碰/杠已注入`       = 自动过
    · `🧠 智能分析完成`                = 给出了推荐
    · `📡 服务器允许的操作`            = 轮到我
  还有 `⏳ 手牌 13 张（未摸牌）` 之类说明分析被跳过的行。

若 10/26~10/28 的"每局自动出牌数 / 每局分析数"明显下降，
那就是**工具真的少帮忙了**，和"手变慢"直接对得上。
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
from collections import defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')

RE_NR = 'ActionNewRound -> new_round'
RE_HU = 'ActionHule -> hule'
RE_NT = 'ActionNoTile -> notile'
RE_LJ = 'ActionLiuJu -> liuju'

PAT = {
    'auto_disc': re.compile(r'🤖 自动出牌：'),
    'auto_meld': re.compile(r'🤖 自动(?:碰|吃|杠)'),
    'auto_skip': re.compile(r'🤖 自动跳过'),
    'analyze': re.compile(r'🧠 智能分析完成'),
    'allow_op': re.compile(r'📡 \[雀魂\] 服务器允许的操作'),
    'skip13': re.compile(r'⏳ 手牌 13 张（未摸牌）'),
    'meld_opp': re.compile(r'🔔 碰杠吃机会'),
}


def main():
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    per_day = defaultdict(lambda: defaultdict(int))
    kyoku = defaultdict(int)
    for lp in files:
        day = os.path.basename(lp).split('_')[1]
        d = json.load(io.open(lp, encoding='utf-8'))
        for e in (d.get('events') or []):
            m = ((e.get('details') or {}).get('message') or '')
            if not m:
                continue
            if RE_NR in m:
                kyoku[day] += 1
            for k, p in PAT.items():
                if p.search(m):
                    per_day[day][k] += 1

    print('=' * 96)
    print('每天的"工具活跃度"（每局均值）')
    print('=' * 96)
    keys = ['auto_disc', 'auto_meld', 'auto_skip', 'analyze', 'allow_op', 'skip13', 'meld_opp']
    lab = {'auto_disc': '自动出牌', 'auto_meld': '自动副露', 'auto_skip': '自动过',
           'analyze': '给推荐', 'allow_op': '轮到我', 'skip13': '13张跳过',
           'meld_opp': '鸣牌机会'}
    print('\n%-9s %5s ' % ('日期', '局') + ' '.join('%8s' % lab[k] for k in keys))
    for day in sorted(per_day):
        n = kyoku[day] or 1
        print('%-9s %5d ' % (day, kyoku[day])
              + ' '.join('%8.2f' % (per_day[day][k] / float(n)) for k in keys))

    print('\n【按 10/26 分界】')
    for grp, sel in (('10/21~10/25', lambda d: d <= '20261025'),
                     ('10/26~10/28', lambda d: '20261026' <= d <= '20261028'),
                     ('10/29', lambda d: d == '20261029')):
        n = sum(kyoku[d] for d in kyoku if sel(d)) or 1
        line = []
        for k in keys:
            s = sum(per_day[d][k] for d in per_day if sel(d))
            line.append('%s=%.2f' % (lab[k], s / float(n)))
        print('  %-12s 局=%4d  %s' % (grp, n, '  '.join(line)))

    print('\n【关键比值】自动出牌 / 轮到我')
    for day in sorted(per_day):
        a = per_day[day]['auto_disc']
        b = per_day[day]['allow_op'] or 1
        print('  %s  自动出牌 %5d / 轮到我 %5d = %5.1f%%'
              % (day, a, per_day[day]['allow_op'], 100.0 * a / b))
    print('=' * 96)


if __name__ == '__main__':
    main()
