# -*- coding: utf-8 -*-
"""查 25 条空裁决的成因：`n_hand=0` 说明**审计侧的手牌跟踪空了**。

不是引擎的问题 —— 手牌为空时 `_evaluate_riichi` 自然产不出判断。
但"为什么空"有两种可能，改法完全不同：
  ① `detect_layout` 认错了我的座位 ⇒ `tehais[my_seat]` 是别人的（不该空）
  ② 该局 `tehais[my_seat]` 本身全是 '?'（牌谱没给）⇒ 数据侧缺，无解
  ③ `hand` 中途被清空（`end_kyoku` 之后又来 dahai）⇒ 事件流错位
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, TOOLS)

from replay_export import (MJAI_DIR, detect_layout, iter_game_events,  # noqa: E402
                           load_review)

GAMES = ('mjai_20261024_20372_g12', 'mjai_20261021_21365_g17',
         'mjai_20261024_15351_g03')


def main():
    rev = load_review()
    for g in GAMES:
        path = os.path.join(MJAI_DIR, g + '.mjson')
        if not os.path.exists(path):
            print('!! 缺文件 %s' % path)
            continue
        rec = rev.get(g)
        print('=' * 90)
        print('%s  review 条数 %s' % (g, len(rec) if rec else None))
        if rec:
            pos_map, my_seat = detect_layout(path, rec)
            print('  detect_layout: my_seat=%s, pos_map 大小=%d'
                  % (my_seat, len(pos_map)))
        else:
            my_seat = None
            print('  !! 没有 review ⇒ detect_layout 用不了')
        # 逐局打印 start_kyoku 里我那一手
        ky = 0
        for ev in iter_game_events(path):
            if ev.get('type') == 'start_kyoku':
                ky += 1
                th = ev.get('tehais') or []
                lens = [len([x for x in (h or []) if x != '?']) for h in th]
                me = (th[my_seat] if my_seat is not None
                      and my_seat < len(th) else [])
                n_me = len([x for x in me if x != '?'])
                if n_me == 0:
                    print('  局%d oya=%s 各家可见张数=%s  ★我(%s)可见 0 张'
                          % (ky, ev.get('oya'), lens, my_seat))
                else:
                    print('  局%d oya=%s 各家可见张数=%s  我 %d 张'
                          % (ky, ev.get('oya'), lens, n_me))


if __name__ == '__main__':
    main()
