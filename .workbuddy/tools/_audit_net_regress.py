# -*- coding: utf-8 -*-
"""_audit_net_regress.py —— 用 final_scores（唯一的地面真值）拆出每类事件的真实点数。

r57.66 的核心问题
----------------
`result_metrics.py` 给出 E ≈ **+681 点/局**；而同一批 58 场用 final_scores 算是 **+28 点/局**。
缺口 −653 点/局。原因是两项**根本无法从日志测量**：
  * 我放铳时要付多少 —— 他家荣和在日志里是「役种信息缺失」，**没有番符点**
  * 他家自摸我要付多少 —— 同上
原实现把这两项分别假设成「= 我荣和均点」和「= 我自摸均点/3」。这不是测量，是猜。

本脚本改用唯一的真值来源（final_scores）做最小二乘分解：
    net_match = a·n_me_hora + b·n_me_dealin + c·n_other_tsumo + d·n_ryukyoku + e
其中 a/b/c/d 就是**每类事件真实的平均点数影响**（含立直棒/本场/罚符等一切漏项）。
再从残差看还有多少没解释。

另附守恒检查：final_scores 四家和 == 100000？违例就是点数本身不可信。

用法：python _audit_net_regress.py
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
from collections import Counter

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import result_metrics as RM  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')
START = 25000


def day_of(p):
    m = re.search(r'replay_(\d{8})_', os.path.basename(p))
    return m.group(1) if m else '?'


def ols(X, y):
    """最小二乘（正规方程 + 高斯消元），返回 (beta, se, resid)。"""
    k = len(X[0])
    n = len(X)
    # XtX, Xty
    XtX = [[sum(X[i][a] * X[i][b] for i in range(n)) for b in range(k)] for a in range(k)]
    Xty = [sum(X[i][a] * y[i] for i in range(n)) for a in range(k)]
    # 增广矩阵求逆
    M = [row[:] + [1.0 if i == j else 0.0 for j in range(k)] for i, row in enumerate(XtX)]
    for col in range(k):
        piv = max(range(col, k), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-9:
            return None, None, None
        M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        M[col] = [v / pv for v in M[col]]
        for r in range(k):
            if r != col and abs(M[r][col]) > 1e-12:
                f = M[r][col]
                M[r] = [M[r][j] - f * M[col][j] for j in range(2 * k)]
    inv = [row[k:] for row in M]
    beta = [sum(inv[a][b] * Xty[b] for b in range(k)) for a in range(k)]
    resid = [y[i] - sum(beta[a] * X[i][a] for a in range(k)) for i in range(n)]
    s2 = sum(r * r for r in resid) / max(1, n - k)
    se = [(s2 * inv[a][a]) ** 0.5 for a in range(k)]
    return beta, se, resid


def main():
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    recs = []
    conserve = Counter()
    for p in files:
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:                              # noqa: BLE001
            continue
        fs = d.get('final_scores')
        ms = d.get('my_seat_no')
        fp = d.get('final_point')
        if not (isinstance(fs, list) and len(fs) == 4 and isinstance(ms, int) and 0 <= ms < 4):
            continue
        if fp is None:
            continue
        s = sum(fs)
        conserve[s] += 1
        matches = RM.scan_session(p)
        RM.resolve_seats(matches)
        if not matches:
            continue
        mt = matches[-1]                       # final_* 只描述最后一场
        kk = mt['kyokus']
        if not kk:
            continue
        n_h = n_di = n_ot = n_ry = n_unk = 0
        for k in kk:
            r = RM.judge(k)
            if r['res'] in ('me_tsumo', 'me_ron'):
                n_h += 1
            elif r['res'] == 'me_deal_in':
                n_di += 1
            elif r['res'] == 'other_tsumo':
                n_ot += 1
            elif r['res'] == 'ryukyoku':
                n_ry += 1
            elif r['res'] == 'unknown':
                n_unk += 1
        recs.append({'file': os.path.basename(p), 'day': day_of(p), 'n': len(kk),
                     'h': n_h, 'di': n_di, 'ot': n_ot, 'ry': n_ry, 'unk': n_unk,
                     'net': fp - START, 'rank': d.get('final_rank')})

    print('=' * 96)
    print('A. 分数守恒：final_scores 四家和 == 100000 ?')
    print('=' * 96)
    for s, c in sorted(conserve.items()):
        flag = '✅' if s == 100000 else '❌'
        print(f'  和={s:>7d}  {flag}  {c} 场')
    print(f'  合计 {sum(conserve.values())} 场')

    n = len(recs)
    nets = [r['net'] for r in recs]
    mean = sum(nets) / n
    var = sum((x - mean) ** 2 for x in nets) / (n - 1)
    se = (var / n) ** 0.5
    print()
    print('=' * 96)
    print('B. 真实收支（final_scores − 25000）')
    print('=' * 96)
    print(f'  场数 {n}   总净点 {sum(nets):+d}   均值 {mean:+.1f} 点/场   SD {var**0.5:.0f}   SE {se:.0f}')
    print(f'  95%CI [{mean-1.96*se:+.0f}, {mean+1.96*se:+.0f}]   t={mean/se if se else 0:+.2f}')
    rk = Counter(r['rank'] for r in recs if r['rank'])
    print(f'  顺位 {dict(sorted(rk.items()))}   平均 {sum(k*v for k,v in rk.items())/max(1,sum(rk.values())):.2f}')
    tot_k = sum(r['n'] for r in recs)
    print(f'  局数 {tot_k}   {tot_k/n:.2f} 局/场   真实 {sum(nets)/tot_k:+.1f} 点/局')

    print()
    print('=' * 96)
    print('C. ★最小二乘分解：每类事件真实的点数影响★')
    print('=' * 96)
    X = [[r['h'], r['di'], r['ot'], r['ry'], 1.0] for r in recs]
    y = [float(r['net']) for r in recs]
    beta, bse, resid = ols(X, y)
    names = ['我和了/次', '我放铳/次', '他家自摸/次', '流局/次', '截距']
    if beta is None:
        print('  矩阵奇异，跳过')
    else:
        for i, nm in enumerate(names):
            print(f'  {nm:>12s} : {beta[i]:+9.0f} 点   SE {bse[i]:8.0f}   t={beta[i]/bse[i] if bse[i] else 0:+6.2f}')
        ss_tot = sum((v - mean) ** 2 for v in y)
        ss_res = sum(r * r for r in resid)
        print(f'  R² = {1 - ss_res/ss_tot:.3f}   残差 SD = {(ss_res/max(1,n-5))**0.5:.0f} 点')
        print()
        print('  含义：')
        print(f'    · 我和了 1 次，净点 {beta[0]:+.0f}（含回収立直棒/本场）')
        print(f'    · 我放铳 1 次，净点 {beta[1]:+.0f}')
        print(f'    · 他家自摸 1 次（我付 1/3），净点 {beta[2]:+.0f}')
        print(f'    · 流局 1 次，净点 {beta[3]:+.0f}（听牌罚符）')
        ratio = abs(beta[1] / beta[0]) if beta[0] else float('nan')
        print(f'    ⇒ 放铳:和了 的点数比 = {ratio:.2f}  （>1.2 说明「小和/大铳」成立）')

    print()
    print('=' * 96)
    print('D. 与日志级估算对比（result_metrics 的假设）')
    print('=' * 96)
    print('  result_metrics 假设：')
    print('    · 我荣和均点 8977 / 我自摸均点 10848（这两个是**真测的**，只覆盖我的和了）')
    print('    · 我放铳付 ≈ 我荣和均点 8977   ← **猜的**，他家荣和无番符点')
    print('    · 他家自摸付 ≈ 我自摸均点/3 = 3617  ← **猜的**')
    if beta is not None:
        print('  实测（本表 C）：')
        print(f'    · 我放铳 1 次真实影响 {beta[1]:+.0f}   vs 假设 −8977  差 {beta[1]+8977:+.0f}')
        print(f'    · 他家自摸 1 次真实影响 {beta[2]:+.0f}  vs 假设 −3617  差 {beta[2]+3617:+.0f}')
        per_kyoku = (beta[1] + 8977) * (sum(r['di'] for r in recs) / tot_k) \
                  + (beta[2] + 3617) * (sum(r['ot'] for r in recs) / tot_k)
        print(f'    ⇒ 两项假设合计虚高约 {-per_kyoku:+.0f} 点/局（占缺口 −653 的 '
              f'{100*(-per_kyoku)/653:.0f}%）')

    print()
    print('=' * 96)
    print('E. 逐日真实净点')
    print('=' * 96)
    by = {}
    for r in recs:
        by.setdefault(r['day'], []).append(r)
    for day in sorted(by):
        a = by[day]
        m = sum(x['net'] for x in a) / len(a)
        print(f'  {day}  {len(a):>3d} 场  {sum(x["n"] for x in a):>4d} 局  '
              f'净 {m:+8.0f} 点/场  {sum(x["net"] for x in a):+8d} 点合计  '
              f'和了 {sum(x["h"] for x in a)}/放铳 {sum(x["di"] for x in a)}')


if __name__ == '__main__':
    main()
