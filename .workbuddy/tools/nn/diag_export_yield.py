# -*- coding: utf-8 -*-
"""`pos_map` 修好之后，能多导出多少条训练样本？（不跑引擎，只跑对齐）

★★ 为什么要单独量★★
`real_v5.npz` 只有 **2440 决策 / 355 局**，而 review 里"我方 + 至少两个
dahai 候选"的记录有 **4375 条 / 436 局** —— 回收率只有 **55.8%**。

原因不是"没数据"，是 `pos_map` 错位：
`replay_game()` 用 `qmap[ev_i]` 按**事件下标**挂标签，而 `ev_i` 来自
`pos_map`。旧实现把我方记录映到别家的事件上 ⇒ 那个事件永远不会被当成
"我方出牌"消费，我方真正的那一手则查不到标签 ⇒ **该决策被静默丢弃**
（不是错标，是丢弃 —— 所以旧数据是干净的，只是少了一半）。

这一份用修好的对齐重跑 `replay_game()`（**不调引擎**，秒级），
量出真实可回收量。
"""
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, TOOLS)

from replay_export import (MJAI_DIR, detect_layout, load_review,  # noqa: E402
                           replay_game)


def main():
    rev = load_review()
    files = sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson')))
    n_dec = 0
    games = 0
    per = []
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        rec = rev.get(name)
        if not rec:
            continue
        try:
            pos_map, seat = detect_layout(path, rec)
            out = replay_game(path, seat, rec, pos_map)
        except Exception as e:
            print('  异常 %s: %r' % (name, e))
            continue
        if out:
            games += 1
            n_dec += len(out)
            per.append((len(out), name))
    print('可导出 %d 决策 / %d 局（real_v5 是 2440 / 355）' % (n_dec, games))
    print('  相对 real_v5：决策 +%.0f%%，局数 +%.0f%%'
          % (100 * (n_dec / 2440.0 - 1), 100 * (games / 355.0 - 1)))
    per.sort()
    print('\n决策最少的 8 局（对齐可能有问题的可疑对象）：')
    for n, name in per[:8]:
        print('  %-34s %d' % (name, n))


if __name__ == '__main__':
    main()
