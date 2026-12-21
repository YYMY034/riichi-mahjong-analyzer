# -*- coding: utf-8 -*-
r"""bb_versus.py —— 版本对决：当前主程序 vs 历史快照（1v3 配对口径）

为什么不是 bb_arena --src-b
---------------------------
2v2 镜像赛制要求 A/B 两臂**同桌对打** ⇒ 一个进程里要同时活两个版本
的 Tk root。实测（r57.75）：第二个 root 的 `update()` 泵替代不了
mainloop —— 跨线程 Tcl 调用直接抛
    RuntimeError: main thread is not in main loop
（_tkinter 只在 mainloop 里置 dispatching 标志）。此路不通，已实测。

所以版本对比改走 **bb_sim2 的原生 1v3 配对设计**：
  · A 臂：seed=s，我方=版本A，三家=牌效对手（同 seed 确定性）
  · B 臂：seed=s，我方=版本B，三家=同一副牌山 + 同一套牌效对手
  · Δ(seed) = delta_A − delta_B，对 seeds 做 t 检验
  · 对手行为只依赖牌山与自身手牌（牌效启发式，不含随机），
    两臂对手**完全一致** ⇒ 差异只能归因于版本
  · 对手**听牌必立直**（bb_sim2 v2 口径）⇒ 现物护栏这类防守改动
    在这里会被高频触发 —— 这正是 2v2 全算法桌给不了的

注意：两个臂**不同进程、不同模块**，各用各文件的内置默认常量。
`--knob K=V` 可以给 B 臂覆写模块常量（如 GENBUTSU_GUARD=False）。

统计口径
--------
  · Δ = 每局净得点差（含立直棒/流局听牌料），配对差，单样本 t
  · 先报 A/A 自检（--src-b 指向当前主程序时 Δ 必须**精确全 0**，
    这是双模块管线的确定性证明）
  · MDE 80% 功效 = (t975 + 0.84) × SE，不达目标效应就明说测不出

用法
----
  # 版本对比：当前 vs r5762 快照，24 seeds
  <python314> bb_versus.py --seeds 24 --jobs 6 \
      --src-b "..\snapshots\2026-10-29_1540_r5762_和牌率与收支真相\日麻记牌器增强版.py" \
      --name-vs r5762 --json _versus_r5762.json

  # 护栏开关 A/B（同一文件，B 臂关护栏）
  <python314> bb_versus.py --seeds 24 --jobs 6 \
      --knob GENBUTSU_GUARD=False --name-vs 关现物护栏 --json _versus_guard.json

  # A/A 自检（B 臂 = 同一文件，Δ 必须精确 0）
  <python314> bb_versus.py --seeds 4 --jobs 4 --json _versus_AA.json
"""
import argparse
import importlib.util
import json
import math
import os
import sys
import threading
import time
import traceback
from multiprocessing import Pool

sys.stdout.reconfigure(encoding='utf-8')
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

ROOT = os.path.dirname(os.path.dirname(_HERE))
CUR = os.path.join(ROOT, '日麻记牌器增强版.py')

# t 分布双侧 0.975 分位（与 bb_arena 同表）
_T975 = [(1, 12.706), (2, 4.303), (3, 3.182), (4, 2.776), (5, 2.571),
         (6, 2.447), (8, 2.306), (10, 2.228), (12, 2.179), (15, 2.131),
         (20, 2.086), (25, 2.060), (30, 2.042), (40, 2.021), (60, 2.000),
         (120, 1.980), (10 ** 9, 1.960)]


def t975(df):
    if df < 1:
        return 12.706
    for i, (d, t) in enumerate(_T975):
        if df <= d:
            if i == 0:
                return t
            d0, t0 = _T975[i - 1]
            return t0 + (t - t0) * (d0 - df) / float(d0 - d)
    return 1.960


def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def sd(xs):
    n = len(xs)
    if n < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))


