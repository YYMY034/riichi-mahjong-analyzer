# -*- coding: utf-8 -*-
"""对比两份 offline_discard_probe 产物：两版在同一批真实决策点上的分歧。

用法：python _diff_replay_versions.py A.json B.json [A名] [B名]

口径：
  · 对齐键 = (局名, idx)。两边都 empty 或任一 _error 的点跳过（记入无效数）。
  · 分歧 = my_top1 不同（tile 字符串原样比较，含赤五 r 后缀 ⇒ 先归一）。
  · 附带：各版 Top1 与"实际打出"（actual）的一致率，作参照（不是标准）。
"""
import collections
import json
import sys

sys.stdout.reconfigure(encoding='utf-8')


def norm(t):
    if not t:
        return t
    return t[:-1] if t.endswith('r') else t


def main():
    fa, fb = sys.argv[1], sys.argv[2]
    na = sys.argv[3] if len(sys.argv) > 3 else fa
    nb = sys.argv[4] if len(sys.argv) > 4 else fb
    A = json.load(open(fa, encoding='utf-8'))
    B = json.load(open(fb, encoding='utf-8'))

    games = sorted(set(A) & set(B))
    n_pts = n_valid = n_diff = 0
    n_actual_a = n_actual_b = 0
    diff_games = collections.Counter()
    diff_samples = []
    for g in games:
        ra = {r.get('idx'): r for r in A[g] if isinstance(r, dict)}
        rb = {r.get('idx'): r for r in B[g] if isinstance(r, dict)}
        for idx in sorted(set(ra) & set(rb), key=lambda x: (x is None, x)):
            xa, xb = ra[idx], rb[idx]
            n_pts += 1
            if xa.get('empty') or xb.get('empty'):
                continue
            if '_error' in xa or '_error' in xb:
                continue
            ta, tb = norm(xa.get('my_top1')), norm(xb.get('my_top1'))
            if not ta or not tb:
                continue
            n_valid += 1
            act = norm(xa.get('actual'))
            if ta == act:
                n_actual_a += 1
            if tb == act:
                n_actual_b += 1
            if ta != tb:
                n_diff += 1
                diff_games[g] += 1
                if len(diff_samples) < 12:
                    diff_samples.append(
                        '%s idx=%s 巡%s 触发=%s 实际=%s  A=%s B=%s'
                        % (g, idx, xa.get('junme'), xa.get('trigger_pai'),
                           xa.get('actual'), ta, tb))

    print('=' * 74)
    print('真实日志回放版本对比：%s vs %s' % (na, nb))
    print('局数 %d ｜ 决策点 %d ｜ 有效（两边都出了完整排序）%d'
          % (len(games), n_pts, n_valid))
    if n_valid:
        print('Top1 分歧 %d 点 = %.2f%%' % (n_diff, 100.0 * n_diff / n_valid))
        print('与实际打出一致率：%s %.1f%% ｜ %s %.1f%%'
              % (na, 100.0 * n_actual_a / n_valid,
                 nb, 100.0 * n_actual_b / n_valid))
        print('有分歧的局 %d / %d' % (len(diff_games), len(games)))
        for s in diff_samples:
            print('  ' + s)
    print('=' * 74)


if __name__ == '__main__':
    main()
