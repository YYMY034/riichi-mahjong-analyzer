# -*- coding: utf-8 -*-
"""audit_seat_contamination.py —— ★★结论已被推翻，只留作反例（r57.65）★★

    ⚠️ 本脚本下面的“结论”段（"结局记到别人头上"）**是错的**。
    正确结论见 `audit_seat_truth.py`，证据摘要：
      · 协议锚点（`📥摸牌` 后第一张出牌者 = 我）与程序自锁座位 520/520 吻合；
      · 1566 次“数字和了”里落在我的座位上的 = **0 次** ⇒ `我` 标签 100% 可靠；
      · `允许荣和 371 ⇒ 我方和了 371（100%）`。
    那 13pp 是**选择效应**（`待定 ⊂ 我不是庄家`），不是测量错误。
    本脚本仍有用的部分：§1/§2 的原始数字（分层前的对照），可直接复算。

原文档（保留）
--------------
audit_seat_contamination.py —— ★r57.64 的发现：11.7% 的局结局判定不可信

为什么会发现
------------
在做"10/24 做牌窗口上线前后"的自然实验时，顺手按 `seat_fixed` 分组看了一眼，
结果两组差得离谱：

    seat_fixed=1   277 局（11.7%）  和了 13.4%   放铳 11.6%   流局 5.4%
    seat_fixed=0  2090 局（88.3%）  和了 26.4%   放铳 11.5%   流局 9.3%
    和了率差 −13.05pp  SE 2.26pp  t=−5.78  CI[−17.48, −8.62]
    放铳率差  +0.07pp  SE 2.04pp  t= 0.03        ← 一模一样

**和了率腰斩、放铳率一分不差** —— 这不是"打法差异"，是**结局归属错了**。
`seat_fixed=1` 的含义是：该局日志里的 `我的座位=N` 不可用（"待定"），
工具用同场众数**修正**过。修正一旦错，`me_ron/me_tsumo` 与 `me_deal_in`
就会被记到别人头上 —— 但 `me_deal_in` 恰好没受影响，说明错法不是随机对调。

★为什么这条比"10/27 塌不塌方"重要★
`seat_fixed` 占比在 10/26 前后**翻了 3 倍**：
    10/21~10/25：  4.5% ~ 6.8%
    10/26~10/29： 12.5% ~ 21.8%
于是所有"逐日对比"都会被它污染 —— 详见 §3，它**独力伪造了 2.03pp 的假跌幅**。

用法：python audit_seat_contamination.py
"""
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
    p1, p2 = s1 / float(n1), s2 / float(n2)
    se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    return p1, p2, se, ((p2 - p1) / se if se else 0.0)


def day(r):
    return r['source'].split('_')[1]