def parse_kv(spec):
    out = {}
    for part in (spec or '').split(','):
        part = part.strip()
        if not part:
            continue
        k, _, v = part.partition('=')
        v = v.strip()
        if v.lower() in ('true', '1', 'on'):
            val = True
        elif v.lower() in ('false', '0', 'off'):
            val = False
        else:
            try:
                val = int(v)
            except ValueError:
                try:
                    val = float(v)
                except ValueError:
                    val = v
        out[k.strip()] = val
    return out


# ══════════════════════════════════════════════════════════════
# worker：module 每进程只加载一次；★BlackBox 每局新开★
# ══════════════════════════════════════════════════════════════
_VINIT = {'src': None, 'mod': None, 'knobs': None}


def _ensure_v(src, knobs):
    """加载 src 指向的主程序版本；每进程对同一 (src, knobs) 只加载一次。

    ★r57.75 关键教训（隔离探针 _probe_aa_nondet.py 实证）★
    BlackBox/app 实例**跨局状态残留**：同一个 bb 打完一局再打下一局，
    同 seed 的结果会变（seed=9001：新 bb Δ=+13000，复用 bb Δ=−2600）。
    而 module 级没有残留（打完一局后新开 bb，结果与全新进程一致）。
    ⇒ module 可以缓存复用，BlackBox 必须**每局新开**，否则 A/A 都过不了。
    （bb_arena 的 2v2 是全 seed 复用一个 bb —— 它的历史数字都带着这层
    污染，只是同进程两臂共享同一条污染路径，A/A 测不出来。第 10 次
    「测具失效同族」。）
    """
    import bb_sim2 as S
    if _VINIT['src'] != src or _VINIT.get('knobs') != knobs:
        mod = S.load_mod(src)          # ★r57.75：load_mod 已支持任意路径★
        if knobs:
            for k, v in knobs.items():
                if hasattr(mod, k):
                    setattr(mod, k, v)
                else:
                    # 大声报：这个版本没有这个常量 ⇒ knob 无效
                    print('!! 快照 %s 没有常量 %s（knob 未生效）'
                          % (os.path.basename(src), k), flush=True)
        _VINIT.update(src=src, mod=mod, knobs=knobs)
    bb = S.BlackBox(_VINIT['mod'], _VINIT['mod'].CompleteMahjongRecordEnhancedGUI)
    return bb, _VINIT['mod'], S


def run_one(job):
    """worker 入口：跑一局 1v3，返回我方指标。

    主线程 mainloop + 后台线程干活（bb_arena 验证过的同款管线，
    决策线程约束：BlackBox.decide 必须在非主线程调用）。
    ★bb 每局新开（见 _ensure_v docstring），打完即 close。
    """
    seed, arm, src, knobs = job
    bb, mod, S = _ensure_v(src, knobs)
    box, err = {}, {}

    def work():
        try:
            r = S.simulate_one(seed, 'bb', bb, mod)
            box['v'] = {
                'seed': seed, 'arm': arm, 'delta': r['our_delta'],
                'win': bool(r['our_win']), 'han': r['our_han'],
                'riichi': bool(r['our_riichi']),
                'dealin': bool(r['our_dealin']),
                'dealin_pts': r['dealin_pts'],
                'tenpai': bool(r['tenpai_reached']),
                'tenpai_turn': r['our_tenpai_turn'],
                'melds': r['our_melds'], 'draw': r['result'] == 'draw',
                'exc': r['exc'], 'result': r['result'],
            }
        except BaseException:
            err['tb'] = traceback.format_exc()
        finally:
            try:
                bb.app.root.after(0, bb.app.root.quit)
            except Exception:
                pass

    th = threading.Thread(target=work, daemon=True)
    th.start()
    bb.app.root.mainloop()
    th.join(timeout=300)
    bb.close()
    if 'tb' in err:
        raise RuntimeError('seed=%d src=%s 失败：\n%s'
                           % (seed, os.path.basename(src), err['tb']))
    if 'v' not in box:
        raise RuntimeError('seed=%d 超时未返回' % seed)
    return box['v']


