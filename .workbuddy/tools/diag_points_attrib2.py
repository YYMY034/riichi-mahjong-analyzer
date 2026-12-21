# -*- coding: utf-8 -*-
"""点数归因 v2 —— 修正归因逻辑（v1 把"我没参与"误判成"我放铳"）

★v1 的 bug★
  v1 用 "负数座位数 >= 2 ⇒ 自摸" 区分荣和/自摸。
  但 1000 点的小荣和只有**一个**座位为负 ⇒ 被误判成"我放铳"，
  即使那个负座位根本不是我（我的 delta = 0）。

★v2 正确判据★
  1. 我的 delta >= 0 且我不在 hules 里  ⇒ **我没参与**（别家互点/擦炮）
  2. 我在 hules 里                     ⇒ **我和牌**
  3. 我的 delta < 0：
       · 负数座位恰好 1 个（就是我）     ⇒ **我放铳**
       · 负数座位 >= 2 个                ⇒ **被自摸**（按点数比例分摊）
  4. 立直棒（-1000 但我没放铳也没参与）→ 单列，不算放铳
"""
import json, sys, glob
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


def classify(x, my):
    """→ (类别, 我的delta)"""
    delta = x.get('delta')
    if not isinstance(delta, list) or len(delta) != 4:
        return None, 0
    dm = delta[my]
    hules = x.get('hules') or []
    seats = [h.get('seat') for h in hules if h.get('seat') is not None]

    if x.get('tag') == 'ryukyoku':
        return ('流局罚符', dm)
    if my in seats:
        return ('我和牌', dm)
    if dm >= 0:
        return ('我没参与(别家互点/擦炮)', dm)
    # dm < 0
    neg = [i for i in range(4) if delta[i] < 0]
    win = [i for i in range(4) if delta[i] > 0]
    if len(neg) >= 2:
        return ('被自摸', dm)
    if len(neg) == 1 and neg[0] == my:
        return ('我放铳', dm)
    return ('其他负分(立直棒等)', dm)


for day in ['20261026', '20261027']:
    ses = sessions_of(day)
    agg = defaultdict(int)
    cnt = defaultdict(int)
    print()
    print('=' * 96)
    print('%s  点数归因' % day)
    print('=' * 96)
    for ss, (d, evs, sh) in sorted(ses.items()):
        my = d.get('my_seat_no')
        if my is None:
            continue
        rows = []
        for x in sh:
            k, dm = classify(x, my)
            if k is None:
                continue
            rows.append((k, dm))
            agg[k] += dm
            cnt[k] += 1
        net = sum(dm for _, dm in rows)
        print()
        print('▌局 %s  %s点/第%s名  净%+d'
              % (str(ss)[-6:], d.get('final_point'), d.get('final_rank'), net))
        for k in ['我和牌', '我放铳', '被自摸', '我没参与(别家互点/擦炮)',
                  '流局罚符', '其他负分(立直棒等)']:
            sub = [dm for kk, dm in rows if kk == k]
            if sub:
                print('   %-28s %2d 次  合计 %+7d' % (k, len(sub), sum(sub)))

    print()
    print('-' * 96)
    print('%s 汇总' % day)
    print('-' * 96)
    for k in ['我和牌', '我放铳', '被自摸', '我没参与(别家互点/擦炮)',
              '流局罚符', '其他负分(立直棒等)']:
        if cnt[k]:
            print('  %-28s %2d 次  合计 %+8d' % (k, cnt[k], agg[k]))
    net = sum(agg.values())
    print('  %-28s %s %+8d' % ('净变化', ' ', net))
    if agg['我放铳'] or agg['被自摸']:
        L, T = abs(agg['我放铳']), abs(agg['被自摸'])
        print()
        print('  ★失分构成（只看放铳+被自摸）★')
        print('     我放铳 %6d 占 %.0f%%' % (L, 100.0 * L / (L + T)))
        print('     被自摸 %6d 占 %.0f%%' % (T, 100.0 * T / (L + T)))
    if agg['我和牌']:
        print('  ★收入★  我和牌 +%d，抵扣失分后净 %+d'
              % (agg['我和牌'], net))
