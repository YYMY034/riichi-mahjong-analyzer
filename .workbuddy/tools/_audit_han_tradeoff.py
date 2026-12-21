# -*- coding: utf-8 -*-
"""_audit_han_tradeoff.py —— 「优先保打点」是否真的在起作用？

假设链（r57.66）
----------------
10/26 19:28 版本边界之后，推荐理由中新增：
  🎯 打点潜力：打出后约N番 ... —— **同等进度下优先保打点**
  🔄 死待换听：打 X 退一向听，新待牌进张 N 枚
若这两条真的改了决策，则必然出现**可预测的签名**：
  (a) 我的和了**番数/点数上升**（打点优先成功）
  (b) 和了率**下降**（为打点牺牲速度）
  (c) 放铳点数**上升**（为了大牌更晚收手 / 更敢冲）
本脚本直接量 (a)：用「🎉 我荣和 N番M符 ...（X点）」逐局文本，按边界分两段对比。
(c) 只能用最终 delta 量（text 里他家番数缺失）。

另量触发频次：`死待换听` / `打点潜力` 每条局出现几次。

用法：python _audit_han_tradeoff.py [cut_iso]   默认 2026-10-26T19:28
"""
from __future__ import annotations
import glob, json, os, re, sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')
CUT = sys.argv[1] if len(sys.argv) > 1 else '2026-10-26T19:28'

RE_MY_HORA = re.compile(r'🎉\s*我(荣和|自摸)\s*(\d+)番(\d+)符[^（(]*[（(](\d+)点')
RE_KIND = {
    '死待换听': re.compile(r'死待换听'),
    '打点潜力': re.compile(r'打点潜力'),
    '可做对对和': re.compile(r'可做对对和'),
    '可做三色同顺': re.compile(r'可做三色同顺'),
    '保持大番路线': re.compile(r'保持大番路线'),
    '只提醒不自动碰': re.compile(r'只提醒不自动碰'),
}


def stat(v):
    if not v:
        return 'n=0'
    v2 = sorted(v)
    m = sum(v) / len(v)
    sd = (sum((x - m) ** 2 for x in v) / max(1, len(v) - 1)) ** 0.5
    return (f'n={len(v):>4d}  均 {m:>7.2f}  中位 {v2[len(v2)//2]:>6.1f}  '
            f'SD {sd:>6.2f}  最大 {v2[-1]:>6.1f}')


def main():
    seg = {'前': defaultdict(list), '后': defaultdict(list)}
    cnt = {'前': Counter(), '后': Counter()}
    nkyoku = Counter()
    for p in sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json'))):
        d = json.load(open(p, encoding='utf-8'))
        for e in d.get('events') or []:
            m = ((e.get('details') or {}).get('message') or '')
            if not m:
                continue
            ts = e.get('timestamp') or ''
            s = '前' if ts < CUT else '后'
            if 'ActionNewRound -> new_round' in m:
                nkyoku[s] += 1
            mm = RE_MY_HORA.search(m)
            if mm:
                seg[s]['番'].append(int(mm.group(2)))
                seg[s]['符'].append(int(mm.group(3)))
                seg[s]['点'].append(int(mm.group(4)))
                seg[s]['和种类'].append(1 if mm.group(1) == '荣和' else 0)
            for name, rx in RE_KIND.items():
                if rx.search(m):
                    cnt[s][name] += 1

    print(f'cut = {CUT}')
    print('=' * 92)
    print('A. 局数与触发频次')
    print('=' * 92)
    for s in ('前', '后'):
        n = max(1, nkyoku[s])
        print(f'  {s}: {nkyoku[s]:>5d} 局')
        for name in RE_KIND:
            print(f'      {name:<14s} {cnt[s][name]:>6d} 次   {cnt[s][name]/n:>7.2f} 次/局')

    print()
    print('=' * 92)
    print('B. ★我方和了的番数 / 符数 / 点数★（核心：打点优先是否生效）')
    print('=' * 92)
    for k in ('番', '符', '点'):
        print(f'  {k}：')
        for s in ('前', '后'):
            print(f'    {s}  {stat(seg[s][k])}')

    print()
    print('=' * 92)
    print('C. 番数分布（占比）')
    print('=' * 92)
    for s in ('前', '后'):
        c = Counter(seg[s]['番'])
        tot = sum(c.values())
        if not tot:
            continue
        print(f'  {s}（n={tot}）: ' + '  '.join(
            f'{h}番 {100.0*c[h]/tot:.0f}%' for h in sorted(c)))

    print()
    print('=' * 92)
    print('D. 解释')
    print('=' * 92)
    if seg['前']['番'] and seg['后']['番']:
        m1 = sum(seg['前']['番']) / len(seg['前']['番'])
        m2 = sum(seg['后']['番']) / len(seg['后']['番'])
        p1 = sum(seg['前']['点']) / len(seg['前']['点'])
        p2 = sum(seg['后']['点']) / len(seg['后']['点'])
        print(f'  平均番数 {m1:.2f} → {m2:.2f}  ({m2-m1:+.2f})')
        print(f'  平均点数 {p1:.0f} → {p2:.0f}  ({p2-p1:+.0f})')
        if m2 > m1 + 0.05:
            print('  ⇒ 番数上升：**「优先保打点」确实生效了**，代价是和了率（见 _diag_split_at）')
        elif m2 < m1 - 0.05:
            print('  ⇒ 番数下降：打点优先**没生效**或被别的东西压过')
        else:
            print('  ⇒ 番数基本不变：打点优先不是主因')


if __name__ == '__main__':
    main()
