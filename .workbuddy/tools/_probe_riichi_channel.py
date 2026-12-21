# -*- coding: utf-8 -*-
"""诊断探针：黑盒自对弈里「🎲 立直判断」通道到底通不通。

背景：bb_arena 40 局自对弈 0 次立直 ⇒ 现物护栏（GENBUTSU_GUARD）在黑盒里
永不触发，Δ 恒 0 是必然。本探针回答三个问题：
  ① AlgoBrain.decide 的 diag 里有没有「🎲 立直判断」行？
  ② 有行的話，裁决分布是 ✅ / ⚠️ / ❌ 各多少？
  ③ 模拟局里实际发生了几次立直（st['riichi']）？

用法：<python314> _probe_riichi_channel.py --games 4
"""
import argparse
import collections
import os
import sys
import threading
import time

sys.stdout.reconfigure(encoding='utf-8')
os.environ['ZSMJ_NO_LOCK'] = '1'

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import bb_sim2 as S
import bb_selfplay as SP


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=4)
    ap.add_argument('--seed0', type=int, default=7000)
    args = ap.parse_args()

    m = SP.set_mod(S.load_mod())
    bb = S.BlackBox(m, m.CompleteMahjongRecordEnhancedGUI)

    cnt = collections.Counter()
    samples = collections.defaultdict(list)

    orig_decide = S.BlackBox.decide

    def decide2(self, *a, **k):
        best, verdict, diag = orig_decide(self, *a, **k)
        for line in (diag or []):
            if '立直判断' in line:
                cnt['verdict_line'] += 1
                head = line[:24]
                for pre in ('✅', '⚠️', '❌', '📌'):
                    if pre in head:
                        cnt['verdict_' + pre] += 1
                        if len(samples[pre]) < 3:
                            samples[pre].append(line)
                        break
                else:
                    cnt['verdict_?'] += 1
                    if len(samples['?']) < 5:
                        samples['?'].append(line)
        if verdict and '✅' in verdict:
            cnt['want_riichi_pass'] += 1
        cnt['decide_calls'] += 1
        if best is None:
            cnt['decide_none'] += 1
        return best, verdict, diag

    S.BlackBox.decide = decide2

    box = {}

    def work():
        try:
            outs = []
            for g in range(args.games):
                seed = args.seed0 + g
                brains = {s: SP.AlgoBrain(bb, 'P_' + s, model={}, melds=False)
                          for s in SP.SEATS}
                r = SP.simulate_game(seed, brains, dealer=SP.SEATS[0])
                n_riichi = sum(1 for s in SP.SEATS if r['seats'][s]['riichi'])
                fb = sum(b.n_fallback for b in brains.values())
                dc = sum(b.n_decide for b in brains.values())
                outs.append((seed, r['result'], n_riichi, dc, fb))
            box['out'] = outs
        except BaseException:
            import traceback
            box['tb'] = traceback.format_exc()
        finally:
            try:
                bb.app.root.after(0, bb.app.root.quit)
            except Exception:
                pass

    t0 = time.time()
    th = threading.Thread(target=work, daemon=True)
    th.start()
    bb.app.root.mainloop()
    th.join(timeout=600)

    print('=' * 70)
    if 'tb' in box:
        print(box['tb'])
        return 1
    for seed, result, n_ri, dc, fb in box['out']:
        print('seed=%d %-10s 立直 %d 家 | 算法决策 %d 回落 %d'
              % (seed, result, n_ri, dc, fb))
    print('-' * 70)
    print('decide 调用 %d 次（best=None %d 次）' % (
        cnt['decide_calls'], cnt['decide_none']))
    print('diag 中「立直判断」行：%d 条' % cnt['verdict_line'])
    for pre in ('✅', '⚠️', '❌', '📌', '?'):
        print('  %s : %d' % (pre, cnt['verdict_' + pre]))
    print("verdict 里含 ✅ → want_riichi 的：%d 次" % cnt['want_riichi_pass'])
    for pre, lines in samples.items():
        for ln in lines:
            print('  样例[%s] %s' % (pre, ln))
    print('耗时 %.0f 秒' % (time.time() - t0))
    bb.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
