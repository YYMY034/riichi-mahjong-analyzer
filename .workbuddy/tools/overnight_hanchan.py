# -*- coding: utf-8 -*-
"""半庄 A/B 过夜连跑：每轮 30 分钟 x 4 进程，跑到 --until。纯黑盒仿真。"""
import argparse
import datetime
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
LOGS = os.path.join(ROOT, 'logs')
PY = r"C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--until', default='2026-10-31 08:30')
    ap.add_argument('--seed0', type=int, default=61000)
    args = ap.parse_args()
    until = datetime.datetime.strptime(args.until, '%Y-%m-%d %H:%M')
    lock = os.path.join(LOGS, 'hanchan_ab.lock')
    seed = args.seed0
    rnd = 0
    with open(os.path.join(LOGS, 'hanchan_ab_trend.md'), 'a', encoding='utf-8') as f:
        f.write('\n---- 半庄过夜连跑启动 %s，跑至 %s（纯黑盒）----\n' % (time.strftime('%m-%d %H:%M'), args.until))
    while datetime.datetime.now() < until:
        rnd += 1
        with open(lock, 'w') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S') + ' hanchan overnight round %d\n' % rnd)
        t0 = time.time()
        try:
            p = subprocess.run([PY, '-u', 'hanchan_ab.py', '--minutes', '30', '--procs', '4', '--seed0', str(seed)],
                               cwd=HERE, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=3600)
            out = p.stdout or ''
            rc = p.returncode
        except subprocess.TimeoutExpired as e:
            out = 'TIMEOUT: %s' % (e.stdout or '')
            rc = -9
        with open(os.path.join(LOGS, 'hanchan_overnight.log'), 'a', encoding='utf-8') as f:
            f.write('\n===== round %d seed0=%d %s rc=%s %.0fs =====\n%s\n' % (rnd, seed, time.strftime('%H:%M'), rc, time.time() - t0, out[-1500:]))
        seed += 1000
    with open(os.path.join(LOGS, 'hanchan_ab_trend.md'), 'a', encoding='utf-8') as f:
        f.write('---- 半庄过夜连跑结束 %s，共 %d 轮 ----\n' % (time.strftime('%m-%d %H:%M'), rnd))
    with open(lock, 'w') as f:
        f.write('hanchan overnight finished ' + time.strftime('%Y-%m-%d %H:%M:%S'))
    print('hanchan overnight done, rounds=%d' % rnd)


if __name__ == '__main__':
    main()
