# -*- coding: utf-8 -*-
"""按局（而不是按 session）解析座位，重算和率/放铳/立直/听牌。

为什么必须重算：雀魂**每场换座**，而 `replay.final_rank/my_seat_no` 只记
最后一场的座位。`_sess_rate2.py` 拿 `my_seat_no` 套整个 session，
第一场的分数增量就全算到别人头上（11-02 早上因此虚报放铳 15.4%，真实 0%）。

口径：
  * 座位：取 `摸牌诊断: ... my_seat=N`，**按局（对局初始化）分段**取该段众数
  * 分数增量：`score_history` 的 `delta[my_seat]`，同一局的 `new_round` 之间
  * 和牌/放铳：delta>0 ⇒ 我胜；delta<0 且只有一个负数 ⇒ 我放铳；多负数 ⇒ 被自摸
  * 立直：`📌 [雀魂] 我已立直`
  * 听牌：`🛡️ 保向听`（同一局出现过即算）
"""
import collections
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')

MY_SEAT = re.compile(r'my_seat=(\d)')


def analyse(path):
    d = json.load(open(path, encoding='utf-8'))
    ev = d.get('events') or []
    msgs = [((e.get('details') or {}).get('message') or '') for e in ev]

    # ── 1. 逐局座位：按「对局初始化」切段，段内取 my_seat 众数 ──
    # ★首段必须从**第一条**对局初始化起算★：它前面还有一段「进程启动 →
    # 第一局开始」的前奏（里面偶尔也有一两条 my_seat），把它当成一局会让
    # 局数多 1（早上因此算成 14 局，实际 13 局）。
    first = next((i for i, m in enumerate(msgs) if '对局初始化' in m), 0)
    segs = []          # [(start_idx, end_idx)]
    cur = first
    for i, m in enumerate(msgs):
        if '对局初始化' in m and i > first:
            segs.append((cur, i))
            cur = i
    segs.append((cur, len(msgs)))

    seat_of_seg = []
    for a, b in segs:
        c = collections.Counter()
        for m in msgs[a:b]:
            mm = MY_SEAT.search(m)
            if mm:
                c[int(mm.group(1))] += 1
        seat_of_seg.append(c.most_common(1)[0][0] if c else None)

    # ── 2. 分数增量：把 score_history 按 new_round 分组成「局」 ──
    sh = d.get('score_history') or []
    rounds = []        # 每局: {'seat':.., 'delta':[..], 'tag':..}
    for s in sh:
        if s.get('tag') == 'new_round':
            rounds.append([])
        elif s.get('tag') in ('hule', 'liuju') and rounds:
            rounds[-1].append(s)
    # score_history 里的局序 与 对局初始化 的局序 一一对应（都按开打顺序）
    n = min(len(rounds), len(seat_of_seg))

    st = collections.Counter()
    for i in range(n):
        seat = seat_of_seg[i]
        for s in rounds[i]:
            dl = s.get('delta')
            if not dl or seat is None or seat >= len(dl):
                continue
            v = dl[seat]
            if v > 0:
                st['win'] += 1
            elif v < 0:
                if sum(1 for x in dl if x < 0) == 1:
                    st['deal'] += 1
                else:
                    st['tsumo_pay'] += 1
            else:
                st['no_result'] += 1

    # ── 3. 立直/听牌：按段归属 ──
    for i, (a, b) in enumerate(segs):
        body = msgs[a:b]
        if any('📌 [雀魂] 我已立直' in m for m in body):
            st['my_riichi'] += 1
        if any('🛡️ 保向听' in m for m in body):
            st['tenpai'] += 1

    st['rounds'] = len(segs)
    st['seats'] = seat_of_seg
    st['rank'] = d.get('final_rank')
    st['session'] = (d.get('session_start') or '')[:19]
    st['file'] = os.path.basename(path)
    return st


def best_per_session(day):
    best = {}
    for p in sorted(glob.glob(os.path.join(
            LOGS, 'replay_%s_*_game_end.json' % day))):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        if d.get('final_rank') is None:
            continue
        k = (d.get('session_start') or '')[:19]
        if k not in best or d.get('total_events', 0) > best[k][1]:
            best[k] = (p, d.get('total_events', 0))
    return best


def show(tag, s):
    r = max(1, s['rounds'])
    print('【%s】%s  (%d 局)' % (tag, s['session'], s['rounds']))
    print('  座位序列: %s' % ''.join(str(x) for x in s['seats']))
    print('  和牌 %-2d (%.1f%%)   放铳 %-2d (%.1f%%)   被自摸 %-2d   无结果 %d'
          % (s['win'], 100.0 * s['win'] / r, s['deal'], 100.0 * s['deal'] / r,
             s['tsumo_pay'], s['no_result']))
    print('  和-铳 %+d (%.1fpp)   立直 %d (%.1f%%)   到过听牌 %d (%.1f%%)'
          % (s['win'] - s['deal'], 100.0 * (s['win'] - s['deal']) / r,
             s['my_riichi'], 100.0 * s['my_riichi'] / r,
             s['tenpai'], 100.0 * s['tenpai'] / r))
    print()


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else '20261102'
    for k in sorted(best_per_session(day)):
        show('', analyse(best_per_session(day)[k][0]))


if __name__ == '__main__':
    main()
