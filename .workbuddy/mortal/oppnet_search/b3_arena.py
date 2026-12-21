import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import torch

import arena as AR
import base as B
import grp_pot as G
from engine_b import EngineB


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--alpha', type=float, required=True)
    ap.add_argument('--tag', required=True)
    ap.add_argument('--seeds', type=int, default=200)
    ap.add_argument('--seed-start', type=int, default=160000)
    ap.add_argument('--k', type=int, default=24)
    ap.add_argument('--ptq', type=float, default=None)
    ap.add_argument('--sharp', type=float, default=None)
    args = ap.parse_args()
    sc = json.load(open(os.path.join(B.CACHE, 'a1_scale_kyoku.json'), encoding='utf-8'))
    ptq = args.ptq if args.ptq is not None else float(sc['scale_with_intercept'])
    sharp = args.sharp
    if sharp is None:
        ws = os.path.join(B.CACHE, 'wait_sharp.json')
        sharp = float(json.load(open(ws, encoding='utf-8'))['c']) if os.path.isfile(ws) else 1.0
    rt = B.Runtime(torch.device('cuda'))
    grp = G.load()
    champ = B.S42GraphEngine(rt.graph, 's42_graph')
    chal = EngineB(rt, grp, args.alpha, K=args.k, ptq=ptq, sharp=sharp, name='engine_b_' + args.tag,
                   stats_out=os.path.join(B.CACHE, 'engine_b_%s_stats.json' % args.tag))
    res = AR.run_arena(chal, champ, args.tag, seeds=args.seeds, seed_start=args.seed_start)
    res['route'] = 'B'
    res['alpha'] = args.alpha
    res['K'] = args.k
    res['ptq'] = ptq
    res['sharp'] = sharp
    try:
        chal.dump_stats()
        res['engine_stats'] = json.load(open(chal.stats_out, encoding='utf-8'))
    except Exception:
        pass
    B.dump_json(res, os.path.join(B.CACHE, 'arena_%s.json' % args.tag))


if __name__ == '__main__':
    main()
