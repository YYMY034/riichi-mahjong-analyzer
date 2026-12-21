# -*- coding: utf-8 -*-
"""扫参：近听档「绝对进张」守护权重（UKEIRE_ABS_W_NEAR / FAR）

背景（2026-10-26）：
    对手副露修正后，`_get_known_used_counter` 真的扣掉了别家碰杠的牌 ⇒
    牌池变小 ⇒ `_uk_gap = base_ukeire - new_ukeire` 系统性缩小 ⇒
    `min(gap,12) * _uk_w` 这道守护整体欠罚。
    实测 g02 第 2 巡：gap 10→7，少罚 6.6 分，Top1 因此翻转。
    判官口径下 1–6 巡显著变差（+0.040 / +0.102）。

做法：
    对每个缩放系数 k，跑一遍 440 局探针 + 四方对比，记录
      · 我方 Top1 == 实战
      · akochan 判官 / Mortal 判官 下的我方 regret（整体 + 1-6 巡）
      · 我方 vs 实战的配对差
    找"整体不退化 + 1-6 巡回升"的 k。

用法：
    python sweep_ukw.py --games ../tmp/_all440.txt --ks 1.0,1.5,2.0
    python sweep_ukw.py --games ../tmp/_mc24.txt --ks 1.0,1.5,2.0,3.0   # 快速筛选
"""
import argparse
import io
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PY = sys.executable
TMP = os.path.join(ROOT, '.workbuddy', 'tmp')


def sh(cmd, env=None):
    e = dict(os.environ)
    e.update(env or {})
    r = subprocess.run(cmd, cwd=HERE, env=e, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-2000:])
        print(r.stderr[-2000:])
        raise SystemExit('失败：%s' % ' '.join(cmd[:2]))
    return r.stdout


def run_one(k, games, tag):
    probe = os.path.join(TMP, 'probe_uk_%s.json' % tag)
    four = os.path.join(TMP, 'four_uk_%s.json' % tag)
    print('  [k=%.2f] 探针…' % k, flush=True)
    sh([PY, 'offline_discard_probe.py', '--games', games, '--out', probe,
        '--procs', '4'], {'PROBE_MC': 'off', 'PROBE_UKW_SCALE': '%.4f' % k})
    print('  [k=%.2f] 四方对比…' % k, flush=True)
    sh([PY, 'four_way_compare.py',
        '--ako', os.path.join(ROOT, 'logs', 'engine_review_best.json'),
        '--ako-st', os.path.join(ROOT, 'logs', 'engine_review_best_status.json'),
        '--mortal', os.path.join(ROOT, 'logs', 'mortal_review.json'),
        '--probe', probe, '--out', four])
    return four


def summarize(four, k):
    d = json.load(io.open(four, encoding='utf-8'))
    pts = d['points']

    def band(j):
        return '1-6' if j <= 6 else ('7-12' if j <= 12 else '13+')

    row = {'k': k, 'n': len(pts)}
    for judge in ('ako', 'mortal'):
        for scope in ('ALL', '1-6', '7-12', '13+'):
            sub = pts if scope == 'ALL' else [p for p in pts
                                              if band(p['junme']) == scope]
            kk = '%s|MY' % judge
            xs = [p['reg'][kk] for p in sub
                  if (p.get('reg') or {}).get(kk) is not None]
            row['%s_%s' % (judge, scope)] = sum(xs) / len(xs) if xs else None
    row['top1_hit'] = sum(1 for p in pts if p.get('m1_hit')) / len(pts)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', required=True)
    ap.add_argument('--ks', default='1.0,1.5,2.0')
    args = ap.parse_args()

    ks = [float(x) for x in args.ks.split(',')]
    rows = []
    for k in ks:
        tag = ('%.2f' % k).replace('.', 'p')
        four = run_one(k, args.games, tag)
        rows.append(summarize(four, k))

    print()
    print('=' * 92)
    print('绝对进张守护权重扫参（k = 相对当前 2.2/1.0 的倍数）')
    print('=' * 92)
    print('%-5s %7s | %8s %8s | %8s %8s | %8s %8s'
          % ('k', 'Top1命中', 'ako·ALL', 'ako·1-6', 'ako·7-12', 'ako·13+',
             'mor·ALL', 'mor·1-6'))
    for r in rows:
        print('%-5.2f %6.1f%% | %8s %8s | %8s %8s | %8s %8s'
              % (r['k'], r['top1_hit'] * 100,
                 _f(r.get('ako_ALL')), _f(r.get('ako_1-6')),
                 _f(r.get('ako_7-12')), _f(r.get('ako_13+')),
                 _f(r.get('mortal_ALL')), _f(r.get('mortal_1-6'))))
    print()
    print('（regret 越小越好；ako = akochan 判官，mor = Mortal 判官）')


def _f(x):
    return '—' if x is None else '%.4f' % x


if __name__ == '__main__':
    main()
