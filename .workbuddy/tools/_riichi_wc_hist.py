# -*- coding: utf-8 -*-
"""立直裁决的「和牌张枚数」分布 —— 回答"仿真能不能测 P3"

背景：想把 ⑨/⑩ 的单骑门槛从 4 降到 3（让 4 枚单骑也能立直），但需要先知道
**仿真里到底有多少次 wc==4 的单骑裁决**。如果一次都没有，bb_versus 的
Δ 必然恒 0（那是"测不到"，不是"没效果"）。

输出：按裁决前缀 × 和牌张枚数 的交叉表。

用法：<python314> _riichi_wc_hist.py --games 12
"""
import argparse
import collections
import os
import re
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

RE_WC = re.compile(r'和牌张\s*(\d+)\s*枚')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=12)
    ap.add_argument('--seed0', type=int, default=7100)
    args = ap.parse_args()

    m = SP.set_mod(S.load_mod())
    bb = S.BlackBox(m, m.CompleteMahjongRecordEnhancedGUI)

    hist = collections.Counter()
    lines = []

    orig = S.BlackBox.decide

    def decide2(self, *a, **k):
        best, verdict, diag = orig(self, *a, **k)
        for ln in (diag or []):
            if '立直判断' not in ln:
                continue
            pre = '?'
            for p in ('✅', '⚠️', '❌', '📌'):
                if p in ln[:24]:
                    pre = p
                    break
            mw = RE_WC.search(ln)
            wc = int(mw.group(1)) if mw else None
            hist[(pre, wc)] += 1
            lines.append((pre, wc, ln))
        return best, verdict, diag

    S.BlackBox.decide = decide2
    box = {}

    def work():
        try:
            for g in range(args.games):
                seed = args.seed0 + g
                brains = {s: SP.AlgoBrain(bb, 'P_' + s, model={}, melds=False)
                          for s in SP.SEATS}
                SP.simulate_game(seed, brains, dealer=SP.SEATS[0])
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
    th.join(timeout=900)

    if 'tb' in box:
        print(box['tb'])
        return 1

    total = sum(hist.values())
    print('=' * 70)
    print('立直裁决 %d 条（%d 局）' % (total, args.games))
    pres = ['✅', '⚠️', '❌', '📌', '?']
    wcs = sorted({w for _, w in hist if w is not None})
    print('%-6s %s' % ('裁决', ''.join('%6s' % ('wc=%d' % w) for w in wcs)
                       + '%8s' % '无枚数'))
    for p in pres:
        row = [hist.get((p, w), 0) for w in wcs]
        nw = hist.get((p, None), 0)
        if not any(row) and not nw:
            continue
        print('%-6s %s%8d' % (p, ''.join('%6d' % v for v in row), nw))
    print('-' * 70)
    print('★关键：wc==4 的裁决共 %d 条（其中 ⚠️ %d 条）—— 这就是"单骑门槛'
          ' 4→3"能影响到的样本量★'
          % (hist.get(('✅', 4), 0) + hist.get(('⚠️', 4), 0)
             + hist.get(('❌', 4), 0) + hist.get(('📌', 4), 0)
             + hist.get(('?', 4), 0), hist.get(('⚠️', 4), 0)))
    for p, wc, ln in lines:
        if wc == 4:
            print('  [%s wc=4] %s' % (p, ln[:150]))
    print('耗时 %.0f 秒' % (time.time() - t0))
    bb.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
