import glob
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.abspath(os.path.join(HERE, '..'))
T = os.path.join(HERE, 'tmp_gen_par')


def main():
    seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    procs = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    rayon = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    env = dict(os.environ)
    if rayon > 0:
        env['RAYON_NUM_THREADS'] = str(rayon)
    learner = os.path.join(MORTAL, 'checkpoints', 'east4_rl_overnight', 'latest.pth')
    shutil.rmtree(T, ignore_errors=True)
    os.makedirs(T)
    base = seeds // procs
    off = 0
    ps = []
    t0 = time.time()
    for w in range(procs):
        cnt = base + (seeds - base * procs if w == procs - 1 else 0)
        out = os.path.join(T, 'w%d' % w)
        tasks = [{'name': 'self', 'learner': learner, 'champion': learner,
                  'seed_start': 77000 + off, 'seed_key': 23063, 'seeds': cnt,
                  'eps': 0.005, 'temp': 0.05, 'out': out}]
        tf = os.path.join(T, 't%d.json' % w)
        json.dump(tasks, open(tf, 'w'))
        cmd = [sys.executable, '-I', os.path.join(MORTAL, 'gen_worker.py'),
               '--tasks', tf, '--length', '4', '--torch-threads', '1']
        ps.append((w, subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, text=True, env=env)))
        off += cnt
    for w, p in ps:
        o, e = p.communicate()
        print('w%d rc=%s %s %s' % (w, p.returncode, o.strip()[:160], e.strip()[-120:]))
    dt = time.time() - t0
    n = len(glob.glob(os.path.join(T, 'w*', '*.json.gz')))
    print('seeds=%d procs=%d games=%d wall=%.1fs %.2f games/s' % (
        seeds, procs, n, dt, n / max(1e-6, dt)))


if __name__ == '__main__':
    main()
