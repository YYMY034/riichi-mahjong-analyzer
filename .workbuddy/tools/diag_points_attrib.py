# -*- coding: utf-8 -*-
"""点数归因：每一局我掉了多少点，其中多少是"我放铳"，多少是"我没和牌"

数据源：score_history 的 hule 事件
  每个 hule 有：delta[4]（含立直棒/本场）、hules[{seat, ...}]（和牌者座位）
  我们能用 delta 直接算：
    · 我在该局的总 delta（负=输）
    · 我是放铳者时的 delta（放铳损失，通常 = -(和牌点数)）
    · 我是和牌者时的 delta（得分）
    · 剩余 = 别人互相点炮我没参与（擦炮/被自摸/流局罚符）

        ★关键判据★
  若某个 hule 的 hules[0].seat == 我的座位 且 delta[我] < 0
  ⇒ 这是"我被别人自摸"或"我放铳"。区分方法：
     若另一个座位 delta 显著为正且等于该座位得分 ⇒ 荣和（我放铳）
     若三家都负、只有一家正且正数 = 三家负和 ⇒ 自摸
"""
import json, sys, glob, os
from collections import defaultdict
sys.stdout.reconfigure(encoding='utf-8')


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
        if prev is None or len(evs) > len(prev[1]):
            ses[ss] = (d, evs, sh)
    return ses


for day in ['20261026', '20261027']:
    ses = sessions_of(day)
    print()
    print('=' * 100)
    print('%s  逐局点数归因' % day)
    print('=' * 100)
    for ss, (d, evs, sh) in sorted(ses.items()):
        my = d.get('my_seat_no')
        if my is None:
            continue
        print()
        print('▌局 %s  最终 %s 点 / 第 %s 名'
              % (str(ss)[-6:], d.get('final_point'), d.get('final_rank')))
        print('   %-6s %-22s %-10s %-10s %s'
              % ('时点', '事件', '我的delta', '和牌者', '归因'))
        print('   ' + '-' * 92)

        lost_ron = 0      # 我放铳
        lost_tsumo = 0    # 我被自摸
        gain_mine = 0     # 我和牌
        lost_other = 0    # 别家互点（我只付立直棒/本场或不参与）
        for x in sh:
            tag = x.get('tag')
            delta = x.get('delta')
            old = x.get('old')
            nc = x.get('scores')
            if not isinstance(delta, list) or len(delta) != 4:
                continue
            if tag not in ('hule', 'ryukyoku'):
                continue
            dm = delta[my]
            hules = x.get('hules') or []
            seats = [h.get('seat') for h in hules if h.get('seat') is not None]
            # 归因
            if not seats:
                why = '流局/罚符'
                lost_other += dm
            elif my in seats:
                why = '★我和牌'
                gain_mine += dm
            else:
                winner = seats[0]
                others_neg = [i for i in range(4)
                              if i != winner and delta[i] < 0]
                if len(others_neg) >= 2:
                    why = '被自摸(玩家%d)' % winner
                    lost_tsumo += dm
                else:
                    why = '我放铳→玩家%d' % winner
                    lost_ron += dm
            print('   %-6s %-22s %-10s %-10s %s'
                  % (str(x.get('kyoku', '-')), tag,
                     '%+d' % dm if dm is not None else '-',
                     ','.join('P%d' % s for s in seats) or '-', why))

        print('   ' + '-' * 92)
        total = sum(delta[i] for x in sh
                    if isinstance(x.get('delta'), list)
                    and len(x['delta']) == 4 for i in [my])
        print('   合计: %+d   其中 我放铳 %+d / 被自摸 %+d / 我和牌 %+d / 其他 %+d'
              % (total, lost_ron, lost_tsumo, gain_mine, lost_other))

    # 汇总
    L = T = G = O = 0
    for ss, (d, evs, sh) in ses.items():
        my = d.get('my_seat_no')
        if my is None:
            continue
        for x in sh:
            delta = x.get('delta')
            if not isinstance(delta, list) or len(delta) != 4:
                continue
            if x.get('tag') not in ('hule', 'ryukyoku'):
                continue
            dm = delta[my]
            hules = x.get('hules') or []
            seats = [h.get('seat') for h in hules if h.get('seat') is not None]
            if not seats:
                O += dm
            elif my in seats:
                G += dm
            else:
                winner = seats[0]
                others_neg = [i for i in range(4) if i != winner and delta[i] < 0]
                if len(others_neg) >= 2:
                    T += dm
                else:
                    L += dm
    print()
    print('=' * 100)
    print('%s 汇总: 我放铳 %+d | 被自摸 %+d | 我和牌 %+d | 流局等其他 %+d | 净 %+d'
          % (day, L, T, G, O, L + T + G + O))
    print('       失分构成: 放铳占 %.0f%%  被自摸占 %.0f%%'
          % (100.0 * abs(L) / max(1, abs(L) + abs(T)),
             100.0 * abs(T) / max(1, abs(L) + abs(T)))) if (L or T) else None
