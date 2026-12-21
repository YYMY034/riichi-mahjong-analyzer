# -*- coding: utf-8 -*-
"""四家引擎冒烟：先 4 个牌效机器人验证规则，再 4 个算法家验证可跑通。

规则层要验的是：一局能正常结束、点数守恒（四家 delta 之和 = 0）、
番/点数不出现 0 或负数、四家都有决策。

用法：
  <python> smoke_selfplay.py            # 机器人 8 局 + 算法 1 局
  <python> smoke_selfplay.py --algo 3   # 算法 3 局（看耗时）
"""
import argparse
import sys
import threading
import time

import bb_sim2 as S
import bb_selfplay as SP

sys.stdout.reconfigure(encoding='utf-8')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bot', type=int, default=8)
    ap.add_argument('--algo', type=int, default=1)
    args = ap.parse_args()

    mod = SP.set_mod(S.load_mod())
    GUI = mod.CompleteMahjongRecordEnhancedGUI

    # ── 第一段：四个牌效机器人（不需要 GUI，直接跑）──
    if args.bot:
        t0 = time.time()
        brains = {s: SP.EffBrain('bot-' + s, melds=True) for s in SP.SEATS}
        rows = [SP.simulate_game(9000 + i, brains, dealer=SP.SEATS[i % 4])
                for i in range(args.bot)]
        bad = 0
        for r in rows:
            tot = sum(r['seats'][s]['delta'] for s in SP.SEATS)
            # 流局时立直棒留在桌上（等下一局），单局独立结算 ⇒ 残差只能是 -1000 的整数倍
            n_riichi = sum(1 for s in SP.SEATS if r['seats'][s]['riichi'])
            if r['result'] == 'draw':
                if tot % 1000 != 0 or tot > 0:
                    print('!! seed=%d 流局点数残差异常：%+d（立直 %d 次）'
                          % (r['seed'], tot, n_riichi))
                    bad += 1
            elif tot != 0:
                print('!! seed=%d 点数不守恒：%+d' % (r['seed'], tot))
                bad += 1
            for s in SP.SEATS:
                x = r['seats'][s]
                if x['win'] and (x['han'] <= 0 or x['pts'] <= 0):
                    print('!! seed=%d %s 和了但番/点异常 %s' % (r['seed'], s, x))
                    bad += 1
        print('[bot] %d 局 %.1fs  点数守恒/番点检查 %s'
              % (len(rows), time.time() - t0, 'OK' if not bad else '有 %d 处异常' % bad))
        for s in SP.SEATS:
            m = SP.summarize_seat(rows, s)
            print('   %-6s 和了 %4.1f%% 番 %.2f 打点 %5.0f 放铳 %4.1f%% EV %+6.0f'
                  % (s, m['win_rate'] * 100, m['avg_han'], m['avg_pts'],
                     m['dealin_rate'] * 100, m['ev']))

    # ── 第二段：四个算法家（要 GUI + 后台线程）──
    if args.algo:
        bb = S.BlackBox(mod, GUI)
        rows = []
        t0 = time.time()

        def _run():
            brains = {s: SP.AlgoBrain(bb, 'algo-' + s, melds=False)
                      for s in SP.SEATS}
            for i in range(args.algo):
                rows.append(SP.simulate_game(9000 + i, brains,
                                             dealer=SP.SEATS[i % 4]))
            for s in SP.SEATS:
                b = brains[s]
                print('   %-6s 决策 %d 次，回落 %d 次' % (s, b.n_decide,
                                                         b.n_fallback))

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
        bb.close()

        dt = time.time() - t0
        print('[algo] %d 局 %.0fs（%.1fs/局）'
              % (len(rows), dt, dt / max(1, len(rows))))
        for r in rows:
            print('   seed=%d 结果=%s 胜者=%s %s%d番 %s点 | Δ %s'
                  % (r['seed'], r['result'], r['winner'], r['winner_way'],
                     r['winner_han'], r['winner_pts'],
                     ' '.join('%s%+d' % (s[0].upper(), r['seats'][s]['delta'])
                              for s in SP.SEATS)))
        for s in SP.SEATS:
            m = SP.summarize_seat(rows, s)
            print('   %-6s 和了 %4.1f%% 番 %.2f 打点 %5.0f EV %+6.0f'
                  % (s, m['win_rate'] * 100, m['avg_han'], m['avg_pts'], m['ev']))


if __name__ == '__main__':
    main()
