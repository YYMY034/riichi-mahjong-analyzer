# -*- coding: utf-8 -*-
"""第 2 层覆盖率 —— 判断"调第 1 层权重"到底有没有用。

背景（交接规格第 2.4 节）：
  `_smart_discard_analysis_core` 的排序分两层：
    第 1 层：按 total_score（= Σ SCORE_W[k]·φ_k）升序
    第 2 层：按 good_shape_rate / advance_count **分层**（L9036~9059）
  第 2 层是**排序键，不是分数**。所以你把权重调到让 A 分数最低，
  第 2 层仍可能因为 A 的 gs_good 比 B 少 4 而把 A 整体垫后 ——
  权重调整完全不生效，而输出看起来毫无异常。

判据：
  覆盖率 = 「纯按 total_score 排的 Top1」≠「实际最终 Top1」的决策占比
    < 15%  ⇒ 第 2 层影响有限，任务 A 可以直接做
    15~40% ⇒ 要小心，先做小范围 α 扫描验证是否可见
    > 40%  ⇒ **先别做任务 A**，必须把第 2 层的分层条件也参数化

用法：
  <python> probe_layer2_cover.py --games 8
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
    ap.add_argument('--games', type=int, default=8)
    ap.add_argument('--seed0', type=int, default=9950)
    args = ap.parse_args()

    mod = SP.set_mod(S.load_mod())
    bb = S.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
    rec = {'n': 0, 'diff': 0, 'gs_win': 0, 'adv_win': 0, 'tie': 0,
           'fb': 0, 'samples': []}

    def hook(pl, P, info):
        a = bb.app
        cands = getattr(a, '_last_candidates', None)
        final = a._current_best_discard
        if not cands or not final:
            return
        rec['n'] += 1
        # 纯按分数（第 1 层）的最优
        pure = min(cands, key=lambda r: r.get('total_score', 0))
        if str(pure['tile']) != str(final):
            rec['diff'] += 1
            # 判断是哪个键翻的案
            fin = next((r for r in cands if str(r['tile']) == str(final)), None)
            if fin is not None:
                if (fin.get('gs_good') or 0) > (pure.get('gs_good') or 0):
                    rec['gs_win'] += 1
                elif (fin.get('advance_count') or 0) > (pure.get('advance_count') or 0):
                    rec['adv_win'] += 1
                elif (fin.get('total_score') or 0) == (pure.get('total_score') or 0):
                    rec['tie'] += 1
            if len(rec['samples']) < 8:
                rec['samples'].append(
                    '分排=%s(%.2f) 实际=%s(%.2f) gs %s→%s'
                    % (pure['tile'], pure.get('total_score', 0), final,
                       fin.get('total_score', 0) if fin else 0,
                       pure.get('gs_good'), fin.get('gs_good') if fin else '?'))

    def run():
        for i in range(args.games):
            seed = args.seed0 + i
            seat_of = {p: SEATS[(p + i) % 4] for p in range(4)}
            brains = {seat_of[p]: SP.AlgoBrain(bb, 'P%d' % (p + 1), melds=False)
                      for p in range(4)}
            t0 = time.time()
            r = SP.simulate_game(seed, brains, dealer=SEATS[0], on_decide=hook)
            rec['fb'] += sum(b.n_fallback for b in brains.values())
            print('  局%02d seed=%d %-9s 累计决策 %d  翻转 %d  %.0fs'
                  % (i + 1, seed, r['result'], rec['n'], rec['diff'],
                     time.time() - t0))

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

    n = rec['n'] or 1
    cov = rec['diff'] / n
    print('\n' + '=' * 62)
    print('决策点 %d   回落 %d' % (rec['n'], rec['fb']))
    print('第 2 层覆盖率 %.1f%%（%d 次翻转）' % (cov * 100, rec['diff']))
    print('  其中 好形数翻案 %d / advance 翻案 %d / 同分并列 %d'
          % (rec['gs_win'], rec['adv_win'], rec['tie']))
    for s in rec['samples']:
        print('   ', s)
    if cov < 0.15:
        print('\n⇒ 第 2 层影响有限，任务 A 可以直接做')
    elif cov < 0.40:
        print('\n⇒ 中等影响：做小范围 α 扫描，确认调整是否可见')
    else:
        print('\n⇒ ★先别做任务 A★ 必须先把第 2 层的分层条件参数化')
    print('=' * 62)


if __name__ == '__main__':
    main()
