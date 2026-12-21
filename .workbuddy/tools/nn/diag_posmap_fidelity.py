# -*- coding: utf-8 -*-
"""`pos_map` 对齐保真度：review 的每条记录是否真的落到"同一张牌"的 dahai 上。

★★ 为什么要单独量这个★★
`detect_layout()` 的 `pos_map` 是**贪心子序列匹配**（从当前位置往后 ±6 张里
找 pai 相同的）。一旦某一步找错，后面整条链会顺移 —— 表现不是报错，而是
"在错误的那一手上问引擎"，于是引擎说"没得鸣/没听牌"，看起来像引擎判断差。

这一份只回答一个问题：`evs[pos_map[idx]]['pai'] == review[idx]['trigger_pai']`
的比例是多少。低于 95% 就说明对齐不可信，审计的样本要打折看。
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


def main():
    rev = load_review()
    files = sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson')))
    tot = hit = 0
    per_game = []
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        rec = rev.get(name)
        if not rec:
            continue
        evs = [e for e in iter_game_events(path) if e.get('type') == 'dahai']
        pos_map, _seat = detect_layout(path, rec)
        n = h = 0
        for r in rec:
            i = int(r['idx'])
            p = pos_map.get(i)
            if p is None or p >= len(evs):
                n += 1
                continue
            n += 1
            a = str(evs[p].get('pai') or '')
            b = str(r.get('trigger_pai') or '')
            if a == b or a.replace('r', '') == b.replace('r', ''):
                h += 1
        if n:
            tot += n
            hit += h
            per_game.append((h / n, name, n))
    print('review 记录 %d 条，pai 对齐 %d 条 ⇒ %.2f%%'
          % (tot, hit, 100.0 * hit / max(tot, 1)))
    per_game.sort()
    print('\n对齐率最低的 15 局：')
    for r, name, n in per_game[:15]:
        print('  %-34s %.0f%%  (n=%d)' % (name, 100 * r, n))
    bad = sum(1 for r, _n, _c in per_game if r < 0.9)
    print('\n对齐率 <90%% 的局数：%d / %d' % (bad, len(per_game)))
    print('对齐率分布：%s'
          % Counter(round(r, 1) for r, _n, _c in per_game).most_common(8))


if __name__ == '__main__':
    main()
