# -*- coding: utf-8 -*-
"""仿真统计：各层「改写 Top1」的频次（r57.44 留痕的直接用途）

`_smart_discard_analysis_core` 里同一份 `results` 被 14 个改写点依次处理。
本脚本跑 N 局黑盒自对弈，把每一条 `[TOPTRACE]` 收下来统计：

  · 各层改写 Top1 的次数 / 占比
  · 链长分布
  · ↩回退（A→B→A：两层直接打架）
  · 最常见的链

⚠️ `bb_sim2.BlackBox` 的 `_hook` 只把 diag 收进内存、**不落盘**
（仿真几十万行会拖死）。所以这里直接读内存，不看日志文件。

用法:
  python stat_toptrace_sim.py                 # 默认 6 局
  python stat_toptrace_sim.py --games 20 --seed 9000
"""
import argparse
import os
import sys
import threading
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, PROJ)
sys.path.insert(0, HERE)


def parse_chain(text):
    """'[TOPTRACE] 排序 北 → 进张护栏 3筒' -> [('排序','北'), ('进张护栏','3筒')]"""
    body = str(text).split('↩回退')[0]
    body = body.replace('[TOPTRACE]', ' ', 1).strip()
    out = []
    for seg in body.split('→'):
        seg = seg.strip()
        if not seg:
            continue
        parts = seg.split()
        if len(parts) < 2:
            continue
        out.append((' '.join(parts[:-1]), parts[-1]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=6)
    ap.add_argument('--seed', type=int, default=9100)
    ap.add_argument('--policy', default='bbm')
    args = ap.parse_args()

    import bb_sim2 as S

    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)

    traces = []
    _inner = bb._hook

    def hook(msg, tag='AUTO'):
        s = str(msg)
        if s.startswith('[TOPTRACE]'):
            traces.append(s)
        return _inner(msg, tag)

    # BlackBox.__init__ 已把 mod.auto_diag 指向它自己的 _hook；
    # 这里两层都要换，否则管线里的 auto_diag 还是老的。
    bb._hook = hook
    mod.auto_diag = hook

    t0 = time.time()
    stats = {'ok': 0, 'exc': 0}
    print('[sim] 跑 %d 局（policy=%s seed=%d）…'
          % (args.games, args.policy, args.seed))

    def _run_all():
        # ★必须后台线程★ `BlackBox.decide()` 里 `_mc_state_key()` 在主线程
        # 返回 None（MC 表 0 家），而且它自己会 `raise` 拒绝主线程调用。
        # 主线程必须同时跑 mainloop，否则 `decide()` 里那句
        # `root.after(0, _sync.set)` 永远不执行 ⇒ 20 秒超时 ⇒ 回落启发式。
        for g in range(args.games):
            try:
                S.simulate_one(args.seed + g, args.policy, bb, mod)
                stats['ok'] += 1
            except Exception as e:
                stats['exc'] += 1
                print('  局 %d 异常: %r' % (args.seed + g, e))
            print('  ... 局 %d 完成，累计 trace %d 条（%.0fs）'
                  % (args.seed + g, len(traces), time.time() - t0))

    th = threading.Thread(target=_run_all, name='toptrace_stat', daemon=True)
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()

    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    th.join(timeout=30)

    bb.close()

    print('\n完成 %d/%d 局（异常 %d），用时 %.0fs'
          % (stats['ok'], args.games, stats['exc'], time.time() - t0))
    print('带演化链的分析：%d 条' % len(traces))
    if not traces:
        print('（没有 Top1 被改写过 —— 各层判断一致，或这局太短）')
        return 0

    chains = [parse_chain(t) for t in traces]
    chains = [c for c in chains if len(c) >= 2]

    print('\n── 各层「改写 Top1」次数 ──────────────────────────────')
    cnt = Counter()
    for ch in chains:
        for stage, _t in ch[1:]:
            cnt[stage] += 1
    for stage, n in cnt.most_common():
        print('  %-12s %4d 次  (%.1f%% 的分析里改写过)'
              % (stage, n, 100.0 * n / len(chains)))

    print('\n── 链长分布 ────────────────────────────────────────')
    lc = Counter(len(ch) for ch in chains)
    for k in sorted(lc):
        print('  %d 段：%d 次' % (k, lc[k]))
    print('  平均链长 %.2f 段' % (sum(len(c) for c in chains) / float(len(chains))))

    print('\n── ↩回退（A→B→A：两层直接打架）──────────────────────')
    rev = []
    for t in traces:
        if '↩回退' not in t:
            continue
        who = t.split('↩回退:')[-1].strip()
        rev.append((who, parse_chain(t)))
    if not rev:
        print('  0 次')
    else:
        rc = Counter(w for w, _c in rev)
        print('  共 %d 次，按"回退到哪一层"统计：' % len(rev))
        for stage, n in rc.most_common():
            print('    %-12s %d 次' % (stage, n))
        print('  样例：')
        for who, ch in rev[:5]:
            print('    %s  ← %s'
                  % (' → '.join('%s %s' % (s, x) for s, x in ch), who))

    print('\n── 最常见的链（前 8）────────────────────────────────')
    cc = Counter(' → '.join('%s %s' % (s, x) for s, x in ch) for ch in chains)
    for line, n in cc.most_common(8):
        print('  %3d×  %s' % (n, line))
    return 0


if __name__ == '__main__':
    sys.exit(main())
