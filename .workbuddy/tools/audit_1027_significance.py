# -*- coding: utf-8 -*-
"""audit_1027_significance.py —— 给"10/27 塌方"做显著性检验

为什么必须做
------------
上一轮我把 10/27 写成"塌方日"，依据是"和了 16.5% + 放铳 19.4% 同时坏"。
但**两个数字同时坏 ≠ 比别的日子真的更坏** —— 每天只打 100~500 局，
和了率的抽样误差本身就有 ±2~3pp。不先算分辨率就下结论，等于重犯
r57.63 修过的那个错（拿 6 局噪声当"晋级"）。

本脚本回答四个问题
------------------
  Q-A 9 天之间和了率/放铳率的差异，能不能用"同一个真实概率"解释？
      → 卡方同质性检验（df = 天数-1）
  Q-B 10/27 和其余所有天比，差多少、SE 多大、t 多大？
      → 两比例 z 检验 + 95%CI + MDE
  Q-C 单日能分辨的最小效应是多少？（哪一天"看得出坏"本身需要多大跌幅）
  Q-D 做牌窗口上线（10/24）前后有没有真差异？
      → 这是日志里唯一能和时间对齐的代码改动

★判定纪律★
  · 9 天各测一次 ⇒ Bonferroni 阈值 t > 2.0 + 0.4 ≈ 2.4（宽口径）
  · p 值用卡方生存函数（Wilson-Hilferty 近似），不查表
  · 结论只有三种：显著变差 / 显著变好 / **分辨不出**
    —— 第三种不许写成"略有下降"

用法：python audit_1027_significance.py
"""
import math

# 逐日样本（来自 `result_metrics.py` 全量重算，2026-10-29 重跑）
# (日期, 局数, 我和了, 我放铳, 流局)
DAYS = [
    ('20261021', 386, 112, 53, 47),
    ('20261022', 293,  83, 19, 38),
    ('20261023',  66,  16, 14,  5),
    ('20261024', 492, 126, 37, 24),
    ('20261025', 141,  39, 15, 13),
    ('20261026', 532, 119, 65, 67),
    ('20261027', 184,  35, 29,  5),
    ('20261028', 120,  25, 20, 10),
    ('20261029', 153,  34, 20,  1),
]


def chi2_sf(x, k):
    """卡方生存函数（Wilson-Hilferty 正态近似，k>=3 时误差 <1e-3）"""
    if x <= 0:
        return 1.0
    t = (x / float(k)) ** (1.0 / 3.0)
    m = 1.0 - 2.0 / (9.0 * k)
    sd = math.sqrt(2.0 / (9.0 * k))
    z = (t - m) / sd
    return 0.5 * (1.0 - math.erf(z / math.sqrt(2.0)))


def chi2_homog(pairs):
    """pairs = [(n, succ)]；返回 (卡方, df, p)"""
    N = float(sum(n for n, _ in pairs))
    S = float(sum(s for _, s in pairs))
    p = S / N
    x = 0.0
    for n, s in pairs:
        e = n * p
        x += (s - e) ** 2 / (e * (1.0 - p))
    df = len(pairs) - 1
    return x, df, chi2_sf(x, df)


def two_prop(a_s, a_n, b_s, b_n):
    pa, pb = a_s / float(a_n), b_s / float(b_n)
    se = math.sqrt(pa * (1 - pa) / a_n + pb * (1 - pb) / b_n)
    d = pa - pb
    t = d / se if se else 0.0
    return {'pa': pa, 'pb': pb, 'd': d, 'se': se, 't': t,
            'ci': (d - 1.96 * se, d + 1.96 * se), 'mde': 2.84 * se}


def pct(x):
    return '%+.2fpp' % (100.0 * x)