# ══════════════════════════════════════════════════════════════
# 汇总
# ══════════════════════════════════════════════════════════════
def arm_summary(rows):
    n = len(rows) or 1
    wins = [r for r in rows if r['win']]
    deal = [r for r in rows if r['dealin']]
    ten = [r for r in rows if r['tenpai']]
    return {
        'n': len(rows),
        'ev': mean([r['delta'] for r in rows]),
        'win_rate': len(wins) / n,
        'avg_han': mean([r['han'] for r in wins]) if wins else 0.0,
        'riichi_rate': sum(1 for r in rows if r['riichi']) / n,
        'dealin_rate': len(deal) / n,
        'avg_dealin_pts': mean([r['dealin_pts'] for r in deal]) if deal else 0.0,
        'tenpai_rate': len(ten) / n,
        'avg_tenpai_turn': mean([r['tenpai_turn'] for r in ten
                                 if r['tenpai_turn'] is not None]) if ten else 0.0,
        'draw_rate': sum(1 for r in rows if r['draw']) / n,
        'exc_rate': sum(1 for r in rows if r['exc']) / n,
    }


def paired_report(rows_a, rows_b, label_a, label_b):
    da = {r['seed']: r for r in rows_a}
    db = {r['seed']: r for r in rows_b}
    seeds = sorted(set(da) & set(db))
    deltas = [da[s]['delta'] - db[s]['delta'] for s in seeds]
    n = len(deltas)
    m = mean(deltas)
    s = sd(deltas)
    se = s / math.sqrt(n) if n and s else 0.0
    tc = t975(n - 1) if n > 1 else 12.706
    lo, hi = m - tc * se, m + tc * se
    t = m / se if se else 0.0
    mde80 = (tc + 0.84) * se
    sa, sb = arm_summary(rows_a), arm_summary(rows_b)
    out = {'n': n, 'd_mean': m, 'd_sd': s, 'se': se, 't': t,
           'ci95': [lo, hi], 'mde80': mde80, 'seeds': seeds,
           'deltas': deltas, 'arm_a': sa, 'arm_b': sb}
    return out


