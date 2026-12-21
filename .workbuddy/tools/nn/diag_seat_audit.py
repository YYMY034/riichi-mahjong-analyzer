# -*- coding: utf-8 -*-
"""全量体检：`detect_layout` 认的座位，和牌谱里"真有 13 张手牌"的座位是否一致。

★★ 为什么必须查★★
2026-10-28 的审计里有 25 条立直决策的 `verdict` 是空的，追下去发现
`n_hand=0` —— 审计侧的手牌跟踪是空的。再追下去：`detect_layout()`
在 `mjai_20261024_20372_g12` 上返回 `my_seat=1`，可牌谱里 13 张可见
手牌在 **座位 2**；`21365_g17` 返回 1，实际在 **座位 3**。

座位一错，这一局所有决策（立直**和**副露）都是拿别人的视角在问引擎，
结论全部作废。所以这不是"25 条立直"的小事，而是**整份审计的样本
有效性**问题 —— 必须先量清污染面有多大。
"""
import glob
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, TOOLS)

from replay_export import (MJAI_DIR, detect_layout, iter_game_events,  # noqa: E402
                           load_review)


def visible_seats(path):
    """第一局 start_kyoku 里，各家可见（非 '?'）的手牌张数。"""
    for ev in iter_game_events(path):
        if ev.get('type') == 'start_kyoku':
            th = ev.get('tehais') or []
            return [len([x for x in (h or []) if x != '?']) for h in th]
    return []


def main():
    rev = load_review()
    files = sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson')))
    print('牌谱 %d 个' % len(files))
    ok, bad, norec, multi = 0, [], 0, 0
    pat = Counter()
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        rec = rev.get(name)
        if not rec:
            norec += 1
            continue
        try:
            _pm, seat = detect_layout(path, rec)
        except Exception as e:
            bad.append((name, 'detect 异常 %r' % (e,), None))
            continue
        vis = visible_seats(path)
        if not vis:
            bad.append((name, '无 start_kyoku', None))
            continue
        n_vis = sum(1 for v in vis if v >= 13)
        if n_vis > 1:
            multi += 1
        mine = vis[seat] if seat < len(vis) else -1
        if mine >= 13:
            ok += 1
            pat['ok'] += 1
        else:
            real = [i for i, v in enumerate(vis) if v >= 13]
            bad.append((name, 'detect=%d 实际可见座位=%s 张数=%s'
                        % (seat, real, vis), real))
            pat['bad'] += 1
    print('  座位正确 %d / 认错 %d / 无 review %d / 多座位可见 %d'
          % (ok, len(bad), norec, multi))
    if bad:
        print('\n  认错的牌谱（前 30）：')
        for name, why, real in bad[:30]:
            print('    %-32s %s' % (name, why))
        print('\n  ⇒ 这些局的所有决策（立直 + 副露）都要从审计里剔掉，'
              '否则样本里混着"拿别人视角问引擎"的行。')
    return len(bad), ok


if __name__ == '__main__':
    main()
