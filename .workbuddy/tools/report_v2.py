# -*- coding: utf-8 -*-
"""把 bb_sim2 的 JSON 明细 → 一份可读的 Markdown 报告。

用法：
  <系统Python3.14> report_v2.py _v2_main30.json ../logs/报告.md
"""
import json
import math
import os
import sys

sys.stdout.reconfigure(encoding='utf-8')

POL_NAME = {
    'bb':   '算法出牌 · 不副露',
    'bbm':  '算法出牌 · 副露',
    'eff':  '纯牌效 · 副露',
    'effc': '纯牌效 · 不副露',
}


def ttest(a, b):
    """配对 t 检验（同 seed 逐局配对）。返回 (均值差, t, n)。"""
    d = [x - y for x, y in zip(a, b)]
    n = len(d)
    if n < 2:
        return 0.0, 0.0, n
    m = sum(d) / n
    var = sum((x - m) ** 2 for x in d) / (n - 1)
    sd = math.sqrt(var)
    if sd == 0:
        return m, 0.0, n
    return m, m / (sd / math.sqrt(n)), n


def sig(t, n):
    if n < 5:
        return '样本太小'
    if abs(t) >= 2.76:
        return '**显著**(p<0.01)'
    if abs(t) >= 2.05:
        return '**显著**(p<0.05)'
    if abs(t) >= 1.70:
        return '边缘(p<0.10)'
    return '不显著'


def build(payload, src=''):
    rows = payload['rows']
    summ = payload['summary']
    pols = list(rows.keys())
    n = len(rows[pols[0]])

    L = []
    A = L.append
    A('# 黑盒全面仿真 v2 · 实验报告')
    A('')
    A('> 数据源：`%s` ｜ 每策略 %d 局，同 seed 配对' % (src, n))
    A('> 生成器：`.workbuddy/tools/report_v2.py`')
    A('')
    A('## 一、仿真范围（v2 相对 v1 补了什么）')
    A('')
    A('| 维度 | v1 | v2 |')
    A('|---|---|---|')
    A('| 副露 | 无 | 吃 / 碰 / 明杠 / 暗杠 / 加杠 |')
    A('| 役种 | 门清为主 | 全部（含食い下がり、食断、役满）|')
    A('| 宝牌 | 无 | 表宝 / 赤宝 3 枚 / 裏宝 / 杠宝 |')
    A('| 点数 | 无 | 荣和 / 自摸 / 立直棒 / 流局听牌料 |')
    A('| 振听 | 不判 | 舍て牌振听 |')
    A('| 对手 | 不立直、不防守 | 会立直、会降り |')
    A('| 特殊 | 无 | 海底 / 河底 / 岭上 / 一发 |')
    A('')
    A('计分口径：项目自带 `YakuAnalyzer`，已用 `verify_yaku.py` 对账雀魂段位场 '
      '**17/17 PASS**；宝牌番数由模拟器另加（分析器本身不数宝牌）。')
    A('')

    # ---------- 主表 ----------
    A('## 二、主表')
    A('')
    A('| 策略 | 和了率 | 自摸/荣 | 平均番 | 平均打点 | 和了巡目 | 听牌率 '
      '| 放铳率 | **EV点/局** |')
    A('|---|---|---|---|---|---|---|---|---|')
    for p in pols:
        s = summ[p]
        A('| %s | %.1f%% | %d/%d | %.2f | %.0f | %s | %.1f%% | %.1f%% | **%+.0f** |'
          % (POL_NAME.get(p, p), s['our_win_rate'] * 100, s['our_tsumo'],
             s['our_ron'], s['avg_han'], s['avg_ron_pts'],
             ('%.1f' % s['avg_win_turn']) if s['avg_win_turn'] else '-',
             s['tenpai_rate'] * 100, s['dealin_rate'] * 100, s['ev']))
    A('')
    A('> **EV（每局期望点数）是唯一能把"快"和"大"合成一个数的指标。**'
      '和了率高但打点低、或打点高但放铳多，都只有 EV 能体现净收益。')
    A('')

    # ---------- 细节 ----------
    A('## 三、细节')
    A('')
    A('| 策略 | 听牌巡目 | 听牌打点上限 | 有效待牌 | 无役死听 | 立直率 | 副露率 '
      '| 振听率 | 放铳均点 |')
    A('|---|---|---|---|---|---|---|---|---|')
    for p in pols:
        s = summ[p]
        A('| %s | %s | %.2f番 | %.1f枚 | %.1f%% | %.1f%% | %.1f%% | %.1f%% | %.0f |'
          % (POL_NAME.get(p, p),
             ('%.1f' % s['avg_tenpai_turn']) if s['avg_tenpai_turn'] else '-',
             s['avg_tenpai_han'] or 0, s['avg_tenpai_live'] or 0,
             s['dead_rate'] * 100, s['riichi_rate'] * 100,
             s['meld_rate'] * 100, s['furiten_rate'] * 100,
             s['avg_dealin_pts']))
    A('')
    A('番数分布（和了局）：')
    A('')
    A('| 策略 | 1番 | 2番 | 3-4番 | 5-7番 | 8番+ | 役满 | 平均宝牌 | 平均裏宝 |')
    A('|---|---|---|---|---|---|---|---|---|')
    for p in pols:
        s = summ[p]
        b = s['han_buckets']
        A('| %s | %d | %d | %d | %d | %d | %d | %.2f | %.2f |'
          % (POL_NAME.get(p, p), b['1番'], b['2番'], b['3-4番'], b['5-7番'],
             b['8番+'], b['役满'], s['avg_dora'], s['avg_ura']))
    A('')

    # ---------- 配对检验 ----------
    A('## 四、配对检验（同 seed，逐局配对）')
    A('')
    A('| 对比 | 指标 | 差值 | t | 判定 |')
    A('|---|---|---|---|---|')
    pairs = [('bb', 'effc'), ('eff', 'effc'), ('bb', 'eff')]
    for a, b in pairs:
        if a not in rows or b not in rows:
            continue
        da = [r['our_delta'] for r in rows[a]]
        db = [r['our_delta'] for r in rows[b]]
        m, t, nn = ttest(da, db)
        A('| %s vs %s | EV | %+.0f 点/局 | %.2f | %s |'
          % (POL_NAME.get(a, a), POL_NAME.get(b, b), m, t, sig(t, nn)))
        wa = [1 if r['our_win'] else 0 for r in rows[a]]
        wb = [1 if r['our_win'] else 0 for r in rows[b]]
        m2, t2, _ = ttest(wa, wb)
        A('| %s vs %s | 和了率 | %+.1f pt | %.2f | %s |'
          % (POL_NAME.get(a, a), POL_NAME.get(b, b), m2 * 100, t2, sig(t2, nn)))
    A('')
    A('> t 判定门槛：|t|≥2.05 为 p<0.05，|t|≥2.76 为 p<0.01。'
      '样本 %d 局时，EV 的标准差很大（一局就可能 ±18000），'
      '所以**单看均值差容易过度解读，必须看 t**。' % n)
    A('')

    return '\n'.join(L)


def main():
    if len(sys.argv) < 2:
        print('用法: report_v2.py <json> [输出md]')
        return 2
    src = sys.argv[1]
    with open(src, encoding='utf-8') as f:
        payload = json.load(f)
    md = build(payload, os.path.basename(src))
    out = sys.argv[2] if len(sys.argv) > 2 else ''
    if out:
        with open(out, 'w', encoding='utf-8') as f:
            f.write(md)
        print('[report] 写入 %s' % out)
    else:
        print(md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