def print_summary(p, label_a, label_b, aa_check=False):
    sa, sb = p['arm_a'], p['arm_b']
    print('')
    print('=' * 76)
    print(' 配对汇总：%s vs %s（%d seeds 配对）'
          % (label_a, label_b, p['n']))
    print('=' * 76)
    print('%-10s %8s %8s %8s %8s %9s %8s %8s'
          % ('臂', 'EV点/局', '和了%', '平均番', '立直%', '放铳%', '听牌%', '异常%'))
    for nm, s in ((label_a, sa), (label_b, sb)):
        print('%-10s %+8.0f %7.1f%% %8.2f %7.1f%% %8.1f%% %7.1f%% %7.1f%%'
              % (nm, s['ev'], s['win_rate'] * 100, s['avg_han'],
                 s['riichi_rate'] * 100, s['dealin_rate'] * 100,
                 s['tenpai_rate'] * 100, s['exc_rate'] * 100))
    print('-' * 76)
    print('ΔEV（%s − %s）= %+.0f 点/局   95%%CI [%+.0f, %+.0f]   t = %.2f   σ = %.0f'
          % (label_a, label_b, p['d_mean'], p['ci95'][0], p['ci95'][1],
             p['t'], p['d_sd']))
    print('MDE（80%% 功效）= %.0f 点/局' % p['mde80'])
    if aa_check:
        exact = all(d == 0 for d in p['deltas'])
        print('★A/A 自检★ ' + (
            '通过：Δ 全部精确为 0 —— 同代码同 seed 必须逐点一致，管线确定性 OK'
            if exact else
            '!! 失败：Δ 非零 %s —— 同代码跑出了不同对局，管线有非确定性，'
            '所有 A/B 结论作废' % p['deltas'][:5]))
    elif p['arm_a']['exc_rate'] > 0.1 or p['arm_b']['exc_rate'] > 0.1:
        print('★判定★ 作废 —— 异常率过高')
    elif abs(p['t']) < 2.0:
        print('★判定★ 无显著差异（|t| < 2）—— '
              '能分辨的最小效应是 %.0f 点/局' % p['mde80'])
    elif p['ci95'][0] > 0:
        print('★判定★ ★%s 显著更强★（%+.0f 点/局）' % (label_a, p['d_mean']))
    else:
        print('★判定★ %s 显著更强（%s %+.0f 点/局）—— 当前版本更弱，要查'
              % (label_b, label_b, -p['d_mean']))
    print('=' * 76)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', type=int, default=24)
    ap.add_argument('--seed0', type=int, default=9000)
    ap.add_argument('--jobs', type=int, default=6)
    ap.add_argument('--src-b', dest='src_b', default=CUR,
                    help='B 臂快照 .py（默认=当前主程序 ⇒ A/A 自检）')
    ap.add_argument('--src-a', dest='src_a', default=CUR,
                    help='A 臂源文件（默认=当前主程序）')
    ap.add_argument('--knob', default='',
                    help='B 臂模块常量覆写，K=V,K=V（如 GENBUTSU_GUARD=False）')
    ap.add_argument('--knob-a', default='',
                    help='A 臂模块常量覆写（一般不用）')
    ap.add_argument('--name-vs', default='快照B')
    ap.add_argument('--json', default='_versus.json')
    args = ap.parse_args()

    src_a = os.path.abspath(args.src_a)
    src_b = os.path.abspath(args.src_b)
    knobs_b = parse_kv(args.knob)
    knobs_a = parse_kv(args.knob_a)
    aa_check = (src_a == src_b and not knobs_a and not knobs_b)

    seeds = [args.seed0 + i for i in range(args.seeds)]
    # ★按臂分相位★ 每个 worker 只加载一个模块，不在两版本身上来回切
    jobs = ([(s, 'A', src_a, knobs_a) for s in seeds]
            + [(s, 'B', src_b, knobs_b) for s in seeds])

    label_a = '当前' if src_a == CUR else os.path.basename(os.path.dirname(src_a))
    label_b = '当前' if src_b == CUR else os.path.basename(os.path.dirname(src_b))
    if knobs_b:
        label_b += '[' + ','.join('%s=%s' % kv for kv in knobs_b.items()) + ']'
    aa_check = (src_a == src_b and not knobs_a and not knobs_b)

    print('=' * 76)
    print('版本对决（1v3 配对）｜ %s vs %s ｜ %d seeds × 2 臂 = %d 局 ｜ %d 进程'
          % (label_a, label_b, args.seeds, len(jobs), args.jobs))
    print('  A = %s' % src_a)
    print('  B = %s' % src_b)
    if knobs_b:
        print('  B 臂常量覆写：%s' % knobs_b)
    print('=' * 76)

    t0 = time.time()
    rows_a, rows_b = [], []
    with Pool(args.jobs) as pool:
        for i, r in enumerate(pool.imap_unordered(run_one, jobs)):
            (rows_a if r['arm'] == 'A' else rows_b).append(r)
            el = time.time() - t0
            print('  [%s] seed=%d Δ=%+6d %s （%d/%d，%.0fs，%.1f 秒/局）'
                  % (r['arm'], r['seed'], r['delta'], r['result'],
                     i + 1, len(jobs), el, el / max(1, i + 1)), flush=True)

    if len(rows_a) != args.seeds or len(rows_b) != args.seeds:
        print('!! 臂收行不齐：A=%d B=%d（有 worker 失败），结论作废'
              % (len(rows_a), len(rows_b)))
        return 2

    p = paired_report(rows_a, rows_b, label_a, label_b)
    print_summary(p, label_a, label_b, aa_check=aa_check)

    out = {'config': vars(args), 'paired': p,
           'rows_a': rows_a, 'rows_b': rows_b}
    with open(args.json, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('明细 → %s' % args.json)
    print('总耗时 %.0f 秒（%.1f 秒/局）' % (time.time() - t0,
                                            (time.time() - t0) / len(jobs)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
