import argparse
import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np
import torch

import h0_common as HC


def log(msg):
    sys.stderr.write('[h0_replay] %s\n' % msg)
    sys.stderr.flush()


def add_stats(dst, src):
    for k in list(src.keys()):
        dst[k] = dst.get(k, 0) + int(src[k])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bench', type=int, default=0)
    ap.add_argument('--jade', type=int, default=0)
    ap.add_argument('--throne', type=int, default=0)
    ap.add_argument('--ctrl', type=int, default=0)
    ap.add_argument('--seed', type=int, default=20261220)
    ap.add_argument('--leak', type=int, default=50)
    ap.add_argument('--ctrl-dir', default=os.path.join(HERE, 'ctrl_logs'))
    ap.add_argument('--out', default=os.path.join(HERE, 'cache'))
    ap.add_argument('--bench-out', default=os.path.join(HERE, 'bench.json'))
    args = ap.parse_args()
    HC.set_below_normal()
    os.makedirs(args.out, exist_ok=True)
    t_all = time.time()
    device = torch.device('cuda')
    graph = HC.build_graph(device)
    net = HC.load_grp()
    t_load = time.time()
    log('model load %.1fs' % (t_load - t_all))
    exclude = HC.load_exclude()
    n_jade = args.bench or args.jade
    n_throne = args.bench or args.throne
    n_ctrl = 0 if args.bench else args.ctrl
    jobs = []
    t_meta = time.time()
    tar_cache = {}
    for room, tar_path, n in (('jade', HC.TAR_JADE, n_jade), ('throne', HC.TAR_THRONE, n_throne)):
        if n <= 0:
            continue
        tf, mem = HC.list_tar(tar_path)
        tar_cache[room] = tf
        us, ms, pool_n = HC.select_members(mem, exclude, n, args.seed + (0 if room == 'jade' else 1))
        log('tar %s members=%d excluded_pool=%d selected=%d' % (room, len(mem), pool_n, len(us)))
        for u, m in zip(us, ms):
            jobs.append((room, u, m))
    if n_ctrl > 0:
        files = sorted(glob.glob(os.path.join(args.ctrl_dir, '*.json.gz')))
        log('ctrl logs=%d select=%d' % (len(files), min(len(files), n_ctrl)))
        rng = np.random.RandomState(args.seed + 2)
        idx = sorted(rng.choice(len(files), size=min(len(files), n_ctrl), replace=False).tolist())
        for i in idx:
            p = files[i]
            cid = os.path.basename(p)[:-len('.json.gz')]
            jobs.append(('s42_ctrl', cid, p))
    log('meta %.1fs jobs=%d' % (time.time() - t_meta, len(jobs)))
    games = []
    leak_results = []
    leak_budget = [args.leak]
    stats = {}
    tim = {'read': 0.0, 'proc': 0.0}
    errs = 0
    t0 = time.time()
    n_done = 0
    for room, key, ref in jobs:
        try:
            tr0 = time.time()
            if room == 's42_ctrl':
                evs = HC.read_gz_events(ref)
            else:
                evs = HC.read_tar_events(tar_cache[room], ref)
            ce = HC.canonicalize_events(evs) if hasattr(HC, 'canonicalize_events') else HC.C.canonicalize_events(evs)
            tim['read'] += time.time() - tr0
            tp0 = time.time()
            g = HC.process_game(ce, key, HC.ROOMS[room], graph, net,
                                leak_budget if leak_budget[0] > 0 else None)
            tim['proc'] += time.time() - tp0
            leak_results.extend(g.pop('leak', []))
            add_stats(stats.setdefault(room, {}), g['stats'])
            games.append(g)
        except BaseException as ex:
            errs += 1
            log('ERR %s %s %s' % (room, key, str(ex)[:120]))
        n_done += 1
        if args.bench and n_done % 10 == 0:
            log('bench progress %d/%d %.1fs' % (n_done, len(jobs), time.time() - t0))
    elapsed = time.time() - t0
    n_rows = sum(len(g['rows']) for g in games)
    per_room = {}
    for g in games:
        pr = per_room.setdefault(g['uuid'] if False else str(g['room']), {'games': 0, 'rows': 0})
        pr['games'] += 1
        pr['rows'] += len(g['rows'])
    summary = {'games': len(games), 'rows': n_rows, 'errors': errs, 'elapsed_s': round(elapsed, 1),
               'read_s': round(tim['read'], 1), 'proc_s': round(tim['proc'], 1),
               'load_s': round(t_load - t_all, 1),
               'games_per_s': round(len(games) / max(1e-9, elapsed), 3),
               'rows_per_s': round(n_rows / max(1e-9, elapsed), 1),
               'jobs': len(jobs), 'stats': stats,
               'leak_n': len(leak_results), 'leak_pass': sum(1 for r in leak_results if r.get('pass')),
               'leak': leak_results,
               'redline_start': open(os.path.join(HERE, 'redline_start.txt'), encoding='utf-8').read().split('\n')[:6]}
    if args.bench:
        json.dump(summary, open(args.bench_out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        log('BENCH games=%d rows=%d %.1fs %.3f g/s %.1f rows/s errs=%d leak=%d/%d' % (
            len(games), n_rows, elapsed, summary['games_per_s'], summary['rows_per_s'], errs,
            summary['leak_pass'], summary['leak_n']))
        return
    packed = HC.pack_rows(games)
    np.savez(os.path.join(args.out, 'rows.npz'), **packed, meta=json.dumps(summary, ensure_ascii=False))
    json.dump(summary, open(os.path.join(args.out, 'summary.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    log('DONE games=%d rows=%d %.1fs errs=%d leak=%d/%d' % (len(games), n_rows, elapsed, errs,
                                                           summary['leak_pass'], summary['leak_n']))


if __name__ == '__main__':
    main()
