# -*- coding: utf-8 -*-
"""统计 ②「进张预算护栏」在真实决策里的触发率。

两个坑（第一版踩了）：
  1. `BlackBox.decide()` 每次都把 `self.diag` 重置 ⇒ 只能看到最后一次决策的日志。
     必须自己再挂一个累积列表。
  2. 黑盒的入口是 `_smart_discard_analysis_core()`，不是 `_smart_discard_analysis()`。
     包错名字会得到"调用 0 次"，看着像护栏没生效。

`BlackBox` 把 `mod.auto_diag` 换成自己的 hook，所以护栏打的
`[UKEIRE] 进张护栏：Top1 X → Y` 会流进 hook —— 数它即可，不改业务代码。
"""
import sys
import threading
import time
from collections import Counter

import bb_sim2 as S

sys.stdout.reconfigure(encoding='utf-8')


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    seed0 = int(sys.argv[2]) if len(sys.argv) > 2 else 9000
    pol = sys.argv[3] if len(sys.argv) > 3 else 'bb_g2'
    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI

    DEC = Counter()
    _orig_core = GUI._smart_discard_analysis_core

    def _wrap(self, *a, **kw):
        DEC['calls'] += 1
        return _orig_core(self, *a, **kw)

    GUI._smart_discard_analysis_core = _wrap

    bb = S.BlackBox(mod, GUI)
    # 累积所有决策的诊断（decide() 会重置 bb.diag）
    ALL = []
    _orig_hook = bb._hook

    def _hook2(msg, tag='AUTO'):
        ALL.append(str(msg))
        return _orig_hook(msg, tag)

    bb._hook = _hook2
    mod.auto_diag = _hook2

    t0 = time.time()
    rows = []

    def _run():
        for g in range(n):
            rows.append(S.simulate_one(seed0 + g, pol, bb, mod))
    th = threading.Thread(target=_run, daemon=True)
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

    uk = [d for d in ALL if '进张护栏' in d]
    s = S.summarize(rows)
    print('\n策略 %s  局数 %d  耗时 %.0fs' % (pol, n, time.time() - t0))
    print('分析调用 %d 次；② 进张护栏触发 %d 次（%.1f%%）'
          % (DEC['calls'], len(uk), 100.0 * len(uk) / max(1, DEC['calls'])))
    print('和了 %.1f%%  番 %.2f  EV %+.0f'
          % (s['our_win_rate'] * 100, s['avg_han'], s['ev']))
    for d in uk[:10]:
        print('   ', d)
    bb.close()


if __name__ == '__main__':
    main()
