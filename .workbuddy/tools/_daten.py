# -*- coding: utf-8 -*-
"""打点对比：和了平均得点 / 放铳平均失点 / 被自摸平均失点。
用 score_history 的 delta[me] 与 old/scores 差值。（只取每 session 最大文件）"""
import collections, glob, json, sys
sys.stdout.reconfigure(encoding='utf-8')

for DAY in sys.argv[1:]:
    best = {}
    for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        if d.get('final_rank') is None:
            continue
        k = (d.get('session_start') or '')[:19]
        if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
            best[k] = (p, d)
    W, D, T = [], [], []
    for k in best:
        d = best[k][1]
        me = d.get('my_seat_no')
        sh = d.get('score_history') or []
        for i, s in enumerate(sh):
            if s.get('tag') != 'hule':
                continue
            dl = s.get('delta') or []
            if me is None or me >= len(dl):
                continue
            v = dl[me]
            if v > 0:
                W.append(v)
            elif v < 0:
                if sum(1 for x in dl if x < 0) == 1:
                    D.append(-v)
                else:
                    T.append(-v)
    f = lambda a: (len(a), sum(a) / len(a) if a else 0)
    nw, aw = f(W); nd, ad = f(D); nt, at = f(T)
    print('%-10s 和了 %3d 次 均 +%6.0f 点 | 放铳 %3d 次 均 -%5.0f 点 | 被自摸 %3d 次 均 -%5.0f 点 | 净值 %+6.0f'
          % (DAY, nw, aw, nd, ad, nt, at, sum(W) - sum(D) - sum(T)))
