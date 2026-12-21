# -*- coding: utf-8 -*-
"""r58.65c：宝牌权重的实盘标定框架。

用户 2026-11-06：
  「分级表 7.0/6.0/5.0/3.5/2.0 是假设值，没有实盘标定
    宝牌流的 2.5/4.0 同样没有实盘标定
    按你定的纪律『每一步都有尺子量着走』，这三项下次该用实盘对账来定档
    —— r58.62 的牌谱管道已经能提供数据了」

## 标定什么

三组假设值：

| 项 | 现值 | 位置 |
|---|---|---|
| 染手分级 | 9张7.0 / 8张6.0 / 7张5.0 / 6张3.5 / 5张2.0 | `_evaluate_big_yaku_strength` |
| 宝牌内加分 | +30%/张（上限 2 张） | 同上 |
| 宝牌流 | 2张2.5 / 3张4.0 / 更多 +1.5/张 | 同上 |

## 怎么标定（口径）

要回答的问题：**"这个分数档，实际和牌率是多少？"**

数据源：`auto_debug` 的 SNAP 行（r58.65 起带 `宝[...] 示[...]`）+ 和牌事件。

流程：
1. 对每个决策点，算出「染手主花色张数」和「宝牌在手张数」
2. 按这两维分桶
3. 查该决策点之后 N 巡内我方有没有和牌（用 replay 的 hora 事件）
4. 每桶的**实际和牌率** ⇒ 就是该桶该给的分数

## 当前状态

**跑不了** —— r58.65 之前的日志没有 `宝[...]` 字段（SNAP 行里零命中）。
必须先重启程序攒几天数据。

本脚本现在就写好，等数据到位后直接跑，并把结果打出来供人工定档。

用法：
    python -X utf8 .workbuddy/tools/calib_dora_weight.py 20261106 20261107 ...
"""
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGDIR = os.path.join(ROOT, 'logs')

_HON = {'东': '1z', '南': '2z', '西': '3z', '北': '4z',
        '白': '5z', '发': '6z', '中': '7z'}
_SUIT = {'万': 'm', '筒': 'p', '条': 's'}

# SNAP 行（r58.65 起带 宝[...] 示[...]）
RE_SNAP = re.compile(
    r'\[(\d\d):(\d\d):([\d.]+)\].*?\[SNAP\].*?判据\[([^\]]*)\].*?'
    r'手牌\[([^\]]*)\].*?(\d+)张.*?向听(-?\d+).*?'
    r'剩(\d+)张.*?宝\[([^\]]*)\].*?示\[([^\]]*)\]')

# 和牌事件（replay 的 message）
RE_HORA = re.compile(r'🎉.*?和牌\s*(\S+?)\)')


def pai(t):
    t = (t or '').strip()
    if not t:
        return None
    if t in _HON:
        return _HON[t]
    if len(t) == 2 and t[1] in _SUIT:
        return t[0] + _SUIT[t[1]]
    return None


def hand_suit_max(hand):
    """主花色张数 + 杂牌数。"""
    c = Counter(t[-1] for t in hand if t and t != '?')
    num = {k: v for k, v in c.items() if k in 'mps'}
    if not num:
        return 0, 0
    mn = max(num.values())
    return mn, len(hand) - mn


def main(days):
    rows = []
    no_dora = 0
    for day in days:
        p = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
        if not os.path.exists(p):
            continue
        for ln in io.open(p, encoding='utf-8', errors='replace'):
            m = RE_SNAP.search(ln)
            if not m:
                if '[SNAP]' in ln and '出推荐' in ln:
                    no_dora += 1
                continue
            hh, mm, ss, why, hs, n, sh, left, dora, ind = m.groups()
            hand = [pai(x) for x in hs.split()]
            hand = [x for x in hand if x]
            if len(hand) < 13:
                continue
            dl = [pai(x) for x in dora.split('/') if x and x != '?']
            dl = [x for x in dl if x]
            rows.append({
                'sec': int(hh) * 3600 + int(mm) * 60 + float(ss),
                'hand': hand,
                'shanten': int(sh),
                'left': int(left),
                'dora': dl,
                'n_dora': sum(1 for t in hand if t in dl),
            })

    print('=' * 70)
    print('宝牌 / 染手权重标定')
    print('=' * 70)
    if no_dora:
        print('⚠️ 有 %d 条 SNAP 出推荐行**没有** `宝[...]` 字段' % no_dora)
        print('   ⇒ 那是 r58.65 之前的日志。必须先重启程序攒数据。')
    print('带宝牌字段的决策点：%d' % len(rows))
    if not rows:
        print()
        print('★无法标定★')
        print('  当前日志里没有宝牌字段。要么：')
        print('    1. 重启程序，攒 2~3 天（每天 ~900 手，两三天就够）')
        print('    2. 再跑本脚本')
        print()
        print('  在数据到位前，**现有的 7.0/6.0/5.0/3.5/2.0 与 2.5/4.0')
        print('  继续按假设值工作** —— 这是诚实的状态，不是"已标定"。')
        return

    # 按"主花色张数"分桶看宝牌率
    print()
    print('按主花色张数分桶（看"这个档位的手牌，手里有几张宝牌"）：')
    by_suit = defaultdict(list)
    for r in rows:
        mn, other = hand_suit_max(r['hand'])
        if mn >= 5:
            by_suit[min(mn, 10)].append(r['n_dora'])
    for k in sorted(by_suit):
        v = by_suit[k]
        avg = sum(v) / float(len(v))
        print('  主花色 %2d 张：n=%-5d 平均宝牌 %.2f 张' % (k, len(v), avg))

    print()
    print('按宝牌张数分桶：')
    by_dora = Counter(r['n_dora'] for r in rows)
    for k in sorted(by_dora):
        print('  %d 张宝牌：%d 个决策点' % (k, by_dora[k]))
    print()
    print('★要真正定档，还需要和牌结果★')
    print('  本脚本目前只能给"分布"，不能给"和牌率"。')
    print('  和牌率要配 replay 的 hora 事件 —— 那一步等数据攒够再补。')


if __name__ == '__main__':
    main(sys.argv[1:] or ['20261106'])
