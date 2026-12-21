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
from route_a import RouteAEngine


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tau', type=float, required=True)
    ap.add_argument('--lam', type=float, required=True)
    ap.add_argument('--tag', required=True)
    ap.add_argument('--seeds', type=int, default=200)
    ap.add_argument('--seed-start', type=int, default=150000)
    ap.add_argument('--beta', type=float, default=None)
    args = ap.parse_args()
    kp = json.load(open(os.path.join(B.CACHE, 'grp_hanchan.json'), encoding='utf-8'))
    sc = json.load(open(os.path.join(B.CACHE, 'a1_scale_kyoku.json'), encoding='utf-8'))
    kappa = float(kp['kappa_pt_per_1000'])
    ptq = float(sc['scale_with_intercept'])
    beta = args.beta if args.beta is not None else args.lam * kappa / 1000.0 / ptq
    rt = B.Runtime(torch.device('cuda'))
    champ = B.S42GraphEngine(rt.graph, 's42_graph')
    chal = RouteAEngine(rt, args.tau, beta, name='route_a_' + args.tag,
                        stats_out=os.path.join(B.CACHE, 'engine_a_%s.json' % args.tag))
    res = AR.run_arena(chal, champ, args.tag, seeds=args.seeds, seed_start=args.seed_start)
    res['route'] = 'A'
    res['tau'] = args.tau
    res['lam'] = args.lam
    res['beta'] = beta
    res['kappa'] = kappa
    res['pt_per_q'] = ptq
    B.dump_json(res, os.path.join(B.CACHE, 'arena_%s.json' % args.tag))


if __name__ == '__main__':
    main()