def main():
    print('=' * 84)
    print('座位修正污染（seat_fixed=1）体检')
    print('=' * 84)

    print('\n【1】两组的结局分布')
    for lab, sel in (('seat_fixed=1', lambda r: r.get('seat_fixed') == '1'),
                     ('seat_fixed=0', lambda r: r.get('seat_fixed') != '1')):
        n, w, d, ry = agg(sel)
        print('  %-14s n=%4d  和了 %5.1f%%  放铳 %5.1f%%  流局 %4.1f%%'
              % (lab, n, 100.0 * w / n, 100.0 * d / n, 100.0 * ry / n))

    a = agg(lambda r: r.get('seat_fixed') == '1')
    b = agg(lambda r: r.get('seat_fixed') != '1')
    print('\n  %-8s %10s %10s %8s %7s %s' % ('指标', 'fixed=1', 'fixed=0', '差', 't', '判定'))
    for i, lab in ((1, '和了率'), (2, '放铳率'), (3, '流局率')):
        p1, p2, se, t = two_prop(a[i], a[0], b[i], b[0])
        print('  %-8s %9.2f%% %9.2f%% %+7.2fpp %7.2f  %s'
              % (lab, 100 * p1, 100 * p2, 100 * (p2 - p1), t,
                 '★显著★' if abs(t) >= 2.0 else '分辨不出'))

    print('\n【2】逐日占比（★污染在 10/26 后翻了 3 倍★）')
    d = defaultdict(lambda: [0, 0])
    for r in ROWS:
        d[day(r)][0] += 1
        if r.get('seat_fixed') == '1':
            d[day(r)][1] += 1
    print('  %-9s %6s %8s %9s' % ('日期', '局', 'fixed', '占比'))
    for k in sorted(d):
        n, f = d[k]
        print('  %-9s %6d %8d %8.1f%%' % (k, n, f, 100.0 * f / n))
    pre = sum(v[1] for k, v in d.items() if k < '20261026')
    pren = sum(v[0] for k, v in d.items() if k < '20261026')
    post = sum(v[1] for k, v in d.items() if k >= '20261026')
    postn = sum(v[0] for k, v in d.items() if k >= '20261026')
    print('  10/21~10/25  %d/%d = %.1f%%    10/26~10/29  %d/%d = %.1f%%'
          % (pre, pren, 100.0 * pre / pren, post, postn, 100.0 * post / postn))

    print('\n【3】★污染能独力伪造多少"下跌"★ 以 10/24（做牌窗口上线）为界')
    segs = (
        ('10/21~10/23', lambda r: day(r) < '20261024'),
        ('10/24~10/29', lambda r: day(r) >= '20261024'),
    )
    res = {}
    for lab, sel in segs:
        res[lab] = (agg(sel), agg(lambda r, s=sel: s(r) and r.get('seat_fixed') != '1'))
    for lab in ('10/21~10/23', '10/24~10/29'):
        a1, c1 = res[lab]
        print('  %-12s 含污染 n=%4d 和了 %5.1f%% 放铳 %5.1f%% 流局 %4.1f%% ｜ '
              '剔除后 n=%4d 和了 %5.1f%% 放铳 %5.1f%% 流局 %4.1f%%'
              % (lab, a1[0], 100.0 * a1[1] / a1[0], 100.0 * a1[2] / a1[0],
                 100.0 * a1[3] / a1[0], c1[0], 100.0 * c1[1] / c1[0],
                 100.0 * c1[2] / c1[0], 100.0 * c1[3] / c1[0]))
    a0, c0 = res['10/21~10/23']
    a1, c1 = res['10/24~10/29']
    print('')
    print('  %-10s %-22s %8s %7s %s' % ('指标', '口径', '差', 't', '判定'))
    for i, lab in ((1, '和了率'), (2, '放铳率'), (3, '流局率')):
        for tag, (x, y) in (('含污染', (a0, a1)), ('剔除后', (c0, c1))):
            p1, p2, se, t = two_prop(x[i], x[0], y[i], y[0])
            print('  %-10s %-22s %+7.2fpp %7.2f  %s'
                  % (lab, tag, 100 * (p2 - p1), t,
                     '★显著★' if abs(t) >= 2.0 else '分辨不出'))

    print('\n【4】结论')
    print('  ① `seat_fixed=1` 的 277 局（11.7%）**结局归属不可信**：')
    print('     和了率腰斩 −13.05pp（t=−5.78），放铳率一分不差（t=0.03）。')
    print('  ② 它的占比在 10/26 后从 ~6% 跳到 ~15%，**独力伪造约 2pp 的假跌幅**。')
    print('  ③ ⇒ 剔除后"10/24 边界"的和了跌幅从 −5.02pp(t=−2.56) 缩到 −2.99pp(t=−1.45)：')
    print('     **不再显著**。上一轮/本轮前半段据此下的"做牌窗口害人 −5pp"**必须降级**。')
    print('  ④ ★纪律★：任何按天/按版本的对比，**先按 `seat_fixed` 分层**再报数。')
    print('=' * 84)


if __name__ == '__main__':
    main()
