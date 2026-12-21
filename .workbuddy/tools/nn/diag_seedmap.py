# -*- coding: utf-8 -*-
"""反推 seed → 局名 的正确映射（`seed` 是「成功局」序号，不是文件下标）。

指纹：导出的一局里所有 `turn` 都是该局 review 记录的**我方下标**，
所以 `turns(seed) ⊆ mine(name)` 必须成立；再要求计数接近，通常唯一。
"""
import glob, json, os, collections
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
REVIEW = os.path.join(ROOT, 'logs', 'engine_review_best.json')


def main():
    rv = json.load(open(REVIEW, encoding='utf-8'))
    d = np.load(os.path.join(HERE, 'buffer', 'real_v6.npz'), allow_pickle=True)
    ptr = d['ptr'].astype(np.int64); seed = d['seed'].astype(np.int64)
    turn = d['turn'].astype(np.int64)

    T = collections.defaultdict(list)
    for i in range(len(ptr) - 1):
        T[int(seed[i])].append(int(turn[i]))

    # 每局的「我方记录下标」集合（trigger_actor == seat）
    mine = {}
    for name, recs in rv.items():
        mine[name] = {int(r['idx']) for r in recs
                      if int(r.get('trigger_actor', -2)) == int(r.get('seat', -1))}

    resolved = 0
    multi = 0
    none_ = 0
    mapping = {}
    for s in sorted(T):
        ts = set(T[s])
        cand = [n for n, m in mine.items() if ts <= m]
        if len(cand) == 1:
            resolved += 1
            mapping[s] = cand[0]
        elif len(cand) > 1:
            multi += 1
        else:
            none_ += 1
    print('seed 数 %d：唯一解 %d / 多解 %d / 无解 %d'
          % (len(T), resolved, multi, none_))
    if none_:
        for s in sorted(T):
            ts = set(T[s])
            if not any(ts <= m for m in mine.values()):
                print('  无解样例 seed %d：turn %s' % (s, sorted(ts)[:12]))
                break

    # 用唯一解算真实覆盖率
    tot_mine = sum(len(mine[mapping[s]]) for s in mapping)
    tot_got = sum(len(T[s]) for s in mapping)
    print('\n可解局 %d：我方记录 %d / 导出 %d ⇒ 覆盖率 %.1f%%'
          % (len(mapping), tot_mine, tot_got, 100.0 * tot_got / max(tot_mine, 1)))
    json.dump({str(k): v for k, v in mapping.items()},
              open(os.path.join(HERE, 'buffer', 'seedmap.json'), 'w'),
              ensure_ascii=False, indent=0)
    print('→ buffer/seedmap.json')


if __name__ == '__main__':
    main()
