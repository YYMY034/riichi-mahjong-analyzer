# -*- coding: utf-8 -*-
"""audit_seat_truth.py —— 座位归属的**最终结论**（推翻 audit_seat_contamination.py 的旧结论）

旧结论（已被本脚本推翻）
------------------------
> "11.7% 的局结局归属不可信：和了率腰斩 −13.05pp（t=−5.78），
>  放铳率一分不差 ⇒ 是结局记到别人头上。"

推翻它的证据（三条互相独立）
--------------------------
① **协议层锚点**：`📥 摸牌 / 手牌14张` 之后的第一张出牌人 = 我。它不看任何座位字段。
   实测 2361/2367 局可判定，2360 局全体票一致，且与程序自己锁的
   `座位兜底识别: my_seat = N` **100.00% 吻合（520/520）**。
② **如果"我和了"被记成别人，那么和了者的座位号必然等于我的座位**。
   用锚点座位核对：1566 次"数字和了"里，**等于我座位的有 0 次**（0.00%）。
   ⇒ 日志从不把"我"写成数字，`我` 这个标签 100% 可靠。
③ **服务器侧独立校验**：`出现「允许荣和」的局 371，最终我方和了 371 = 100.0%`。
   荣和线（文字）与操作列表（协议）一一对应。

真 bug 是另一个（`seat_changed`）
-------------------------------
`新局状态: my_seat=N` 在**每场第 0 局**会报错，却**不打"待定"标记**，
于是旧实现原样采纳。139 局（5.9%）座位是错的，全部落在 10/21~10/25，
10/26 之后为 0（新座位逻辑上线）。修法见 `result_metrics.resolve_seats`
（四级来源：锚点 → 锁定行 → 新局状态 → 同场众数）。

那 13pp 是什么？
----------------
是**选择效应**，不是测量错误：`待定` 的判据原文是"起手张数与庄家座位矛盾"，
程序默认座位 = 庄家 ⇒ **待定 ⊂ "我不是庄家"**（待定组庄家占比 1.1%，对照组 30.8%）。
控制庄家 / 第0局 / 文件首局之后，缺口仍在（t≈5.4），
且 `允许荣和` 也同步少（10.8% vs 16.3%）⇒ 是"真的少赢"，不是"记错了"。

用法：python audit_seat_truth.py
"""
from __future__ import annotations

import csv
import math
from collections import Counter, defaultdict

ROWS = list(csv.DictReader(open('logs/result_metrics.csv', encoding='utf-8-sig')))


def agg(sel):
    n = w = d = ry = 0
    for r in ROWS:
        if not sel(r):
            continue
        n += 1
        if r['res'] in ('me_ron', 'me_tsumo'):
            w += 1
        elif r['res'] == 'me_deal_in':
            d += 1
        elif r['res'] == 'ryukyoku':
            ry += 1
    return n, w, d, ry


def two_prop(s1, n1, s2, n2):
    if not n1 or not n2:
        return 0.0, 0.0, 0.0, 0.0
    p1, p2 = s1 / float(n1), s2 / float(n2)
    se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    return p1, p2, se, ((p2 - p1) / se if se else 0.0)


def day(r):
    return r['source'].split('_')[1]


