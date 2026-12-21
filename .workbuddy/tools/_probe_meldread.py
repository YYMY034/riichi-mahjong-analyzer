import sys, os
sys.path.insert(0, '.')
import importlib
import offline_discard_probe as P

def run(mode, game):
    os.environ['PROBE_OPPMELD'] = mode
    os.environ['PROBE_MC'] = 'off'
    importlib.reload(P)
    P._init()
    pr = P._PROBE
    seat, pts = P.replay_game(P.MJAI_DIR / game)
    out = []
    lastk = object()
    for p in pts:
        if len(p['hand']) < 2: continue
        if p['kyoku'] != lastk:
            pr.new_kyoku(); lastk = p['kyoku']
        pr.set_state(p)
        pr.analyse()
        rs = pr.g._last_discard_results or []
        if not rs: continue
        r0 = rs[0]
        out.append((p['junme'], str(r0.get('tile')), r0.get('meld_read'),
                    r0.get('safety_score'), r0.get('danger_score'),
                    r0.get('total_score')))
    return out

g = sys.argv[1] if len(sys.argv) > 1 else 'mjai_20261021_09213_g02.mjson'
a = run('off', g); b = run('on', g)
print('%-5s | %-30s | %-30s' % ('junme', 'off: tile/meldread/safety/score', 'on: tile/meldread/safety/score'))
for x, y in zip(a, b):
    print('%-5d | %-4s mr=%-5s sf=%-4s sc=%-8.2f | %-4s mr=%-5s sf=%-4s sc=%-8.2f %s'
          % (x[0], x[1], x[2], x[3], x[5], y[1], y[2], y[3], y[5],
             'CHANGED' if x[1] != y[1] else ''))