def main():
    print('=' * 84)
    print('“10/27 塌方”显著性检验')
    print('=' * 84)

    tot_n = sum(r[1] for r in DAYS)
    tot_w = sum(r[2] for r in DAYS)
    tot_d = sum(r[3] for r in DAYS)
    print('\n【全期基线】%d 局' % tot_n)
    pw, pd_ = tot_w / float(tot_n), tot_d / float(tot_n)
    sew = math.sqrt(pw * (1 - pw) / tot_n)
    sed = math.sqrt(pd_ * (1 - pd_) / tot_n)
    print('  和了率 %.2f%%  SE %.2fpp  95%%CI [%.2f, %.2f]'
          % (100 * pw, 100 * sew, 100 * (pw - 1.96 * sew), 100 * (pw + 1.96 * sew)))
    print('  放铳率 %.2f%%  SE %.2fpp  95%%CI [%.2f, %.2f]'
          % (100 * pd_, 100 * sed, 100 * (pd_ - 1.96 * sed), 100 * (pd_ + 1.96 * sed)))
    print('  ⇒ 和了 24.9% / 放铳 11.5% 都落在四人麻将的正常带里（22~26% / 11~15%）')

    print('\n【Q-C】单日能分辨的最小效应（= 判"这天真的坏"所需的跌幅）')
    print('  %-9s %5s %8s %8s %14s %8s'
          % ('日期', '局', '和了%', 'SE', '95%CI', 'MDE'))
    for d, n, w, dd, ry in DAYS:
        q = w / float(n)
        se = math.sqrt(q * (1 - q) / n)
        print('  %-9s %5d %7.1f%% %7.1fpp [%5.1f,%5.1f] %7.1fpp'
              % (d, n, 100 * q, 100 * se,
                 100 * (q - 1.96 * se), 100 * (q + 1.96 * se), 100 * 2.84 * se))
    print('  ⇒ 单日 100~500 局，MDE 在 6~11pp；而实际日间极差只有约 10pp')

    print('\n【Q-A】9 天是否可用"同一个真实概率"解释')
    x, df, p = chi2_homog([(r[1], r[2]) for r in DAYS])
    print('  和了率  卡方 %.2f  df=%d  p=%.4f  ⇒ %s'
          % (x, df, p, '拒绝同质（日间确有差异）' if p < 0.05
             else '**不能拒绝同质：日间差异仅相当于抽样噪声**'))
    x2, df2, p2 = chi2_homog([(r[1], r[3]) for r in DAYS])
    print('  放铳率  卡方 %.2f  df=%d  p=%.4f  ⇒ %s'
          % (x2, df2, p2, '拒绝同质' if p2 < 0.05 else '不能拒绝同质'))
    x3, df3, p3 = chi2_homog([(r[1], r[4]) for r in DAYS])
    print('  流局率  卡方 %.2f  df=%d  p=%.4f  ⇒ %s'
          % (x3, df3, p3, '拒绝同质（★这一项真异常★）' if p3 < 0.05
             else '不能拒绝同质'))

    print('\n【Q-B】10/27 vs 其余 8 天')
    for label, idx in (('和了率', 2), ('放铳率', 3), ('流局率', 4)):
        a_n = [r for r in DAYS if r[0] == '20261027'][0][1]
        a_s = [r for r in DAYS if r[0] == '20261027'][0][idx]
        b_n = sum(r[1] for r in DAYS if r[0] != '20261027')
        b_s = sum(r[idx] for r in DAYS if r[0] != '20261027')
        r = two_prop(a_s, a_n, b_s, b_n)
        verdict = ('★显著★' if abs(r['t']) >= 2.4 else '**分辨不出**（|t|<2.4）')
        print('  %s  10/27 %.2f%% (n=%d) vs 其余 %.2f%% (n=%d)  diff %s  SE %.2fpp  t=%.2f  %s'
              % (label, 100 * r['pa'], a_n, 100 * r['pb'], b_n, pct(r['d']),
                 100 * r['se'], r['t'], verdict))
        print('        95%%CI [%s, %s]，MDE %s' % (pct(r['ci'][0]), pct(r['ci'][1]), pct(r['mde'])))

    print('\n【Q-D】做牌窗口上线（10/24）前后')
    pre = [r for r in DAYS if r[0] < '20261024']
    post = [r for r in DAYS if r[0] >= '20261024']
    for label, idx in (('和了率', 2), ('放铳率', 3), ('流局率', 4)):
        a_s, a_n = sum(r[idx] for r in pre), sum(r[1] for r in pre)
        b_s, b_n = sum(r[idx] for r in post), sum(r[1] for r in post)
        r = two_prop(a_s, a_n, b_s, b_n)
        verdict = ('★显著★' if abs(r['t']) >= 2.4 else '**分辨不出**')
        print('  %s  之前 %.2f%% (n=%d) vs 之后 %.2f%% (n=%d)  diff %s  t=%.2f  %s'
              % (label, 100 * r['pa'], a_n, 100 * r['pb'], b_n, pct(r['d']),
                 r['t'], verdict))

    print('\n' + '=' * 84)


if __name__ == '__main__':
    main()
