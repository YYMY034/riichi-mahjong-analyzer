import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
import torch

import arena as AR
import base as B
import grp_pot as G
from route_a import RouteAEngine
from engine_b import EngineB

TAU = 0.35
LAM = 0.30


def pooled(a, b):
    d = list(a['per_seed_diff']) + list(b['per_seed_diff'])
    ps = B.paired_stats(d)
    w = b['games'] / float(a['games'] + b['games'])
    out = {'games': a['games'] + b['games'], 'seeds': ps['n'], 'pair_diff_pt': ps['mean'],
           'pair_diff_ci95': ps['ci95'], 'pair_diff_z': ps['z'], 'pair_diff_p': ps['p']}
    for k in ('challenger_rank_dist', 'champion_rank_dist'):
        out[k] = [x + y for x, y in zip(a[k], b[k])]
    for k in ('challenger_rank_rates', 'champion_rank_rates', 'challenger_avg_rank', 'champion_avg_rank',
              'fourth_avoid_rate', 'champion_fourth_avoid_rate', 'first_rate', 'champion_first_rate',
              'challenger_avg_pt', 'champion_avg_pt', 'challenger_avg_pt_fm', 'champion_avg_pt_fm',
              'challenger_agari_rate', 'champion_agari_rate', 'challenger_houjuu_rate', 'champion_houjuu_rate',
              'challenger_riichi_rate', 'champion_riichi_rate', 'challenger_fuuro_rate', 'champion_fuuro_rate',
              'challenger_avg_houjuu_pts', 'champion_avg_houjuu_pts'):
        out[k] = a[k] * (1.0 - w) + b[k] * w
    return out


def main():
    sc = json.load(open(os.path.join(B.CACHE, 'a1_scale_kyoku.json'), encoding='utf-8'))
    ptq = float(sc['scale_with_intercept'])
    kp = json.load(open(os.path.join(B.CACHE, 'grp_hanchan.json'), encoding='utf-8'))
    beta = LAM * float(kp['kappa_pt_per_1000']) / 1000.0 / ptq
    dev = torch.device('cuda')
    rt = B.Runtime(dev)
    grp = G.load()
    champ = B.S42GraphEngine(rt.graph, 's42_graph')
    chal = RouteAEngine(rt, TAU, beta, name='route_a_final',
                        stats_out=os.path.join(B.CACHE, 'engine_a_final_a_l030.json'))
    fin = AR.run_arena(chal, champ, 'final_a_l030', seeds=1000, seed_start=170000)
    fin.update({'route': 'A', 'tau': TAU, 'lam': LAM, 'beta': beta})
    B.dump_json(fin, os.path.join(B.CACHE, 'arena_final_a_l030.json'))
    if fin['pair_diff_pt'] > 0 and fin['pair_diff_p'] < 0.15:
        chal2 = RouteAEngine(rt, TAU, beta, name='route_a_final2',
                             stats_out=os.path.join(B.CACHE, 'engine_a_final2_a_l030.json'))
        ext = AR.run_arena(chal2, champ, 'final2_a_l030', seeds=1500, seed_start=180000)
        ext.update({'route': 'A', 'tau': TAU, 'lam': LAM, 'beta': beta})
        B.dump_json(ext, os.path.join(B.CACHE, 'arena_final2_a_l030.json'))
        both = pooled(fin, ext)
        both.update({'route': 'A', 'tau': TAU, 'lam': LAM, 'beta': beta, 'tag': 'pooled5000_a_l030'})
        B.dump_json(both, os.path.join(B.CACHE, 'arena_pooled5000_a_l030.json'))
    ws = json.load(open(os.path.join(B.CACHE, 'wait_sharp.json'), encoding='utf-8'))
    chal3 = EngineB(rt, grp, 0.25, K=32, ptq=ptq, sharp=1.0, name='engine_b_b3_a025',
                    stats_out=os.path.join(B.CACHE, 'engine_b_b3_a025_stats.json'))
    b3 = AR.run_arena(chal3, champ, 'b3_a025', seeds=200, seed_start=160000)
    b3.update({'route': 'B', 'alpha': 0.25, 'K': 32, 'ptq': ptq, 'sharp': 1.0})
    try:
        chal3.dump_stats()
        b3['engine_stats'] = json.load(open(chal3.stats_out, encoding='utf-8'))
    except Exception:
        pass
    B.dump_json(b3, os.path.join(B.CACHE, 'arena_b3_a025.json'))
    print('CHAIN_DONE', flush=True)


if __name__ == '__main__':
    main()
