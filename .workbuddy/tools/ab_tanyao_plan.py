# -*- coding: utf-8 -*-
"""ab_tanyao_plan.py —— r57.61 离线 A/B：断幺九承诺到底改了多少手牌

做法：同一批 mjai 回放的**同一批决策点**，分别用
      `ZSMJ_TANYAO_PLAN=0`（旧）与 `=1`（新）跑 `offline_discard_probe.py`，
      再逐点对比 Top1 与"打完之后暗手还剩几张幺九"。

为什么这个指标可信
------------------
「打完之后剩几张幺九」是**手牌状态**，不是分数。
断幺九要成立必须清零，所以这个数直接回答：
    "引擎有没有在真的把幺九清出去"，
而不是"引擎有没有给幺九加分"。分数加了自己骗自己，状态不会。

指标
----
  A. Top1 打幺九的比例（总体 / 开局 6 巡内 / 7 巡以后）
  B. 打完后暗手剩余幺九：均值 + 「清零」占比
  C. Top1 变化率（有多少点是这次改动真改掉的）
  D. 变化点的方向拆分（新打幺九 / 新打中张）

用法：
    python ab_tanyao_plan.py <off.json> <on.json>
"""
import io
import json
import os
import sys
from collections import Counter

HONOR = set('ESWN PFC'.replace(' ', ''))
SUIT = set('mps')


def parse_hand(s):
    """'1m3m5p7sES' -> ['1m','3m','5p','7s','E','S']（'5mr' 的 r 跳过）"""
    out = []
    i = 0
    while i < len(s):
        ch = s[i]
        if ch in HONOR:
            out.append(ch)
            i += 1
            continue
        if ch.isdigit() and i + 1 < len(s) and s[i + 1] in SUIT:
            out.append(ch + s[i + 1])
            i += 2
            continue
        i += 1
    return out


def is_yao(t):
    if t in HONOR:
        return True
    return t[0] in '19'


def load(path):
    return json.load(io.open(path, encoding='utf-8'))


def index_by_point(d):
    """(局名, idx) -> rec（只取有 Top1 的点）"""
    out = {}
    for game, recs in d.items():
        if not recs or recs[0].get('_error'):
            continue
        for r in recs:
            if r.get('empty') or not r.get('my_top1'):
                continue
            out[(game, r['idx'])] = r
    return out


def stat(rows):
    """rows: [(rec_off, rec_on)]"""
    n = len(rows)
    if not n:
        return None
    y_off = sum(1 for a, b in rows if is_yao(a['my_top1']))
    y_on = sum(1 for a, b in rows if is_yao(b['my_top1']))
    rem_off, rem_on, zero_off, zero_on = 0, 0, 0, 0
    changed = 0
    new_yao = new_mid = 0
    for a, b in rows:
        h_off = parse_hand(a.get('hand') or '')
        h_on = parse_hand(b.get('hand') or '')
        # 打完 Top1 之后剩下的幺九张数
        def _rem(h, t1):
            hh = list(h)
            if t1 in hh:
                hh.remove(t1)
            return sum(1 for t in hh if is_yao(t))
        r_off = _rem(h_off, a['my_top1'])
        r_on = _rem(h_on, b['my_top1'])
        rem_off += r_off
        rem_on += r_on
        zero_off += 1 if r_off == 0 else 0
        zero_on += 1 if r_on == 0 else 0
        if a['my_top1'] != b['my_top1']:
            changed += 1
            if is_yao(b['my_top1']) and not is_yao(a['my_top1']):
                new_yao += 1
            elif not is_yao(b['my_top1']) and is_yao(a['my_top1']):
                new_mid += 1
    return {
        'n': n,
        'yao_off': 100.0 * y_off / n, 'yao_on': 100.0 * y_on / n,
        'rem_off': rem_off / float(n), 'rem_on': rem_on / float(n),
        'zero_off': 100.0 * zero_off / n, 'zero_on': 100.0 * zero_on / n,
        'changed': 100.0 * changed / n,
        'new_yao': new_yao, 'new_mid': new_mid,
    }


def show(title, s):
    if not s:
        print('  %s : 无数据' % title)
        return
    print('  %-14s n=%-5d  Top1打幺九 %5.2f%% → %5.2f%% (%+.2f)   '
          '打完剩幺九 %.3f → %.3f (%+.3f)   清零 %5.2f%% → %5.2f%% (%+.2f)'
          % (title, s['n'], s['yao_off'], s['yao_on'], s['yao_on'] - s['yao_off'],
             s['rem_off'], s['rem_on'], s['rem_on'] - s['rem_off'],
             s['zero_off'], s['zero_on'], s['zero_on'] - s['zero_off']))


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    off = index_by_point(load(sys.argv[1]))
    on = index_by_point(load(sys.argv[2]))
    keys = sorted(set(off) & set(on), key=lambda k: (k[0], k[1]))
    print('=' * 96)
    print('r57.61 断幺九承诺 A/B —— 同一批决策点 %d 个（旧 %d / 新 %d）'
          % (len(keys), len(off), len(on)))
    print('=' * 96)
    if not keys:
        print('没有交集点，检查两次是否用了同一批 --games')
        return

    all_rows, early, late = [], [], []
    for k in keys:
        a, b = off[k], on[k]
        all_rows.append((a, b))
        j = a.get('junme') or 0
        if j <= 6:
            early.append((a, b))
        else:
            late.append((a, b))

    s_all = stat(all_rows)
    show('全部', s_all)
    show('开局 6 巡内', stat(early))
    show('7 巡以后', stat(late))

    print('-' * 96)
    print('  Top1 变化率            : %.2f%%（%d/%d 点）'
          % (s_all['changed'], int(round(s_all['changed'] * len(keys) / 100.0)), len(keys)))
    print('    其中 中张→幺九（新清幺九）: %d 点' % s_all['new_yao'])
    print('    其中 幺九→中张（反向）    : %d 点' % s_all['new_mid'])
    print('=' * 96)

    # 判定（诚实标注：这是**方向性证据**，不是胜率证据）
    d = s_all['rem_on'] - s_all['rem_off']
    if s_all['new_yao'] > s_all['new_mid'] and d < 0:
        print('结论：方向正确 —— 幺九被更早清出（剩余 %.3f → %.3f），'
              '且翻转以"改打幺九"为主（%d : %d）。'
              % (s_all['rem_off'], s_all['rem_on'],
                 s_all['new_yao'], s_all['new_mid']))
        print('      注意：这只能证明"手牌更像断幺九形"，'
              '能不能换成胜率要看实盘副露率/和牌率。')
    elif d < 0:
        print('结论：幺九清得更快，但翻转方向混杂（%d 改打幺九 / %d 改打中张），'
              '需检查是否有过冲。' % (s_all['new_yao'], s_all['new_mid']))
    else:
        print('结论：★没有把幺九清得更快（%.3f → %.3f）★ —— '
              '权重被别的项压住了，需要提高档位或检查是否被守门拦掉。'
              % (s_all['rem_off'], s_all['rem_on']))


if __name__ == '__main__':
    main()
