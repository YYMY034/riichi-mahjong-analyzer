# -*- coding: utf-8 -*-
"""r58.73 危险度校准：把「每次出牌的危险度」(分母) 与「放铳事件」(分子) 对齐。

★ 不需要额外埋点 ★
  分母：日志里每条 `[DECIDE] [FINAL] 最终出牌 X｜危险 N` 就是一次出牌，
        它自带当时引擎给的 N。直方图即"各危险档出牌了多少次"。
  分子：`[HOUJU] winner=.. loser=.. tile=X danger=N`（r58.73 埋点）。
        danger 取的是**打出那一刻**的评分值，与分母同源。

用法：
    python .workbuddy/tools/_houju_calib.py
    python .workbuddy/tools/_houju_calib.py --days 3
"""
import glob, io, os, re, sys, collections, time

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGDIR = os.path.join(ROOT, 'logs')

FINAL = re.compile(r'\[FINAL\] 最终出牌 (\S+?)｜危险 (\d+)')
HOUJU = re.compile(r'\[HOUJU\]\s+winner=(\S+)\s+loser=(\S+)\s+tile=(\S+)\s+danger=(\S+)')

def main():
    days = None
    if '--days' in sys.argv:
        i = sys.argv.index('--days')
        if i + 1 < len(sys.argv):
            days = int(sys.argv[i + 1])
    paths = sorted(glob.glob(os.path.join(LOGDIR, 'auto_debug_*.log')))
    if days:
        cutoff = time.time() - days * 86400
        paths = [p for p in paths if os.path.getmtime(p) >= cutoff]

    disc = collections.Counter()     # 分母：危险度 -> 出牌次数
    houju = []                        # 分子
    for p in paths:
        try:
            with io.open(p, encoding='utf-8', errors='replace') as f:
                for line in f:
                    if '[FINAL]' in line:
                        m = FINAL.search(line)
                        if m:
                            disc[int(m.group(2))] += 1
                    elif '[HOUJU]' in line:
                        m = HOUJU.search(line)
                        if m:
                            d = m.group(4)
                            try: d = int(d)
                            except Exception: d = None
                            houju.append((d, m.group(1), m.group(2), m.group(3)))
        except Exception as e:
            print(f'  [warn] {p}: {e}')

    total_d = sum(disc.values())
    print(f'扫描 {len(paths)} 个日志')
    print(f'出牌记录（分母）{total_d} 次')
    print(f'放铳记录（分子）{len(houju)} 次\n')

    if total_d == 0:
        print('没有出牌记录，无法统计。')
        return

    print('各危险档出牌次数（分母）：')
    for d in sorted(disc):
        bar = '#' * min(60, max(1, disc[d] * 60 // max(disc.values())))
        print(f'  危{d:>2}: {disc[d]:>5}  {bar}')
    print()

    if not houju:
        print('★ 还没有放铳样本（r58.73 之后未发生"我被荣和"）。')
        print('  分母已就绪，等跑几局即可算出放铳率。')
        return

    bands = [(0, 3, '0~3  安全'), (4, 6, '4~6  中间'), (7, 10, '7~10 危险')]
    print('危险度分档 → 实际放铳率：')
    print('-' * 60)
    print(f'{"档位":<12}{"出牌":>8}{"放铳":>8}{"放铳率":>10}')
    for lo, hi, name in bands:
        dn = sum(v for k, v in disc.items() if lo <= k <= hi)
        hn = sum(1 for d, *_ in houju if d is not None and lo <= d <= hi)
        rate = (100.0 * hn / dn) if dn else 0.0
        print(f'{name:<12}{dn:>8}{hn:>8}{rate:>9.1f}%')
    print('-' * 60)
    print('判读：三档放铳率应显著递增。若接近相等 ⇒ 危险度无区分力，')
    print('      此时调守门阈值等于随机，必须先修危险度本身。')

if __name__ == '__main__':
    main()
