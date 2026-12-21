#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""引擎分歧聚类审计 —— 把 mortal/akochan 分歧表变成"算法优化线索"。

背景（用户 2026-10-26 提问"怎么让 mortal/akochan 真正优化算法"）：
`mortal_vs_actual.csv` / `akochan_vs_actual.csv` 里每一行 = 引擎推荐牌 vs
程序实际打出的牌。单行没价值，聚成"类型画像"就有价值了：

  引擎要【字牌】→ 实际打【中张】= 程序在拆字牌/留中张（r57.10d 拆中同类）；
  引擎要【中张】→ 实际打【幺九】= 程序在清幺九追断幺（做牌窗口 ty 同类）；
  高 q 分歧 = 引擎很有把握但程序完全相反 = 优先级最高的错题。

输出 logs/engine_diverge_audit.md（人类可读画像 + 下次改算法时的核对清单）。
用法: python engine_diverge_audit.py
"""
import csv
import io
import os
import sys
from collections import Counter

_LOGS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     '..', '..', 'logs')
_HONOR_CN = {'E': '东', 'S': '南', 'W': '西', 'N': '北',
             'P': '白', 'F': '发', 'C': '中'}
_SUIT_CN = {'m': '万', 'p': '筒', 's': '条'}


def tile_kind(code):
    """牌代码 → (类别, 花色, 数值|字名)。num 类别：yao(幺九)/chu(中张)。"""
    code = str(code).strip()
    if not code:
        return ('?', '?', '?')
    if len(code) == 1 and code in _HONOR_CN:      # 字牌符号
        return ('honor', 'z', _HONOR_CN[code])
    num = code[0]
    suf = code[-1]
    if suf in ('m', 'p', 's') and num.isdigit():
        n = int(num)
        kind = 'yao' if n in (1, 9) else 'chu'
        return (kind, suf, n)
    return ('?', '?', str(code))


def load(path):
    rows = []
    if not os.path.exists(path):
        return rows
    with io.open(path, 'r', encoding='utf-8-sig') as f:
        r = csv.DictReader(f)
        for row in r:
            cols = [row.get(c, '') for c in row]
            if len(cols) < 3:
                continue
            engine = cols[1].strip()
            actual = cols[2].strip()
            q = cols[3].strip()
            try:
                qv = float(q)
            except Exception:
                qv = 0.0
            rows.append({'engine': engine, 'actual': actual, 'q': qv})
    return rows


def audit(name, rows):
    out = []
    out.append('\n## %s 分歧聚类画像\n' % name)
    out.append('样本：%d 条分歧。类型约定：字牌=风/三元；幺九=1/9；中张=2~8。\n' % len(rows))
    kind_m = Counter()
    suit_m = Counter()
    num_lift = Counter()
    for r in rows:
        ek = tile_kind(r['engine'])
        ak = tile_kind(r['actual'])
        kind_m[(ek[0], ak[0])] += 1
        suit_m[(ek[1], ak[1])] += 1
        if ek[1] == ak[1] and ek[1] in ('m', 'p', 's') \
                and isinstance(ek[2], int) and isinstance(ak[2], int):
            num_lift[ek[2] - ak[2]] += 1

    out.append('### 类型 3×3（引擎 → 程序）\n')
    out.append('| 引擎\\程序 | 字牌 | 幺九 | 中张 |')
    out.append('|---|---|---|---|')
    for e in ('honor', 'yao', 'chu'):
        cells = []
        for a in ('honor', 'yao', 'chu'):
            cells.append(str(kind_m.get((e, a), 0)))
        out.append('| %s | %s |' % (
            {'honor': '字牌', 'yao': '幺九', 'chu': '中张'}[e],
            ' | '.join(cells)))
    en, ac = 0, 0
    for (e, a), c in kind_m.items():
        if e == 'honor' and a != 'honor':
            en += c
        if a == 'honor' and e != 'honor':
            ac += c
    out.append('\n- **程序在拆字牌、引擎在留/打数牌**：%d 条（其中引擎要字牌而程序打数牌）' % en)
    out.append('- **程序在打字牌、引擎打数牌**：%d 条' % ac)

    out.append('\n### 花色 4×4（引擎 → 程序）\n')
    out.append('| 引擎\\程序 | 万 | 筒 | 条 | 字 |')
    out.append('|---|---|---|---|---|')
    for e in ('m', 'p', 's', 'z'):
        cells = []
        for a in ('m', 'p', 's', 'z'):
            cells.append(str(suit_m.get((e, a), 0)))
        out.append('| %s | %s |' % (_SUIT_CN.get(e, '字'),
                                    ' | '.join(cells)))

    out.append('\n### 同花色数值差（引擎选值 - 程序选值）\n')
    d = sorted(num_lift.items(), key=lambda x: -x[1])[:8]
    out.append('| 差值 | 次数 | 含义 |')
    out.append('|---|---|---|')
    for k, c in d:
        if k == 0:
            out.append('| 0 | %d | 同牌同值但仍分歧（摸切/里张取向） |' % c)
        elif abs(k) > 3:
            out.append('| %+d | %d | 引擎选单边 vs 程序选另一边（边张/中心取舍差异） |' % (k, c))
        else:
            out.append('| %+d | %d | 近邻取舍差异 |' % (k, c))

    # 高 q / 高确定性分歧（q 的正负按引擎口径：mortal 概率 q→0.5~1 自信；
    # ako q 期望 <0，越负越自信。统一取 abs(q-0.5) 或 -q）
    out.append('\n### 引擎最有把握的分歧 TOP 12\n')
    if rows and rows[0].get('q') is not None:
        def _conf(r):
            if 0.0 <= r['q'] <= 1.0:
                return abs(r['q'] - 0.5)
            return abs(r['q'])
        top = sorted(rows, key=_conf, reverse=True)[:12]
        out.append('| 引擎 | 程序 | q | 解读 |')
        out.append('|---|---|---|---|')
        for r in top:
            ek, ak = tile_kind(r['engine']), tile_kind(r['actual'])
            out.append('| %s | %s | %.3f | %s引擎要%s vs 程序打%s |' % (
                r['engine'], r['actual'], r['q'],
                name.split('_')[0] if name else '', ek[2], ak[2]))
    return '\n'.join(out)


def main():
    lines = ['# 引擎分歧聚类审计（2026-10-26 首版）',
             '',
             '> 用途：把 mortal/akochan 分歧表聚成**算法系统性偏差**画像。',
             '> 每一类都是将来改算法时对得上的“错题本”。']
    for fname, label in (('mortal_vs_actual.csv', 'Mortal'),
                         ('akochan_vs_actual.csv', 'akochan')):
        p = os.path.join(_LOGS, fname)
        rows = load(p)
        lines.append(audit(label, rows))
    out = '\n'.join(lines) + '\n'
    op = os.path.join(_LOGS, 'engine_diverge_audit.md')
    with io.open(op, 'w', encoding='utf-8', newline='') as f:
        f.write(out)
    print(out)
    print('== 已写入 %s ==' % op)


if __name__ == '__main__':
    main()