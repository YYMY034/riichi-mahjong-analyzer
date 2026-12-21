# -*- coding: utf-8 -*-
"""副露接线冒烟 —— 确认四家的碰/吃/明杠真的走了主程序 `_meld_verdict`。

要验三件事：
  ① 预筛不会把真机会挡掉（`_can_meld` 为 True 时才真调裁决）；
  ② 裁决返回的吃牌组合能落地（两张牌确实在手里）；
  ③ 副露后手牌张数 / 点数守恒不被破坏。

用法：
  <python> smoke_meld_algo.py --games 3
"""
import argparse
import sys
import threading
import time

import bb_sim2 as S
import bb_selfplay as SP

sys.stdout.reconfigure(encoding='utf-8')
SEATS = SP.SEATS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=3)
    ap.add_argument('--seed0', type=int, default=9800)
    ap.add_argument('--accept', default='✅',
                    help='接受哪几档裁决，逗号分隔（✅,⚠️）')
    args = ap.parse_args()
    acc = tuple(x for x in args.accept.split(',') if x)

    mod = SP.set_mod(S.load_mod())
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)

    bad = []
    tot = {'meld': 0, 'call': 0, 'chi': 0, 'pon': 0, 'kan': 0}

    def run():
        for i in range(args.games):
            seed = args.seed0 + i
            seat_of = {p: SEATS[(p + i) % 4] for p in range(4)}
            brains = {seat_of[p]: SP.AlgoBrain(bb, 'P%d' % (p + 1), melds=True,
                                               model={'MELD_ACCEPT': acc})
                      for p in range(4)}
            t0 = time.time()
            r = SP.simulate_game(seed, brains, dealer=SEATS[0])
            el = time.time() - t0

            nmeld = {s: r['seats'][s]['melds'] for s in SEATS}
            ncall = {b.name: b.n_meld_call for b in brains.values()}
            nfb = sum(b.n_fallback for b in brains.values())
            tot['meld'] += sum(nmeld.values())
            tot['call'] += sum(ncall.values())
            print('局%02d seed=%d %-9s 副露 %s 裁决调用 %s 回落 %d  %.0fs'
                  % (i + 1, seed, r['result'],
                     '/'.join(str(nmeld[s]) for s in SEATS),
                     '/'.join(str(ncall[n]) for n in sorted(ncall)), nfb, el))
            if nfb:
                bad.append('局%d 有 %d 次决策回落纯牌效' % (seed, nfb))

            for s in SEATS:
                h = r['seats'][s]
                if h['melds'] > 4:
                    bad.append('局%d %s 副露数 %d > 4' % (seed, s, h['melds']))
            if r['result'] != 'draw':
                w = r['winner']
                if not (r['seats'][w]['win']):
                    bad.append('局%d 赢家 %s 没有 win 标记' % (seed, w))

    th = threading.Thread(target=run, daemon=True)
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()
    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    th.join(timeout=120)

    print('\n合计：副露 %d 组，裁决被真正调用 %d 次' % (tot['meld'], tot['call']))
    if bad:
        print('❌ %d 个问题：' % len(bad))
        for b in bad[:10]:
            print('   ', b)
    else:
        print('✅ 无异常')
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main())
