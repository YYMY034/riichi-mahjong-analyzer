# -*- coding: utf-8 -*-
"""统计 r58.96（活听不弃）在黑盒对局里的触发频率。

用法：ZSMJ_NO_LOCK=1 python -X utf8 .workbuddy/tools/count_r5896_trigger.py 局数 seed0
"""
import collections
import io
import os
import sys
import threading

os.environ.setdefault('ZSMJ_NO_LOCK', '1')
os.environ.pop('ZSMJ_NN_POLICY', None)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bb_sim2 as S                                # noqa: E402
import bb_selfplay as SP                           # noqa: E402
from passer_brain import PasserBrain               # noqa: E402

mod = S.load_mod(None)
SP.set_mod(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
bb = S.BlackBox(mod, GUI)
SEATS = SP.SEATS
CNT = collections.Counter()
SAMPLES = []


def _hook(m, tag='AUTO'):
    s = str(m)
    if '[FINAL]' in s:
        CNT['final'] += 1
    if s.startswith('活听不弃：'):
        CNT['live_keep'] += 1
        if len(SAMPLES) < 12:
            SAMPLES.append(s)


mod.auto_diag = _hook

N = int(sys.argv[1]) if len(sys.argv) > 1 else 24
SEED0 = int(sys.argv[2]) if len(sys.argv) > 2 else 996000


def work():
    for gi in range(N):
        seed = SEED0 + gi
        seat = SEATS[seed % 4]
        brains = {}
        for s in SEATS:
            if s == seat:
                brains[s] = SP.AlgoBrain(bb, 'P%d' % (SEATS.index(s) + 1),
                                         model=None, melds=True)
            else:
                brains[s] = PasserBrain('路人%d' % (SEATS.index(s) + 1))
        try:
            SP.simulate_game(seed * 1000, dict(brains),
                             dealer=SEATS[seed % 4], round_wind=1)
        except Exception as e:
            CNT['err'] += 1


th = threading.Thread(target=work, daemon=True)
th.start()
bb.app.root.after(200, lambda: None)


def _watch():
    if th.is_alive():
        bb.app.root.after(150, _watch)
    else:
        bb.app.root.quit()


bb.app.root.after(150, _watch)
bb.app.root.mainloop()
print('局数 %d  出牌决策 %d  活听不弃触发 %d  (%.2f%%)' % (
    N, CNT['final'], CNT['live_keep'],
    100.0 * CNT['live_keep'] / max(1, CNT['final'])))
for s in SAMPLES:
    print('  ' + s)
