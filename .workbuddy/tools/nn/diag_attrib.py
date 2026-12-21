# -*- coding: utf-8 -*-
"""导出的每个决策，挂到的 review 记录到底是不是「我」的那一条？

判据：review 记录的 `trigger_actor == seat` 才是我方记录（两套编号都是相对庄家）。
`turn` 字段就是 review 记录下标，所以可以直接查。
"""
import glob, json, os, collections
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MJAI = os.path.join(ROOT, 'logs', 'mjai')
REVIEW = os.path.join(ROOT, 'logs', 'engine_review_best.json')


def main():
    files = sorted(glob.glob(os.path.join(MJAI, '*.mjson')))
    rv = json.load(open(REVIEW, encoding='utf-8'))
    d = np.load(os.path.join(HERE, 'buffer', 'real_v6.npz'), allow_pickle=True)
    ptr = d['ptr'].astype(np.int64); seed = d['seed'].astype(np.int64)
    turn = d['turn'].astype(np.int64)

    ok = wrong = oob = 0
    kind = collections.Counter()
    per_game_bad = collections.Counter()
    for i in range(len(ptr) - 1):
        gi = int(seed[i]); ti = int(turn[i])
        name = os.path.basename(files[gi])[:-6]
        recs = rv.get(name) or []
        if ti < 0 or ti >= len(recs):
            oob += 1
            continue
        r = recs[ti]
        if int(r.get('trigger_actor', -2)) == int(r.get('seat', -1)):
            ok += 1
        else:
            wrong += 1
            kind[r.get('trigger_type')] += 1
            per_game_bad[gi] += 1
    n = ok + wrong + oob
    print('导出决策 %d：归因正确 %d（%.1f%%）  归因到别家 %d（%.1f%%）  下标越界 %d'
          % (n, ok, 100.0 * ok / n, wrong, 100.0 * wrong / n, oob))
    print('归因错的那些记录类型：', dict(kind))
    if per_game_bad:
        print('涉及 %d 局，最多的几局：%s'
              % (len(per_game_bad), per_game_bad.most_common(5)))


if __name__ == '__main__':
    main()
