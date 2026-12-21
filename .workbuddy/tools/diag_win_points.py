# -*- coding: utf-8 -*-
"""查两件事：
  A. 我和牌的番数/点数分布（用 delta 反推，不依赖日志文本）
  B. 听牌到达率与和牌速度（从 system_log 的 "手牌更新" + 向听/听牌标记提取）

★番数反推口径★
  荣和：支付方付 X，和牌者得 X；子家荣和点数 = 基本点×4，
        基本点 = 符×2^(2+番)。自摸则三家分摊。
  我们不反推"番符"，直接看**点数分布**（这是最终目的，番数是中间量）：
    · 1000 / 1300 / 2000 / 2600 / 3900 / 5200 / 7700 / 8000 / 12000 / 16000 / 18000...
  并按点数档位归类，直接回答"是不是大量小牌"。
"""
import json, sys, glob
from collections import Counter, defaultdict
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
    delta = x.get('delta')
    if not isinstance(delta, list) or len(delta) != 4:
        return None, 0, False
    dm = delta[my]
    hules = x.get('hules') or []
    seats = [h.get('seat') for h in hules if h.get('seat') is not None]
    is_tsumo = False
    if my in seats:
        # 判自摸：三家都负
        neg = [i for i in range(4) if delta[i] < 0 and i != my]
        is_tsumo = (len(neg) >= 3)
        return ('我和牌', dm, is_tsumo)
    if dm >= 0:
        return ('未参与', 0, False)
    neg = [i for i in range(4) if delta[i] < 0]
    if len(neg) >= 2:
        return ('被自摸', dm, True)
    if len(neg) == 1 and neg[0] == my:
        return ('我放铳', dm, False)
    return ('其他', dm, False)


def bucket(v):
    """按日麻标准点数档归类"""
    a = abs(v)
    if a <= 0:
        return '0'
    if a < 1500:
        return '1) <1500 (1番)'
    if a < 2500:
        return '2) 1500-2499 (2番)'
    if a < 4000:
        return '3) 2500-3999 (2-3番)'
    if a < 6000:
        return '4) 4000-5999 (3-4番)'
    if a < 8000:
        return '5) 6000-7999 (4-5番)'
    if a < 12000:
        return '6) 8000-11999 (满贯)'
    if a < 18000:
        return '7) 12000-17999 (跳满)'
    return '8) >=18000 (倍满+)'


for scope, days in [('10-26', ['20261026']), ('10-27', ['20261027']),
                    ('两日合并', ['20261026', '20261027'])]:
    win_pts = []
    lose_pts = []
    tsumo_n = ron_n = 0
    for day in days:
        ses = sessions_of(day)
        for ss, (d, evs, sh) in ses.items():
            my = d.get('my_seat_no')
            if my is None:
                continue
            for x in sh:
                k, dm, ist = classify(x, my)
                if k is None:
                    continue
                if k == '我和牌':
                    win_pts.append(dm)
                    if ist:
                        tsumo_n += 1
                    else:
                        ron_n += 1
                elif k == '我放铳':
                    lose_pts.append(abs(dm))

    print()
    print('=' * 88)
    print('%s  和牌 / 放铳 点数分布' % scope)
    print('=' * 88)
    print('和牌 %d 次（荣和 %d / 自摸 %d），放铳 %d 次'
          % (len(win_pts), ron_n, tsumo_n, len(lose_pts)))
    print()
    print('%-28s %8s %8s %8s %10s'
          % ('点数档', '和牌次数', '占比', '放铳次数', '放铳占比'))
    print('-' * 88)
    wb = Counter(bucket(v) for v in win_pts)
    lb = Counter(bucket(v) for v in lose_pts)
    allk = sorted(set(wb) | set(lb))
    for k in allk:
        wn, ln = wb.get(k, 0), lb.get(k, 0)
        print('%-28s %8d %7.1f%% %8d %9.1f%%'
              % (k, wn, 100.0 * wn / max(1, len(win_pts)),
                 ln, 100.0 * ln / max(1, len(lose_pts))))
    if win_pts:
        print('-' * 88)
        print('%-28s %8s %8s' % ('平均', '%d' % (sum(win_pts) / len(win_pts)),
                                 '%d' % (sum(lose_pts) / max(1, len(lose_pts)))))
