# -*- coding: utf-8 -*-
"""按 session 统计和率/放铳/被自摸 —— 正确口径：

replay 文件的 score_history 是**整个 session 累积**的，
所以每个 session 只取「events 最多」的那一个文件，直接读全量 score_history。
（之前用 last_game_slice 逐场切会漏掉一部分，已废弃。）

★★★ 2026-11-02 发现口径错误，本脚本的「和率/放铳」不可直接引用 ★★★

`me = d.get('my_seat_no')` 取的是**最后一场**的座位（顶层标量），
而雀魂**每场换座**。拿它套整段 score_history ⇒ 除了最后一场，
其余各场都在看别人的分数。

实测偏差（按天聚合）：
    20261101  旧 16.7% / 19.4%  →  真 23.9% / —
    20261102  旧 23.7% / 14.4%  →  真 24.7% /  9.3%
10-30 之前偏差更大（10-26 旧 21.2% 真 20.2%，10-28 旧 15.1% 真 13.2%）。

★替代口径（推荐）★
  * **和率**：直接数 `🎉 我荣和` / `🎉 我自摸` 事件，**完全不需要座位**
    （`grep -c` 即可），这是最稳的。
  * **放铳/听牌/立直**：用 `.workbuddy/tools/session_metrics_by_round.py`
    （按「对局初始化」分段、段内取 `摸牌诊断 my_seat=N` 众数）。
  * 两个口径在 10-28/10-29/11-01/11-02 上一致；10-26 不一致
    （分段与 score_history 局序对不齐），那种情况只信事件口径。

本脚本保留是为了**逐 session 的场数/局数**（那两个数是可靠的）。
"""
import collections, glob, json, os, sys
sys.stdout.reconfigure(encoding='utf-8')

DAYS = sys.argv[1:] or ['20261028', '20261029', '20261030', '20261031']

for DAY in DAYS:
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

    print('=' * 96)
    print('逐 session 口径（%s）' % DAY)
    print('=' * 96)
    print('%-20s %4s %5s | %6s %6s %6s %6s %6s' % (
        'session', '场', '局', '和率', '放铳', '被摸', '别家', '无结果'))
    print('-' * 96)
    T = collections.Counter()
    for k in sorted(best):
        p, d = best[k]
        sh = d.get('score_history') or []
        me = d.get('my_seat_no')
        n_round = 0
        win = deal = tsu = oth = 0
        cur = False
        for s in sh:
            t = s.get('tag')
            if t == 'new_round':
                n_round += 1
                cur = True
            elif t in ('hule', 'liuju'):
                if not cur:
                    continue
                cur = False
                if t == 'liuju':
                    continue
                dl = s.get('delta') or []
                v = dl[me] if me is not None and me < len(dl) else 0
                if v > 0:
                    win += 1
                elif v < 0:
                    if sum(1 for x in dl if x < 0) == 1:
                        deal += 1
                    else:
                        tsu += 1
                else:
                    oth += 1
        ngame = len(best[k][1].get('x') or []) or 0
        # 场数 = 该 session 的文件数
        cnt = sum(1 for pp in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY))
                  if (json.load(open(pp, encoding='utf-8')).get('session_start') or '')[:19] == k)
        nores = n_round - (win + deal + tsu + oth)
        r = max(1, n_round)
        print('%-20s %4d %5d | %5.1f%% %5.1f%% %5.1f%% %5.1f%% %5d' % (
            k, cnt, n_round, 100.0 * win / r, 100.0 * deal / r,
            100.0 * tsu / r, 100.0 * oth / r, max(0, nores)))
        for key, val in (('ng', cnt), ('n', n_round), ('win', win), ('deal', deal),
                         ('tsu', tsu), ('oth', oth)):
            T[key] += val
    r = max(1, T['n'])
    print('-' * 96)
    print('%-20s %4d %5d | %5.1f%% %5.1f%% %5.1f%% %5.1f%%' % (
        '合计', T['ng'], T['n'], 100.0 * T['win'] / r, 100.0 * T['deal'] / r,
        100.0 * T['tsu'] / r, 100.0 * T['oth'] / r))
    print()
