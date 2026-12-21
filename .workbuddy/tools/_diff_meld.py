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
    res = []
    lastk = object()
    for p in pts:
        if len(p['hand']) < 2:
            continue
        if p['kyoku'] != lastk:
            pr.new_kyoku()
            lastk = p['kyoku']
        pr.set_state(p)
        rows, cw = pr.analyse()
        ku = pr.g._get_known_used_counter(p['my_pos'])
        rs = pr.g._last_discard_results or []
        top = rows[0] if rows else None
        bu = rs[0].get('base_ukeire') if rs else None
        nu = rs[0].get('new_ukeire') if rs else None
        res.append((len(res), p['junme'], sum(ku.values()),
                    top['pai'] if top else None, bu, nu,
                    rs[0].get('total_score') if rs else None))
    return res


g = sys.argv[1] if len(sys.argv) > 1 else 'mjai_20261021_09213_g02.mjson'
a = run('off', g)
b = run('on', g)
print('%-3s %5s | %-28s | %-28s' % ('#', 'junme', 'oppmeld=off(旧错误口径)', 'oppmeld=on(新)'))
print('%-3s %5s | %6s %5s %5s %8s | %6s %5s %5s %8s' % ('', '', 'known', 'base', 'new', 'score',
                                                       'known', 'base', 'new', 'score'))
for x, y in zip(a, b):
    print('%-3d %5d | %6d %5s %5s %8.2f | %6d %5s %5s %8.2f  %s'
          % (x[0], x[1], x[2], x[4], x[5], x[6] or 0,
             y[2], y[4], y[5], y[6] or 0,
             'CHANGED' if x[3] != y[3] else ''))
