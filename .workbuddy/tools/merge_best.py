# -*- coding: utf-8 -*-
"""按「哪一版更接近满覆盖」合并重跑结果（不是无脑覆盖）

为什么不用 merge_review.py 的无条件覆盖：
    重跑不是单调变好的。实测 105 局重跑里 28 局提升、31 局**变差**
    （例：12005_g05 从 cov=1.0 变成 1.92 —— akochan 一个决策吐了多条数组，
     zip 对齐整体错位，Top1 直接不可信）。无条件覆盖等于拿脏数据换干净数据。

判据：score = |coverage − 1.0|，越小越好（1.0 是唯一"输出数==决策点数"的诚实状态）；
     score 相同则优先无 assert，再优先决策点更多的那版。

用法：
    python merge_best.py --master logs/engine_review.json \
        --master-status logs/engine_review_status.json \
        --patch .workbuddy/tmp/regen/ako_batch.json \
        --patch-status .workbuddy/tmp/regen/ako_batch_status.json \
        --out logs/engine_review_best.json --out-status logs/engine_review_best_status.json
"""
import argparse
import io
import json


def load(p):
    with io.open(p, encoding='utf-8') as f:
        return json.load(f)


def score(dec, st):
    cov = (st or {}).get('coverage')
    if cov is None:
        return (9.0, 1, 0)
    return (round(abs(cov - 1.0), 4),
            1 if (st or {}).get('assert_failed') else 0,
            -(len(dec) if isinstance(dec, list) else 0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--master', required=True)
    ap.add_argument('--master-status', required=True)
    ap.add_argument('--patch', required=True)
    ap.add_argument('--patch-status', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--out-status', required=True)
    args = ap.parse_args()

    m, ms = load(args.master), load(args.master_status)
    p, ps = load(args.patch), load(args.patch_status)

    keep, take = [], []
    for k, dec in p.items():
        if k not in m:
            keep.append(k)
            continue
        if score(dec, ps.get(k)) < score(m[k], ms.get(k)):
            take.append(k)
        else:
            keep.append(k)
    for k in take:
        m[k], ms[k] = p[k], ps[k]
    for k in keep:
        if k not in m:
            m[k], ms[k] = p[k], ps.get(k)

    with io.open(args.out, 'w', encoding='utf-8') as f:
        json.dump(m, f, ensure_ascii=False)
    with io.open(args.out_status, 'w', encoding='utf-8') as f:
        json.dump(ms, f, ensure_ascii=False, indent=1)

    cov = [v.get('coverage', 0) for v in ms.values() if v.get('expected_triggers')]
    exact = sum(1 for c in cov if abs(c - 1.0) < 1e-6)
    print('采用重跑版 %d 局，保留原版 %d 局，新增 %d 局' % (len(take), len(keep), 0))
    print('合并后：%d 局 / 决策点 %d / cov 均值 %.4f / cov==1.0 %d 局 / <95%% %d 局 / assert %d 局'
          % (len(m), sum(len(v) for v in m.values() if isinstance(v, list)),
             sum(cov) / len(cov), exact,
             sum(1 for c in cov if c < 0.95),
             sum(1 for v in ms.values() if v.get('assert_failed'))))
    if take:
        print('采用清单（前 20）：', ', '.join(sorted(take)[:20]))


if __name__ == '__main__':
    main()
