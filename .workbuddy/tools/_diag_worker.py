# -*- coding: utf-8 -*-
import os, sys, json, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import bb_sim2 as S
    import bb_selfplay as SP
    mod = S.load_mod(); SP.set_mod(mod)
    bb = S.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
    from passer_brain import PasserBrain
    SEATS = SP.SEATS
    seats = {s: SP.AlgoBrain(bb, 'P%d'%(SP.SEATS.index(s)+1), melds=True) for s in SEATS if s==SEATS[0]}
    for s in SEATS:
        if s != SEATS[0]: seats[s] = PasserBrain('R%d'%(SP.SEATS.index(s)+1))
    r = SP.simulate_game(70000*1000, dict(seats), dealer='east', round_wind=1)
    with open(os.path.join(os.path.dirname(HERE),'logs','_diag_worker_out.json'),'w') as f:
        json.dump({'ok': True, 'result': r['result'], 'delta': {s: r['seats'][s]['delta'] for s in SEATS}}, f, ensure_ascii=False)
    print('diag worker OK', r['result'])
except Exception as e:
    with open(os.path.join(os.path.dirname(HERE),'logs','_diag_worker_out.json'),'w') as f:
        f.write(traceback.format_exc())
    print('diag worker FAIL', e)
