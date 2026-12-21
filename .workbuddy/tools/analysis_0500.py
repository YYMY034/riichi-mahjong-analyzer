# -*- coding: utf-8 -*-
"""凌晨定时全量分析：胡小番归因 + 放铳结构 + 基础设施健康 + 配置快照。

覆盖最近的日期（默认 11-01/11-02/11-03），纯文件解析、无 GUI、无网络。
输出：logs/自动分析报告_YYYYMMDD_HHMM.md + 控制台摘要。
由 Windows 任务计划程序在 05:00 触发；也可随时手动运行：
  python analysis_0500.py
"""
import glob
import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
LOGS = os.path.join(ROOT, 'logs')
DAYS = ['20261101', '20261102', '20261103']
WIN_ME = re.compile(r'🎉 我(荣和|自摸)')
HAN = re.compile(r'(\d+)番')
PTS = re.compile(r'（(\d+)点）')
YAKU_KEYS = ('立直', '断幺九', '役牌', '门前清自摸', '混一色', '清一色',
             '对对和', '三色', '一气', '七对', '一杯口', '宝牌')


def day_stats(day):
    files = sorted(glob.glob(os.path.join(LOGS, 'replay_%s_*_game_end.json' % day)))
    S = dict(g=0, rank=[], net=0.0, K=0, R=0, T=0, W=0, big=0, bigpt=0, tot=0)
    wins = []
    for p in files:
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        me = d.get('my_seat_no')
        sh = d.get('score_history') or []
        if me is None:
            continue
        S['g'] += 1
        rank = d.get('final_rank')
        pt = d.get('final_point')
        if isinstance(rank, int):
            S['rank'].append(rank)
        if isinstance(pt, (int, float)):
            S['net'] += pt - 25000
        evs = d.get('events') or []
        for e in evs:
            m = (e.get('details') or {}).get('message', '')
            if WIN_ME.search(m):
                hm = HAN.search(m)
                pm = PTS.search(m)
                ym = re.search(r'：([^（]*)', m)
                wins.append((int(pm.group(1)) if pm else 0,
                             int(hm.group(1)) if hm else 0,
                             ym.group(1).strip() if ym else '',
                             '我自摸' in m, m[:110]))
        prev = None
        for e in sh:
            if e.get('tag') == 'new_round':
                prev = e.get('scores')
                continue
            if e.get('tag') != 'hule' or not prev:
                continue
            cur = e.get('scores')
            if len(prev) == 4 and len(cur) == 4:
                delta = [cur[j] - prev[j] for j in range(4)]
                negs = sorted(((-delta[j], j) for j in range(4)
                               if delta[j] < 0), reverse=True)
                poss = [j for j in range(4) if delta[j] > 0]
                if negs and poss:
                    S['K'] += 1
                    if len(negs) == 1:
                        if negs[0][1] == me:
                            S['R'] += 1
                            v = -delta[me]
                            S['tot'] += v
                            if v >= 8000:
                                S['big'] += 1
                                S['bigpt'] += v
                        if poss[0] == me:
                            S['W'] += 1
                    elif len(negs) >= 3:
                        if poss[0] != me:
                            S['T'] += 1
                        else:
                            S['W'] += 1
            prev = cur
    S['wins'] = wins
    return S


def main():
    stamp = datetime.now().strftime('%Y%m%d_%H%M')
    now = datetime.now().strftime('%Y-%m-%d %H:%M')
    L = ['# 自动分析报告（%s 生成，覆盖 11-01 ~ 11-03）' % now, '']
    # ---- 配置快照 ----
    src = open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read()
    L.append('## 0. 当前生效配置')
    for k in ('KINGDOM_MODE', 'KINGDOM_NOMI_FIRST', 'KINGDOM_PUSH_1SHANTEN',
              'CHIITOI_DISCARD_GUARD', 'TOP1_SHANTEN_GUARD',
              'DRAW_STREAM_WATCHDOG'):
        mm = re.search(r'^%s = (.+)$' % k, src, re.M)
        L.append('- %s = %s' % (k, mm.group(1) if mm else '?'))
    L.append('')
    # ---- 基础设施 ----
    L.append('## 1. 基础设施健康')
    for day in DAYS:
        f = os.path.join(LOGS, 'auto_debug_%s.log' % day)
        if not os.path.exists(f):
            continue
        txt = open(f, encoding='utf-8', errors='replace').read()
        watch = txt.count('第14张断流')
        exc = len(re.findall(r'EXC:|ui_sync_timeout', txt))
        land = txt.count('落地确认')
        L.append('- %s：断流告警 %d、异常 %d、出牌落地 %d'
                 % (day, watch, exc, land))
    L.append('')
    # ---- 逐日 ----
    L.append('## 2. 逐日战绩与结构')
    L.append('| 日期 | 局数 | 平均顺位 | 净得/局 | 放铳率 | 放铳均 | 满贯级占比 | 和了率 |')
    L.append('|---|---|---|---|---|---|---|---|')
    for day in DAYS:
        S = day_stats(day)
        g = max(1, S['g'])
        k = max(1, S['K'])
        rk = sum(S['rank']) / max(1, len(S['rank']))
        L.append('| %s | %d | %.2f | %+.0f | %.1f%% | %.0f | %.0f%% | %.1f%% |'
                 % (day, S['g'], rk, S['net'] / g,
                    100 * S['R'] / k, S['tot'] / max(1, S['R']),
                    100 * S['bigpt'] / max(1, S['tot']), 100 * S['W'] / k))
    L.append('')
    # ---- 胡小番归因 ----
    L.append('## 3. 胡小番归因（我方和牌结构）')
    for day in DAYS:
        S = day_stats(day)
        wins = S['wins']
        n = len(wins)
        if not n:
            L.append('- %s：无我方和牌' % day)
            continue
        pts = sorted(w[0] for w in wins)
        small = sum(1 for w in wins if w[0] < 5000)
        tiny = sum(1 for w in wins if w[0] <= 2000)
        yaku_c = Counter()
        for w in wins:
            for t in YAKU_KEYS:
                if t in w[2]:
                    yaku_c[t] += 1
        L.append('- %s：和牌 %d 次，均 %.0f 点，中位 %d；小番率(<5000) %.0f%%、'
                 '微番率(≤2000) %.0f%%'
                 % (day, n, avg := sum(pts) / n, pts[n // 2],
                    100 * small / n, 100 * tiny / n))
        L.append('  - 打点分布: %s' % dict(Counter(
            '≤2000' if w[0] <= 2000 else
            '2001-3900' if w[0] <= 3900 else
            '3901-5200' if w[0] <= 5200 else
            '5201-8000' if w[0] <= 8000 else '8000+' for w in wins)))
        L.append('  - 番数分布: %s' % dict(Counter(w[1] for w in wins)))
        L.append('  - 役种含率: %s' % dict(yaku_c.most_common(6)))
        L.append('  - 最小5次: %s' % ' | '.join(
            '%d点[%s]' % (w[0], w[2][:24]) for w in sorted(wins)[:5]))
    L.append('')
    L.append('## 4. 结论模板（数据对照金间合格区间：立直22-26%/和了24-28%/放铳≤14%）')
    L.append('（由主会话/用户结合上表填写最终判断）')
    out = os.path.join(LOGS, '自动分析报告_%s.md' % stamp)
    with open(out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(L))
    print('报告已生成:', out)
    print('\n'.join(L[:30]))


if __name__ == '__main__':
    main()