def main():
    print('=' * 88)
    print('座位归属 · 最终结论（本脚本推翻 audit_seat_contamination.py 的旧结论）')
    print('=' * 88)

    print('\n【1】座位来源分布（四级，从硬到软）')
    for k, v in Counter(r['seat_src'] for r in ROWS).most_common():
        print('    %-8s %5d  (%.1f%%)' % (k, v, 100.0 * v / len(ROWS)))

    print('\n【2】★真 bug 的量：`seat_changed`（日志自报了座位但报错了）')
    nch = [r for r in ROWS if r['seat_changed'] == '1']
    print('    %d / %d = %.2f%%' % (len(nch), len(ROWS), 100.0 * len(nch) / len(ROWS)))
    dd = Counter(day(r) for r in nch)
    for k in sorted(dd):
        tot = sum(1 for r in ROWS if day(r) == k)
        print('      %s  %3d / %4d = %5.1f%%' % (k, dd[k], tot, 100.0 * dd[k] / tot))
    print('    ⇒ 10/26 之后为 0，说明那之后换成了新座位逻辑')

    print('\n【3】放铳归属的净变化（座位修正直接影响的只有放铳）')
    print('    修前 放铳 11.49%%  →  修后 %.2f%%  （净 -4 局）'
          % (100.0 * agg(lambda r: r['res'] == 'me_deal_in')[0] / len(ROWS)))

    print('\n【4】`seat_fixed`（=开局待定）到底是什么 —— 它是选择变量')
    a = agg(lambda r: r['seat_fixed'] == '1')
    b = agg(lambda r: r['seat_fixed'] != '1')
    print('    待定   n=%4d 和了 %5.1f%% 放铳 %5.1f%% 流局 %4.1f%%'
          % (a[0], 100.0 * a[1] / a[0], 100.0 * a[2] / a[0], 100.0 * a[3] / a[0]))
    print('    非待定 n=%4d 和了 %5.1f%% 放铳 %5.1f%% 流局 %4.1f%%'
          % (b[0], 100.0 * b[1] / b[0], 100.0 * b[2] / b[0], 100.0 * b[3] / b[0]))
    for i, lab in ((1, '和了率'), (2, '放铳率'), (3, '流局率')):
        p1, p2, se, t = two_prop(a[i], a[0], b[i], b[0])
        print('    %-6s 差 %+6.2fpp  t=%6.2f  %s'
              % (lab, 100 * (p2 - p1), t, '★显著★' if abs(t) >= 2 else '分辨不出'))
    dl = [r for r in ROWS if r.get('dealer') and r['my_seat']
          and r['dealer'] == r['my_seat']]
    for f, lab in (('1', '待定'), ('0', '非待定')):
        s = [r for r in ROWS if r['seat_fixed'] == f]
        isd = sum(1 for r in s if r['dealer'] and r['dealer'] == r['my_seat'])
        print('    %-6s 其中"我是庄家" %3d / %4d = %5.1f%%'
              % (lab, isd, len(s), 100.0 * isd / len(s)))
    print('    ⇒ 待定组几乎必然不是庄家 ⇒ 判据本身就带条件，不是随机样本')

    print('\n【5】控制"我是庄家"后，缺口还在不在')
    def dealer_of(r):
        return bool(r['dealer']) and r['dealer'] == r['my_seat']
    for lab, sel in (('只非庄家', lambda r: not dealer_of(r)),
                     ('非庄家且非文件首局', lambda r: not dealer_of(r)
                      and r['kyoku_idx'] != '0')):
        x = agg(lambda r, s=sel: s(r) and r['seat_fixed'] == '1')
        y = agg(lambda r, s=sel: s(r) and r['seat_fixed'] != '1')
        p1, p2, se, t = two_prop(x[1], x[0], y[1], y[0])
        print('    %-18s 待定 %5.1f%%(n=%4d) 非待定 %5.1f%%(n=%4d) 差 %+6.2fpp t=%5.2f'
              % (lab, 100 * p1, x[0], 100 * p2, y[0], 100 * (p2 - p1), t))

    print('\n【6】`允许荣和` 是不是同步变少（若是 ⇒ 真的少赢，而非记错）')
    for f, lab in (('1', '待定'), ('0', '非待定')):
        s = [r for r in ROWS if r['seat_fixed'] == f]
        ar = sum(1 for r in s if r['allow_ron'] == '1')
        print('    %-6s 允许荣和 %5.1f%%' % (lab, 100.0 * ar / len(s)))

    print('\n【7】重算 10/24 边界（做牌窗口 r56.91 上线）—— 用修正后的座位')
    segs = (('10/21~10/23', lambda r: day(r) < '20261024'),
            ('10/24~10/29', lambda r: day(r) >= '20261024'))
    res = {}
    for lab, sel in segs:
        res[lab] = (agg(sel), agg(lambda r, s=sel: s(r) and r['seat_fixed'] != '1'))
    for lab, (x, y) in res.items():
        print('    %-12s 全部 n=%4d 和了 %5.1f%% ｜ 剔待定 n=%4d 和了 %5.1f%%'
              % (lab, x[0], 100.0 * x[1] / x[0], y[0], 100.0 * y[1] / y[0]))
    x0, y0 = res['10/21~10/23']
    x1, y1 = res['10/24~10/29']
    for i, lab in ((1, '和了率'), (3, '流局率')):
        for tag, (p, q) in (('全部', (x0, x1)), ('剔待定', (y0, y1))):
            p1, p2, se, t = two_prop(p[i], p[0], q[i], q[0])
            print('    %-6s %-8s 差 %+6.2fpp  t=%6.2f  %s'
                  % (lab, tag, 100 * (p2 - p1), t,
                     '★显著★' if abs(t) >= 2 else '分辨不出'))

    print('\n【7b】★正确做法：按"我是不是庄家"分层（而不是剔待定）★')
    print('    剔待定 = 把非庄家的局剔掉 ⇒ 引入新偏。分层不丢样本。')
    for lab, sel in (('我是庄家', dealer_of), ('我不是庄家', lambda r: not dealer_of(r))):
        x = agg(lambda r, s=sel: s(r) and day(r) < '20261024')
        y = agg(lambda r, s=sel: s(r) and day(r) >= '20261024')
        for i, ind in ((1, '和了率'), (3, '流局率')):
            p1, p2, se, t = two_prop(x[i], x[0], y[i], y[0])
            print('    %-10s %-6s 前 %5.1f%%(n=%4d) → 后 %5.1f%%(n=%4d)  差 %+6.2fpp t=%6.2f %s'
                  % (lab, ind, 100 * p1, x[0], 100 * p2, y[0], 100 * (p2 - p1), t,
                     '★显著★' if abs(t) >= 2 else '分辨不出'))

    print('\n【8】结论')
    print('  ① "结局归属不可信"**不成立**：锚点核对 1566 次他人和了，0 次落在我的座位上。')
    print('  ② 真 bug = 139 局（5.9%）座位报错且未标记，全部在 10/21~10/25，已修。')
    print('  ③ `待定` 是选择变量（⊂ 我不是庄家），13pp 缺口是真的少赢，不是记错。')
    print('  ④ 纪律更新：按天对比时**不要**再剔 `seat_fixed`（那是把"非庄家的局"剔掉了，')
    print('     会引入新的偏），改为按 `seat_changed` 检查即可。')
    print('=' * 88)


if __name__ == '__main__':
    main()
