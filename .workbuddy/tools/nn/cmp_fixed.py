# -*- coding: utf-8 -*-
"""v4 vs v6 的正确对比（按局名 + review 下标配对，不用 seed）。

★为什么必须重做★
`seed` 是「成功局计数器」：某局导出失败就不递增，后面的 seed 整体前移。
v5 成功 355 局、v6 成功 436 局，实测 **275/355 个 seed 在两版之间错位**。
按 seed 分组做的配对检验，等于拿 A 局的预测去比 B 局的标签 ——
数字看着合理（ΔQ +0.207, p=0.008），结论完全无效。

正确做法：
  1. 用「我方打出的牌序列」把 seed 反解成局名（`diag_seedmap2.py`）
  2. 只在**两边都解出**的局上比
  3. 局内用 review 下标（`turn`）配对同一条决策
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from grid_oof import spearman, paired_t        # noqa: E402

OUT = os.path.join(HERE, 'buffer', 'v6cmp')


def load(tag, mapfile):
    z = np.load(os.path.join(OUT, tag + '.npz'), allow_pickle=True)
    mp = json.load(open(os.path.join(HERE, 'buffer', mapfile), encoding='utf-8'))
    seed = z['seed'].astype(np.int64)
    turn = z['turn'].astype(np.int64)
    name = [mp.get(str(int(s))) for s in seed]
    return dict(z=z, name=name, turn=turn, seed=seed,
                q=z['q'].astype(float), ptr=z['ptr'].astype(np.int64),
                hz=z['hz'].astype(float), ids=z['ids'].astype(np.int64))


def decisions(D):
    """→ {(局名, review下标): 决策信息}"""
    out = {}
    for n, i in enumerate(D['ids']):
        nm = D['name'][n]
        if nm is None:
            continue
        s, e = D['ptr'][i], D['ptr'][i + 1]
        if e - s < 2:
            continue
        out[(nm, int(D['turn'][n]))] = dict(
            s=int(s), e=int(e),
            dq_lin=D['q'][s:e], hz_seg=D['hz'][s:e],
            seed=int(D['seed'][n]))
    return out


def score(D, key, s, e):
    q, v, hz = D['q'], D['z'][key], D['hz']
    b = s + int(np.argmax(q[s:e]))
    j = s + int(np.argmax(v[s:e]))
    return q[b] - q[j], hz[j], spearman(v[s:e], q[s:e]), np.nanmean(hz[s:e])


def main():
    A = load('v4', 'seedmap_real_v5.json')
    B = load('v6', 'seedmap_real_v6.json')
    DA, DB = decisions(A), decisions(B)
    common = set(DA) & set(DB)
    games = sorted({n for n, _ in common})
    print('v4 解出决策 %d / v6 解出决策 %d' % (len(DA), len(DB)))
    print('按 (局名, review下标) 配对成功 %d 条，覆盖 %d 局' % (len(common), len(games)))
    if not common:
        return 1

    print('\n%-8s %-14s %8s %10s %10s %10s %8s'
          % ('数据', '头', 'n', 'Q损失', 'ρ', '点炮率', '相对点炮'))
    keys_sorted = sorted(common)
    rows = {}
    for tag, D, DD in (('v4', A, DA), ('v6', B, DB)):
        for key in ('lin_pw', 'mlp_rank_avg', 'ens_b'):
            dq, dh, rl, bh = [], [], [], []
            for k in keys_sorted:
                s, e = DD[k]['s'], DD[k]['e']
                a, b, c, d = score(D, key, s, e)
                dq.append(a); dh.append(b); rl.append(c); bh.append(d)
            dq, dh, rl, bh = map(np.array, (dq, dh, rl, bh))
            rows[(tag, key)] = dq
            print('%-8s %-14s %8d %10.4f %+10.4f %10.5f %8.3f'
                  % (tag, key, len(dq), dq.mean(), np.nanmean(rl),
                     dh.mean(), dh.mean() / np.nanmean(bh)))

    # 逐局配对
    gid = np.array([k[0] for k in keys_sorted])
    ug = np.array(sorted(set(gid.tolist())))
    grp = {n: np.where(gid == n)[0] for n in ug}
    print('\n逐局配对：')
    for key in ('lin_pw', 'mlp_rank_avg', 'ens_b'):
        a = np.array([np.mean(rows[('v4', key)][grp[n]]) for n in ug])
        b = np.array([np.mean(rows[('v6', key)][grp[n]]) for n in ug])
        d = a - b
        t, p = paired_t(d)
        print('  %-14s ΔQ %+0.4f（t=%+0.2f, p=%.4f, 局数 %d, 改善 %d）'
              % (key, d.mean(), t, p, len(ug), int((d > 0).sum())))
    return 0


if __name__ == '__main__':
    sys.exit(main())
