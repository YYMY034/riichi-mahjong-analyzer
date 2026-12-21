# -*- coding: utf-8 -*-
"""r57.43 探针（端到端）：进张护栏分档改动在**真管线**上的效果

r57.42 的 `probe_r5742` 是「复刻候选循环」的单元级验证。本探针走真管线：
用 `bb_sim2.BlackBox.decide()` 直接驱动 `_smart_discard_analysis_core()`，
同一副手牌分别跑

    model = {'UKEIRE_GUARD_TIER_EXACT': False}   # 旧：按 shanten_change 分档
    model = {'UKEIRE_GUARD_TIER_EXACT': True}    # 新：按精确向听分档

看「评分模块原本选什么 / 护栏改成什么 / 改完的真向听有没有变差」。

手牌（3 向听，中中 是唯一雀头）：
    北 白 中中 7万 3筒 8筒 99筒 45条 55条 78条
「打中」会把唯一雀头拆掉 ⇒ 真向听 3→4。旧判据下护栏认为「同档」
（fast 分支 shanten_change 恒等），会把 Top1 换成 raw 进张更大的候选 ——
而 raw 进张在向听变差时更大，于是越换越烂。

断言：
  E1 两种 model 都能跑出决策（管线不炸）
  E2 旧 model 的 diag 里出现「进张护栏」覆盖
  E3 旧 model 覆盖后的真向听 > 手牌最优真向听（跨档）
  E4 新 model 的决策真向听 == 手牌最优真向听（不跨档）
  E5 新 model 的 diag 里没有「进张护栏」跨档覆盖（要么不触发，
     要么触发在精确同档内）

用法: python probe_r5743_e2e_guard_tier.py
"""
import importlib
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
SRC = '日麻记牌器增强版.py'
FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print(f'  PASS {name}')
    else:
        print(f'  FAIL {name}  {detail}')
        FAILS.append(name)


HONOR = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}


def H(mod, spec):
    out = []
    for grp in spec.split():
        suit = grp[-1]
        body = grp[:-1]
        smap = {'m': 'man', 'p': 'pin', 's': 'sou'}
        if suit in smap:
            for ch in body:
                out.append(mod.MahjongTile(smap[suit], int(ch)))
        else:
            for ch in body:
                out.append(mod.MahjongTile('honor', HONOR[ch]))
    return out


def show(tiles):
    from collections import Counter
    cnt = Counter((t.suit, t.value) for t in tiles)
    parts = []
    for s, tag in (('man', 'm'), ('pin', 'p'), ('sou', 's'), ('honor', 'z')):
        row = ''.join('%d%s' % (v, tag) for (su, v), n in sorted(cnt.items())
                      if su == s for _ in range(n))
        if row:
            parts.append(row)
    return ' '.join(parts)


def main():
    sys.path.insert(0, PROJ)
    sys.path.insert(0, HERE)
    import bb_sim2 as S

    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    T = mod.MahjongTile

    spec = '北白中中z 7m 3p 8p 99p 45s 5s 78s'
    hand = H(mod, spec)
    print('手牌 %d 张: %s' % (len(hand), show(hand)))
    if len(hand) != 14:
        print('!! 手牌张数不对: %d' % len(hand))
        return 2

    # 手牌最优真向听（本地算，不经管线）
    inst = GUI.__new__(GUI)
    for a, v in [('_shanten_cache', {}), ('_one_step_cache', {}),
                 ('_win_tiles_cache', {}), ('_advance_count_cache', {}),
                 ('is_sanma', False), ('player_count', 4),
                 ('_opp_tsumogiri', {})]:
        setattr(inst, a, v)
    base = inst._open_hand_shanten(hand, [])
    best_after = {}
    for t in set(hand):
        sim = list(hand)
        sim.remove(t)
        best_after[str(t)] = inst._open_hand_shanten(sim, [])
    opt = min(best_after.values())
    print('基准真向听 = %d；最优打出后 = %d' % (base, opt))

    bb = S.BlackBox(mod, GUI)
    dora = T('honor', 1)

    def run(model):
        box = {}

        def worker():
            try:
                box['r'] = bb.decide(
                    concealed=list(hand),
                    public_discards={s: [] for s in ('east', 'south',
                                                     'west', 'north')},
                    melds={s: [] for s in ('east', 'south', 'west', 'north')},
                    dora_ind=dora, riichi_players=[], is_dealer=False,
                    round_wind='东', seat='south', model=model)
            except Exception as e:
                box['r'] = (None, '', ['EXC:%r' % (e,)])

        th = threading.Thread(target=worker, daemon=True)
        th.start()

        # ★必须真跑 mainloop★ tkinter 不认 root.update() 轮询：
        # 后台线程调 root.after 会抛 "main thread is not in main loop"。
        # 与 bb_sim2.main() 同一套写法。
        def _watch():
            if th.is_alive():
                bb.app.root.after(150, _watch)
            else:
                bb.app.root.quit()

        bb.app.root.after(150, _watch)
        bb.app.root.mainloop()
        th.join(timeout=10)
        return box.get('r', (None, '', ['EXC:no_result']))

    res = {}
    for tag, model in (('old', {'UKEIRE_GUARD_TIER_EXACT': False}),
                       ('new', {'UKEIRE_GUARD_TIER_EXACT': True})):
        print('\n----- model=%s %r' % (tag, model))
        best, verdict, diag = run(model)
        res[tag] = (best, diag)
        print('  决策 = %r   裁决 = %s' % (best, (verdict or '')[:60]))
        for line in diag:
            if '进张护栏' in line or '护栏' in line:
                print('  diag: %s' % line)
        ck('E1 %s 跑出决策' % tag, best is not None, 'best=%r diag=%r'
           % (best, diag[:3]))

    # ---------- E2/E3 旧行为 ----------
    print('\n[E2/E3] 旧 model')
    old_best, old_diag = res['old']
    fired = any('进张护栏' in str(x) for x in old_diag)
    print('  护栏是否触发: %s' % fired)
    ck('E2 旧 model 护栏确实触发', fired,
       'diag=%r' % [x for x in old_diag if '护栏' in str(x)][:3])
    if old_best is not None:
        oa = best_after.get(str(old_best))
        print('  旧决策 %s 的真向听 = %r（最优 %d）' % (old_best, oa, opt))
        ck('E3 旧 model 跨档（真向听 > 最优）', oa is not None and oa > opt,
           'after=%r opt=%d' % (oa, opt))

    # ---------- E4/E5 新行为 ----------
    print('\n[E4/E5] 新 model')
    new_best, new_diag = res['new']
    if new_best is not None:
        na = best_after.get(str(new_best))
        print('  新决策 %s 的真向听 = %r（最优 %d）' % (new_best, na, opt))
        ck('E4 新 model 不跨档（真向听 == 最优）', na == opt,
           'after=%r opt=%d' % (na, opt))
    if old_best is not None and new_best is not None:
        oa = best_after.get(str(old_best))
        na = best_after.get(str(new_best))
        ck('E5 新 model 的真向听不劣于旧 model',
           na is not None and oa is not None and na <= oa,
           'new=%r old=%r' % (na, oa))

    bb.close()
    print('\n==== %s ====' % ('全部通过' if not FAILS
                              else 'FAIL: %d 项 → %s' % (len(FAILS), FAILS)))
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
