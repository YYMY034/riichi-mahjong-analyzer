# -*- coding: utf-8 -*-
"""金间vs玉间 A/B 过夜连跑：每轮 26 分钟 × 4 进程，跑到 --until 为止。

★纯黑盒仿真★：只调 selfplay_ab.py（bb_sim2/bb_selfplay 进程内仿真），
不碰真实对局文件、不启动雀魂、不联网、不改主程序。
每轮开始刷新 logs/selfplay_ab.lock（持有期间，定时任务的轮次会自动跳过）。
"""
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
    ap.add_argument('--seed0', type=int, default=22000)
    args = ap.parse_args()
    until = datetime.datetime.strptime(args.until, '%Y-%m-%d %H:%M')
    lock = os.path.join(LOGS, 'selfplay_ab.lock')
    trend = os.path.join(LOGS, 'selfplay_trend.md')
    seed = args.seed0
    rnd = 0
    with open(trend, 'a', encoding='utf-8') as f:
        f.write('\n---- 过夜连跑启动 %s，跑至 %s（纯黑盒仿真）----\n'
                % (time.strftime('%m-%d %H:%M'), args.until))
    while datetime.datetime.now() < until:
        rnd += 1
        with open(lock, 'w') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S')
                    + ' overnight round %d\n' % rnd)
        t0 = time.time()
        try:
            p = subprocess.run(
                [PY, '-u', 'selfplay_ab.py', '--minutes', '26',
                 '--procs', '4', '--seed0', str(seed)],
                cwd=HERE, capture_output=True, text=True,
                encoding='utf-8', errors='replace', timeout=3000)
            out = p.stdout or ''
            rc = p.returncode
        except subprocess.TimeoutExpired as e:
            out = 'TIMEOUT: %s' % (e.stdout or '')
            rc = -9
        with open(os.path.join(LOGS, 'selfplay_overnight.log'), 'a',
                  encoding='utf-8') as f:
            f.write('\n===== round %d seed0=%d %s rc=%s %.0fs =====\n%s\n'
                    % (rnd, seed, time.strftime('%H:%M'), rc,
                       time.time() - t0, out[-1200:]))
        seed += 1000
    with open(trend, 'a', encoding='utf-8') as f:
        f.write('---- 过夜连跑结束 %s，共 %d 轮 ----\n'
                % (time.strftime('%m-%d %H:%M'), rnd))
    with open(lock, 'w') as f:
        f.write('overnight finished ' + time.strftime('%Y-%m-%d %H:%M:%S'))
    print('overnight done, rounds=%d' % rnd)


if __name__ == '__main__':
    main()
