# -*- coding: utf-8 -*-
"""同一份数据上比：默认单头（j2 联合头） vs 集成头（ENS）。

★ rescore_final 会**原地重排** rs，所以每一轮都必须重建 blocks，
  否则第二轮拿到的 rs[:2] 已经是上一轮策略的 top2，比出来的是噪音。
"""
import os, sys, math, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.pop('ZSMJ_NN_ENS', None)
os.environ['ZSMJ_NN_LAMBDA'] = '0'

import neural_brain as NB
import verify_runtime_v7 as V

SPEC = 'rank_mlp_s0+rank_mlp_s1+rank_mlp_s2,lw_mlp,pw_value'
D = np.load(os.path.join(HERE, 'buffer', 'real_v6.npz'), allow_pickle=True)
q = D['q'].astype(float); hz = D['hz'].astype(float)


def run():
    blocks, terms = V.build_recs(D, NB)
    ql = np.zeros(len(blocks)); hl = np.zeros(len(blocks)); bad = 0
    for n, (i, s, e, rs) in enumerate(blocks):
        b = s + int(np.argmax(q[s:e]))
        tiles0 = [r['tile'] for r in rs]
        NB.rescore_final(rs, rs[:2], terms, rs)
        if sorted(r['tile'] for r in rs) != sorted(tiles0):
            bad += 1
        j = s + tiles0.index(rs[0]['tile'])
        ql[n] = q[b] - q[j]; hl[n] = hz[j]
    return ql, hl, bad, blocks


NB._ENS = []
q1, h1, b1, blocks = run()
base = np.array([np.nanmean(hz[s:e]) for _i, s, e, _r in blocks])

os.environ['ZSMJ_NN_ENS'] = SPEC
NB._ENS = NB._parse_ens()
NB._ens_cache.clear()
q2, h2, b2, _ = run()

print('单头 j2 联合头：Q %.4f  点炮率 %.5f  相对点炮 %.3f  不变量破坏 %d'
      % (q1.mean(), h1.mean(), h1.mean() / base.mean(), b1))
print('集成 ENS      ：Q %.4f  点炮率 %.5f  相对点炮 %.3f  不变量破坏 %d'
      % (q2.mean(), h2.mean(), h2.mean() / base.mean(), b2))
d_ = q1 - q2
sd = d_.std(ddof=1)
p = math.erfc(abs(d_.mean() / (sd / math.sqrt(len(d_)))) / math.sqrt(2))
print('Δ(单头−集成) Q %+0.4f  p=%.4f' % (d_.mean(), p))
