import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import base as B
from scoring import KyokuInfo, hand_points, DORA_NEXT


def main():
    pat, wa, wp = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    p = [x for x in glob.glob(os.path.join(B.ROOT, 'logs', 'paipu', 'mjai', pat + '*.mjson'))][0]
    evs = B.IO.C.canonicalize_events(B.read_lines(p))
    states = [B.PlayerState(q) for q in range(4)]
    info = KyokuInfo()
    seg = []
    for i, ev in enumerate(evs):
        t = ev.get('type')
        if t == 'hora' and int(ev['actor']) == wa and ev.get('pai') == wp:
            st = states[wa]
            print('idx', i, 'log', ev)
            print('tehai', [B.TILES[q] for q in range(34) for _ in range(int(st.tehai[q]))], 'akas', list(st.akas_in_hand))
            print('chis', [B.TILES[int(x)] for x in st.chis], 'pons', [B.TILES[int(x)] for x in st.pons],
                  'mk', [B.TILES[int(x)] for x in st.minkans], 'ak', [B.TILES[int(x)] for x in st.ankans])
            print('doras', [B.TILES[d] for d in info.doras], 'tiles_left', info.tiles_left, 'honba', info.honba,
                  'kyotaku', info.kyotaku, 'oya', info.oya, 'bakaze', info.bakaze, 'kyoku', info.kyoku)
            print('flags', info.win_flags(wa, int(ev['target']) != wa), 'meld_red', info.meld_red)
            print('kyoku events:')
            for e in seg:
                print('   ', {k: v for k, v in e.items() if k != 'tehais'})
            is_ron = int(ev['target']) != wa
            win = B.base_of(B.TID[wp])
            tehai = [int(x) for x in st.tehai]
            if not is_ron:
                tehai[win] -= 1
            dora = 0
            act = list(tehai)
            for k in st.minkans:
                act[int(k)] += 4
            for k in st.ankans:
                act[int(k)] += 4
            for q in st.pons:
                act[int(q)] += 3
            for c in st.chis:
                for v in (int(c), int(c) + 1, int(c) + 2):
                    act[v] += 1
            for ind in info.doras:
                print('ind', B.TILES[ind], '->', B.TILES[DORA_NEXT[ind]], 'count', act[DORA_NEXT[ind]])
            pt = info.score_hora(st, wa, int(ev['target']), wp, [])
            print('mine', pt)
            break
        if t == 'start_kyoku':
            seg = []
        seg.append(ev)
        js = json.dumps(ev, ensure_ascii=False)
        for st in states:
            st.update(js)
        info.update(ev, i)


if __name__ == '__main__':
    main()
