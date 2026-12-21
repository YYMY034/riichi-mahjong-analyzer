# -*- coding: utf-8 -*-
"""点数账本 —— 用 score_history 的 delta 精确算"我"的得失

核心口径（不猜，直接读服务器下发的分数变化）：
  · 每局 hule/ryukyoku 事件带 `delta` 数组（4 座位），`old` 是变化前分数
  · 我的座位 = 我的分数从 old 到 scores 的那一位…… 但座位号不可靠！
    ⇒ 改用**恒等式反解**：delta 与 old 的差必须等于 scores - old，
      且 `hules` 里的 seat 给出和牌者 ⇒ 再结合"我方座位是全程固定的
      那个使 我在每局都出现" 的位次不稳。
    ★更稳的办法：`my_seat_no` 在 10-26/10-27 是可信的（有值），
      10-21~10-25 是 None ⇒ 那几天用"累计得分最高的变化匹配"排除。
      本脚本只处理 my_seat_no 有值的日子，并明确标出可信度。
"""
import json, sys, glob, os
from collections import defaultdict
sys.stdout.reconfigure(encoding='utf-8')

DAYS = ['20261021', '20261022', '20261023', '20261024',
        '20261025', '20261026', '20261027']


def sessions_of(day):
    ses = {}
    for fp in sorted(glob.glob('logs/replay_%s_*_game_end.json' % day)):
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        ss = d.get('session_start') or fp
        evs = d.get('events') or []
        sh = d.get('score_history') or []
        prev = ses.get(ss)
        # 取"最完整"的一份（事件数最多）
        if prev is None or len(evs) > len(prev[1]):
            ses[ss] = (d, evs, sh)
    return ses


print('=' * 92)
print('每日总分净变化（我）—— 直接读 final 与各局 delta')
print('=' * 92)
print('%-9s %4s %9s %9s %10s %10s %8s'
      % ('日期', '对局', '起始点', '结束点', '净变化', '场均净变化', '座位可信'))
print('-' * 92)

allrows = []
for day in DAYS:
    ses = sessions_of(day)
    start_tot = end_tot = 0
    n = 0
    trust = 'NO'
    for ss, (d, evs, sh) in ses.items():
        my = d.get('my_seat_no')
        fs = d.get('final_scores')
        if my is None or not fs or len(fs) != 4:
            continue
        trust = 'YES'
        # 起始分：score_history 第一条 new_round 的 scores[my]
        first = next((x for x in sh if x.get('tag') == 'new_round'
                      and isinstance(x.get('scores'), list)), None)
        if not first:
            continue
        st = first['scores'][my]
        en = fs[my]
        start_tot += st
        end_tot += en
        n += 1
        allrows.append((day, ss, st, en, en - st))

    if n:
        print('%-9s %4d %9d %9d %+10d %+10.0f %8s'
              % (day, n, start_tot, end_tot, end_tot - start_tot,
                 (end_tot - start_tot) / n, trust))
    else:
        print('%-9s %4d %9s %9s %10s %10s %8s'
              % (day, len(ses), '-', '-', '-', '-', 'NO(座位未知)'))

print()
print('=' * 92)
print('逐局明细（仅座位号可信的日子）')
print('=' * 92)
print('%-9s %-8s %8s %8s %9s %7s'
      % ('日期', '局', '起始', '结束', '净变化', '顺位'))
print('-' * 92)
for day in ['20261026', '20261027']:
    ses = sessions_of(day)
    for ss, (d, evs, sh) in sorted(ses.items()):
        my = d.get('my_seat_no')
        fs = d.get('final_scores')
        if my is None or not fs:
            continue
        first = next((x for x in sh if x.get('tag') == 'new_round'
                      and isinstance(x.get('scores'), list)), None)
        if not first:
            continue
        st, en = first['scores'][my], fs[my]
        print('%-9s %-8s %8d %8d %+9d %7s'
              % (day, str(ss)[-6:], st, en, en - st, d.get('final_rank')))
