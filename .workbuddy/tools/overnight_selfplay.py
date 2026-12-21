# -*- coding: utf-8 -*-
"""金间vs玉间 A/B 点差过夜连跑（selfplay_ab 成熟路径，纯黑盒）。
每轮 26 分钟 x 4 进程；跑至 --until。seed 逐轮 +1000。"""
import argparse, datetime, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
LOGS = os.path.join(ROOT, 'logs')
PY = r"C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--until', default='2026-11-01 08:30')
    ap.add_argument('--seed0', type=int, default=71000)
    a = ap.parse_args()
    until = datetime.datetime.strptime(a.until, '%Y-%m-%d %H:%M')
    lock = os.path.join(LOGS, 'selfplay_ab.lock')
    seed, rnd = a.seed0, 0
    trend = os.path.join(LOGS, 'selfplay_trend.md')
    with open(trend, 'a', encoding='utf-8') as f:
        f.write('\n---- selfplay 点差过夜连跑 %s 起，至 %s ----\n' % (time.strftime('%m-%d %H:%M'), a.until))
    while datetime.datetime.now() < until:
        rnd += 1
        with open(lock, 'w') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S') + ' selfplay overnight r%d\n' % rnd)
        t0 = time.time()
        try:
            p = subprocess.run([PY, '-u', 'selfplay_ab.py', '--minutes', '26', '--procs', '4', '--seed0', str(seed)],
                               cwd=HERE, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=3600)
            out, rc = p.stdout or '', p.returncode
        except subprocess.TimeoutExpired as e:
            out, rc = 'TIMEOUT ' + (e.stdout or ''), -9
        with open(os.path.join(LOGS, 'selfplay_overnight.log'), 'a', encoding='utf-8') as f:
            f.write('\n===== r%d seed0=%d rc=%s %.0fs =====\n%s\n' % (rnd, seed, rc, time.time() - t0, out[-1200:]))
        seed += 1000
    with open(trend, 'a', encoding='utf-8') as f:
        f.write('---- selfplay 点差过夜连跑结束 %s，%d 轮 ----\n' % (time.strftime('%m-%d %H:%M'), rnd))
    with open(lock, 'w') as f:
        f.write('selfplay overnight finished ' + time.strftime('%Y-%m-%d %H:%M:%S'))
    print('selfplay overnight done rnds=%d' % rnd)

if __name__ == '__main__':
    main()
