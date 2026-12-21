# -*- coding: utf-8 -*-
"""验证黑盒里蒙特卡洛表到底有没有、`use_mc=True` 是否真的走了 MC。

背景：`bb_defense_auc.py` 显式传 `use_mc=False` 测的是**纯启发式**。
如果 MC 在生产里是开的，那"防守 AUC 0.70"就只是降级路径的数字，
不能拿去给用户下结论。本探针专门回答这一件事。

判据（三条全中才算 MC 真的在跑）：
  ① `_mc_cache` 存在且 `tables` 非空；
  ② 至少一家有 `p_ron` 非空；
  ③ 同一张牌 `use_mc=True` 与 `use_mc=False` 给出的分数**不完全相同**
     （全同 ⇒ MC 没生效，静默回落了启发式）。
"""
import sys

import bb_sim2 as S
import bb_selfplay as SP

sys.stdout.reconfigure(encoding='utf-8')
SEATS = SP.SEATS


def main():
    mod = SP.set_mod(S.load_mod())
    bb = S.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
    T = mod.MahjongTile
    seen = {'dec': 0, 'cache': 0, 'tables': 0, 'prons': 0, 'diff': 0}
    rows = []

    def hook(pl, P, info):
        a = bb.app
        seen['dec'] += 1
        cache = getattr(a, '_mc_cache', None)
        if cache:
            seen['cache'] += 1
            tabs = cache.get('tables') or {}
            if tabs:
                seen['tables'] += 1
                if any((t or {}).get('p_ron') for t in tabs.values()):
                    seen['prons'] += 1
        me = pl['seat']
        for o in SEATS:
            if o == me:
                continue
            prof = a._read_opponent_profile(o)
            known = a._build_known_counter()
            ndiff = 0
            samples = []
            for i in range(34):
                tile = T(*S.KINDS[i])
                d0 = a._danger_against(tile, prof, known, use_mc=False)
                d1 = a._danger_against(tile, prof, known, use_mc=True)
                if d0 != d1:
                    ndiff += 1
                    if len(samples) < 3:
                        samples.append('%s %d→%d' % (S.i2name(i), d0, d1))
            if ndiff:
                seen['diff'] += 1
                rows.append((info['turn_no'], o, ndiff, samples))
        return

    for i in range(3):
        seat_of = {p: SEATS[(p + i) % 4] for p in range(4)}
        brains = {seat_of[p]: SP.AlgoBrain(bb, 'P%d' % (p + 1), melds=False)
                  for p in range(4)}
        SP.simulate_game(9700 + i, brains, dealer=SEATS[0], on_decide=hook)

    print('决策点 %d 个' % seen['dec'])
    print('  _mc_cache 存在      %d 次' % seen['cache'])
    print('  tables 非空         %d 次' % seen['tables'])
    print('  p_ron 非空          %d 次' % seen['prons'])
    print('  MC 与启发式有差异   %d 个(决策,对手)' % seen['diff'])
    for t, o, n, s in rows[:6]:
        print('    巡%2d %s 差 %2d 张  %s' % (t, o, n, ' | '.join(s)))
    ok = (seen['prons'] > 0 and seen['diff'] > 0)
    print('\n结论：MC %s' % ('★真的在跑★' if ok else '未生效（全程回落启发式）'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
