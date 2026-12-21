# -*- coding: utf-8 -*-
"""v6 覆盖率对账（正确基准：review 记录）。

`turn` 是 **review 记录下标**（`inv[dahai_idx]`），不是事件下标。
所以「引擎做过多少次出牌决策」= review 里 seat==我 且 trigger_type=='dahai'
且 trigger_actor==我 的记录条数。导出的决策数应该等于它。
"""
import glob, json, os, sys, collections
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MJAI = os.path.join(ROOT, 'logs', 'mjai')
REVIEW = os.path.join(ROOT, 'logs', 'engine_review_best.json')


def seat_from_tehais(path):
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            ev = json.loads(line)
            if ev.get('type') == 'start_kyoku':
                th = ev.get('tehais') or []
                cand = [i for i, h in enumerate(th)
                        if len([x for x in (h or []) if x != '?']) >= 13]
                return cand[0] if len(cand) == 1 else None
    return None


def main():
    files = sorted(glob.glob(os.path.join(MJAI, '*.mjson')))
    rv = json.load(open(REVIEW, encoding='utf-8'))
    d = np.load(os.path.join(HERE, 'buffer', 'real_v6.npz'), allow_pickle=True)
    ptr = d['ptr'].astype(np.int64); seed = d['seed'].astype(np.int64)
    got = collections.Counter(int(seed[i]) for i in range(len(ptr) - 1))

    n_truth = n_got = 0
    rows = []
    for gi in sorted(got):
        name = os.path.basename(files[gi])[:-6]
        recs = rv.get(name)
        if recs is None:
            print('!! seed %d 在 review 里找不到：%s' % (gi, name))
            continue
        my = seat_from_tehais(files[gi])
        # ★我方的出牌决策 = trigger_type=='tsumo' 且 trigger_actor==我★
        # trigger_type=='dahai' 是「别家打出、轮到我决定是否鸣牌」，
        # 那是鸣牌决策，不是出牌决策（qmap 挂的是 dahai_idx 的 pai）。
        # ★review 的 actor 是「相对庄家」编号，我方座位也是相对编号★
        # `align_review_to_dahai` 用 off=(my_abs-rev_my)%4 做旋转校正，
        # 所以「我方记录」的判据是 trigger_actor == 记录里的 seat 字段。
        mine = [r for r in recs
                if int(r.get('trigger_actor', -1)) == int(r.get('seat', -2))]
        n_truth += len(mine); n_got += got[gi]
        rows.append((gi, len(mine), got[gi]))

    t = np.array([r[1] for r in rows]); g = np.array([r[2] for r in rows])
    print('局数 %d' % len(rows))
    print('review 里我方 dahai 决策 %d / 导出 %d ⇒ 覆盖率 %.1f%%'
          % (n_truth, n_got, 100.0 * n_got / max(n_truth, 1)))
    print('每局：review %.2f / 导出 %.2f' % (t.mean(), g.mean()))
    print('导出 > review 的局：%d' % int((g > t).sum()))
    diff = t - g
    print('\n缺口（review − 导出）：')
    vals, cts = np.unique(diff, return_counts=True)
    for v, c in zip(vals, cts):
        if c >= 3:
            print('  %+3d : %4d 局' % (v, c))
    print('  缺口合计 %d 个决策（占 %.1f%%）'
          % (int(diff.sum()), 100.0 * diff.sum() / max(n_truth, 1)))


if __name__ == '__main__':
    main()
