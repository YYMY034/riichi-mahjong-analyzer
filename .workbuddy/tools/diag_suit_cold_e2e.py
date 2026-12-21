# -*- coding: utf-8 -*-
"""诊断：花色冷读在真实仿真里到底有没有生效

背景
────
A/B 两臂（ZSMJ_WAIT_SUIT_COLD=1 vs 0）跑 40 局，44 个听牌决策**逐条相同**
（`_waits_waitA.json` vs `_waits_waitB.json`，diff 0/44）。
必须区分两种可能：
  ① 本来就不该影响 —— 候选待牌全在同一花色 ⇒ 冷度对它们相同 ⇒ 排序不变
  ② 根本没生效 —— `_wait_suit_cold` 返回 {}（自家河没填/样本不足）

做法：包住 `_apply_wait_quality_rerank`，把 cold 字典、每家弃牌数、
每个候选的待牌花色全记下来。

用法
────
  python diag_suit_cold_e2e.py --games 10
"""
import argparse
import os
import sys
import threading
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding='utf-8')

import bb_sim2 as S


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=10)
    ap.add_argument('--policy', default='bb')
    a = ap.parse_args()

    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)
    app = bb.app

    CALLS = []
    orig = GUI._apply_wait_quality_rerank

    def patched(self, results, hand, my_pos, melds, known_ct=None):
        info = {'my_pos': my_pos, 'cold': None, 'disc': {}, 'n_res': len(results),
                'cand': [], 'order_before': None, 'order_after': None}
        try:
            info['cold'] = self._wait_suit_cold(my_pos)
            for p, ts in (self.public_discards or {}).items():
                info['disc'][str(p)] = len(ts or [])
            # 每个候选：打这张之后听什么牌、落在哪些花色
            for r in results:
                t = r.get('tile')
                if t is None:
                    continue
                sim = list(hand)
                for j, h in enumerate(sim):
                    if (h.suit, h.value) == (t.suit, t.value):
                        sim.pop(j)
                        break
                w = self._find_winning_tiles(sim) or []
                if w:
                    info['cand'].append(
                        (str(t), sorted({getattr(x, 'suit', '?') for x in w}),
                         ''.join(str(x) for x in w)))
        except Exception as e:
            info['err'] = repr(e)
        ret = orig(self, results, hand, my_pos, melds, known_ct=known_ct)
        info['ret'] = ret
        CALLS.append(info)
        return ret

    GUI._apply_wait_quality_rerank = patched

    def _run():
        for g in range(a.games):
            try:
                S.simulate_one(9000 + g, a.policy, bb, mod)
            except Exception as e:
                print('  局 %d 异常 %r' % (g, e))
        bb.close()

    th = threading.Thread(target=_run, daemon=True)
    th.start()
    app.root.after(150, lambda: _watch(app, th))
    app.root.mainloop()
    th.join(timeout=30)

    print('\n' + '=' * 70)
    print('`_apply_wait_quality_rerank` 被调用 %d 次（%d 局）' % (len(CALLS), a.games))
    have_cold = [c for c in CALLS if c.get('cold')]
    print('其中 `_wait_suit_cold` 返回非空 %d 次（%.0f%%）'
          % (len(have_cold), 100.0 * len(have_cold) / max(len(CALLS), 1)))

    # 对手弃牌数分布
    tot_disc = [sum(v for k, v in c['disc'].items() if k != c['my_pos'])
                for c in CALLS]
    print('对手弃牌张数：均值 %.1f  最大 %d  最小 %d'
          % (sum(tot_disc) / max(len(tot_disc), 1),
             max(tot_disc) if tot_disc else 0,
             min(tot_disc) if tot_disc else 0))
    print('  <12 张（不判阈值）的调用 %d 次'
          % sum(1 for x in tot_disc if x < 12))

    # 候选是否跨花色
    multi = 0
    single = 0
    nocand = 0
    for c in CALLS:
        suits = [tuple(x[1]) for x in c['cand']]
        if len(c['cand']) < 2:
            nocand += 1
        elif len(set(suits)) > 1:
            multi += 1
        else:
            single += 1
    print('\n候选结构：<2 个听牌候选 %d 次；候选待牌**跨花色** %d 次；'
          '候选待牌同一花色 %d 次' % (nocand, multi, single))

    chg = sum(1 for c in CALLS if c.get('ret') == 1)
    print('方法报告"改过顺序" %d 次' % chg)

    print('\n--- 前 12 次调用明细 ---')
    for i, c in enumerate(CALLS[:12]):
        cs = c.get('cold') or {}
        print('  #%d my=%s 候选%d 改序=%s cold=%s'
              % (i, c['my_pos'], len(c['cand']), c.get('ret'),
                 {k: round(v, 2) for k, v in cs.items()} if cs else '{}'))
        for cd in c['cand']:
            print('       打 %-4s 听 %-22s 花色 %s' % (cd[0], cd[2], cd[1]))
    print('=' * 70)
    return 0


def _watch(app, th):
    if th.is_alive():
        app.root.after(150, lambda: _watch(app, th))
    else:
        app.root.quit()


if __name__ == '__main__':
    sys.exit(main())
