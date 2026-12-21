import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np

import base as B
from scoring import KyokuInfo


def check_game(path):
    evs = B.read_lines(path)
    evs = B.IO.C.canonicalize_events(evs)
    states = [B.PlayerState(p) for p in range(4)]
    info = KyokuInfo()
    rows = []
    pend = None
    for i, ev in enumerate(evs):
        t = ev.get('type')
        if t == 'hora':
            a = int(ev['actor'])
            tg = int(ev['target'])
            uras = [B.base_of(B.TID[u]) for u in (ev.get('ura_markers') or []) if u in B.TID]
            saved = (info.honba, info.kyotaku)
            kt = info.kyotaku
            if pend is not None:
                info.honba = 0
                kt = 0
            tg0 = int(ev['target'])
            if tg0 != a and info.riichi_decl[tg0] and info.decl_idx[tg0] == info.last_dahai_idx \
                    and info.riichi_acc[tg0]:
                kt -= 1
                info.scores[tg0] += 1000
            info.kyotaku = kt
            try:
                pt = info.score_hora(states[a], a, tg, ev.get('pai'), uras)
            except BaseException as ex:
                pt = {'err': repr(ex)}
            info.honba, info.kyotaku = saved
            if tg0 != a and info.riichi_decl[tg0] and info.decl_idx[tg0] == info.last_dahai_idx \
                    and info.riichi_acc[tg0]:
                info.scores[tg0] -= 1000
            mine = [0, 0, 0, 0] if pend is None else list(pend[1])
            if pt is not None and 'deltas' in pt:
                mine = [x + y for x, y in zip(mine, pt['deltas'])]
            else:
                mine = None
            _st = states[a]
            meta = {'tsumo': tg == a, 'open': bool(_st.chis or _st.pons or _st.minkans),
                    'kan': bool(_st.minkans or _st.ankans),
                    'fu': (pt or {}).get('fu') if isinstance(pt, dict) else None,
                    'names': (pt or {}).get('names') if isinstance(pt, dict) else None,
                    'fd': (pt or {}).get('fu_detail') if isinstance(pt, dict) else None,
                    'hand': [B.TILES[j] for j in range(34) for _ in range(int(_st.tehai[j]))],
                    'melds': {'chi': [B.TILES[int(x)] for x in _st.chis], 'pon': [B.TILES[int(x)] for x in _st.pons],
                              'mkan': [B.TILES[int(x)] for x in _st.minkans], 'akan': [B.TILES[int(x)] for x in _st.ankans]},
                    'pai': ev.get('pai'), 'err': (pt or {}).get('err') if isinstance(pt, dict) else None}
            pend = (ev, mine, bool(info.riichi_acc[a]), info.honba, 1 if pend is None else pend[4] + 1, meta)
            info.kyotaku = 0
        js = json.dumps(ev, ensure_ascii=False)
        for st in states:
            st.update(js)
        info.update(ev, i)
        if t != 'hora' and pend is not None:
            rows.append(pend)
            pend = None
    if pend is not None:
        rows.append(pend)
    return rows


def main():
    files = sorted(glob.glob(os.path.join(B.ROOT, 'logs', 'paipu', 'mjai', '*.mjson')))
    files = files[:600]
    n = 0
    exact = 0
    ura_gap = 0
    non_ri_exact = [0, 0]
    multi = [0]
    bad = []
    t0 = time.time()
    for p in files:
        for ev, mine, ri, hb, grp in check_game(p):
            if grp > 1:
                multi[0] += 1
                continue
            n += 1
            log = [int(x) for x in ev.get('deltas') or []]
            if mine is None:
                bad.append((p, ev, None, ri, None, hb))
                continue
            if mine == log:
                exact += 1
                if not ri:
                    non_ri_exact[0] += 1
                continue
            if not ri:
                non_ri_exact[1] += 1
                bad.append((p, ev, {'deltas': mine}, ri, None, hb))
                continue
            a = int(ev['actor'])
            ok_dir = mine[a] <= log[a] and all(mine[q] >= log[q] for q in range(4) if q != a)
            if ok_dir:
                ura_gap += 1
                continue
            bad.append((p, ev, {'deltas': mine}, ri, None, hb))
    res = {'files': len(files), 'hora': n, 'exact': exact, 'ura_possible': ura_gap,
           'non_riichi_exact': non_ri_exact[0], 'non_riichi_mismatch': non_ri_exact[1],
           'multi_ron_skipped': multi[0], 'mismatch': len(bad), 'sec': round(time.time() - t0, 1)}
    print(json.dumps(res, ensure_ascii=False), flush=True)
    for b in bad[:40]:
        ev = b[1]
        pt = b[2]
        print('  BAD', os.path.basename(b[0])[:22], 'a', ev.get('actor'), 't', ev.get('target'),
              ev.get('pai'), 'log', ev.get('deltas'), 'ri', b[3], 'kt', b[4], 'hb', b[5],
              'mine', pt)
    B.dump_json(res, os.path.join(B.CACHE, 'scoring_check.json'))


if __name__ == '__main__':
    main()
