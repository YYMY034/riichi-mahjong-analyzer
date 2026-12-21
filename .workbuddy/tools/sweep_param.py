# -*- coding: utf-8 -*-
"""通用扫参：改一个环境变量，跑探针 + 四方对比，输出分层 regret

用法：
    python sweep_param.py --games ../tmp/_screen110.txt --env PROBE_MRW \
        --vals 0,2.5,5,7.5
    python sweep_param.py --games ../tmp/_all440.txt --env PROBE_UKW_SCALE \
        --vals 1.0,1.5

指标：
    Top1命中 = 我方 Top1 == 实战切牌（人自己也不是最优，仅作参考）
    ako·X / mor·X = akochan / Mortal 判官下我方的平均 regret，按巡目分层
    越小越好。1-6 巡是本次修复受损最重的区间，重点看它。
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
        print(r.stdout[-1500:])
        print(r.stderr[-1500:])
        raise SystemExit('失败')
    return r.stdout


def run_one(envname, v, games, tag):
    probe = os.path.join(TMP, 'probe_%s.json' % tag)
    four = os.path.join(TMP, 'four_%s.json' % tag)
    print('  [%s=%s] 探针…' % (envname, v), flush=True)
    sh([PY, 'offline_discard_probe.py', '--games', games, '--out', probe,
        '--procs', '4'], {'PROBE_MC': 'off', envname: str(v)})
    print('  [%s=%s] 四方对比…' % (envname, v), flush=True)
    sh([PY, 'four_way_compare.py',
        '--ako', os.path.join(ROOT, 'logs', 'engine_review_best.json'),
        '--ako-st', os.path.join(ROOT, 'logs', 'engine_review_best_status.json'),
        '--mortal', os.path.join(ROOT, 'logs', 'mortal_review.json'),
        '--probe', probe, '--out', four])
    return four


def summarize(four, v):
    d = json.load(io.open(four, encoding='utf-8'))
    pts = d['points']

    def band(j):
        return '1-6' if j <= 6 else ('7-12' if j <= 12 else '13+')

    row = {'v': v, 'n': len(pts)}
    for judge in ('ako', 'mortal'):
        for scope in ('ALL', '1-6', '7-12', '13+'):
            sub = pts if scope == 'ALL' else [p for p in pts
                                              if band(p['junme']) == scope]
            kk = '%s|MY' % judge
            xs = [p['reg'][kk] for p in sub
                  if (p.get('reg') or {}).get(kk) is not None]
            row['%s_%s' % (judge, scope)] = sum(xs) / len(xs) if xs else None
    row['top1'] = sum(1 for p in pts if p.get('m1_hit')) / len(pts)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', required=True)
    ap.add_argument('--env', required=True)
    ap.add_argument('--vals', required=True)
    args = ap.parse_args()

    vals = args.vals.split(',')
    rows = []
    for v in vals:
        tag = ('%s_%s' % (args.env.replace('PROBE_', '').lower(),
                          v)).replace('.', 'p').replace('-', 'm')
        four = run_one(args.env, v, args.games, tag)
        rows.append(summarize(four, v))

    print()
    print('=' * 96)
    print('扫参：%s（regret 越小越好）' % args.env)
    print('=' * 96)
    print('%-7s %7s | %8s %8s %8s %8s | %8s %8s %8s %8s'
          % ('值', 'Top1命中', 'ako·ALL', 'ako·1-6', 'ako·7-12', 'ako·13+',
             'mor·ALL', 'mor·1-6', 'mor·7-12', 'mor·13+'))
    for r in rows:
        print('%-7s %6.1f%% | %8s %8s %8s %8s | %8s %8s %8s %8s'
              % (r['v'], r['top1'] * 100,
                 _f(r.get('ako_ALL')), _f(r.get('ako_1-6')),
                 _f(r.get('ako_7-12')), _f(r.get('ako_13+')),
                 _f(r.get('mortal_ALL')), _f(r.get('mortal_1-6')),
                 _f(r.get('mortal_7-12')), _f(r.get('mortal_13+'))))


def _f(x):
    return '—' if x is None else '%.4f' % x


if __name__ == '__main__':
    main()
