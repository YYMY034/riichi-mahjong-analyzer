# -*- coding: utf-8 -*-
"""待牌质量探针：模拟对局里，引擎「选中打法的待牌」到底好不好

为什么要有这个
──────────────
`probe_choice_dump.py` 是「重构不许改行为」的探针，改常数后它必然报错，不能当验收。
`four_way_compare.py` 给的是 akochan/Mortal 的 regret，够权威但**看不出「待牌牌种」**。
本探针补中间那一层：直接量「引擎选出来的那一打，留下什么听牌」。

指标（每次决策都记，最后汇总）
────────────────────────────
· 待牌 Akagi 和率（用生产 `_akagi_agari_rate`，`known_ct` 与生产
  `all_known_counter` 同口径 = 舍牌+副露+宝牌指示器，**不含我方手牌**）
· 牌形：两面(含幺九端/纯中张) / 嵌张 / 边张 / 双碰 / 单骑
· 待牌花色是否落在别家河的「冷花色」里（用户假设：应该听别人不要的花色）

★★挂点为什么是 `_maybe_auto_play` 而不是 `_current_best_discard`★★
首版包 `_smart_discard_analysis_core`，在其返回后读 `self._current_best_discard`。
**实测该属性在返回时为 None**（同一 seed、同一 5 次调用，另写脚本读却有值），
即"分析跑完、面板也刷了推荐、属性却是 None"。用行追踪确认 core 一路执行到
末行 L11408 仍未留下值 ⇒ `_current_best_discard` 不是可靠读点。
`_maybe_auto_play(best_tile, fresh=...)` 在 L11301 **紧跟赋值之后**被调用，且
`best_tile` 是**入参**（不依赖任何缓存属性），BlackBox 已在 `__init__` 把它换成
空 lambda —— 包它既能拿准确值，又不改变任何行为。这是唯一稳的读点。

用法
────
  python probe_evceil_waits.py --tag before --games 60
  python probe_evceil_waits.py --tag after  --games 60
  python probe_evceil_waits.py --diff before after
"""
import argparse
import json
import os
import sys
import threading
from collections import Counter, defaultdict

import bb_sim2 as S

sys.stdout.reconfigure(encoding='utf-8')

HONOR_CN = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}
HERE = os.path.dirname(os.path.abspath(__file__))


def tile_key(t):
    return (t.suit, 5 if getattr(t, 'value', 0) == 0 else t.value)


def classify(hand13, waits):
    """单骑 / 边张 / 嵌张 / 两面 / 双碰 / 多面

    ★单骑 vs 边张/嵌张 必须用结构判★：13 张去掉某张能拆成 4 面子
    ⇒ 剩那张是雀头 ⇒ 单骑；否则是顺子缺一张 ⇒ 边张(1-2/8-9)/嵌张。
    首版用 `len(keys)==1` 全算单骑，把 146 个嵌张读成单骑，结论全反。
    """
    keys = sorted(tile_key(t) for t in waits)
    if len(keys) == 1:
        cnt = Counter(tile_key(t) for t in hand13)
        for x in list(cnt):
            c = dict(cnt)
            c[x] -= 1
            if c[x] == 0:
                c.pop(x)
            if _can_melds(c, 4):
                return '单骑'
        k = keys[0]
        if k[0] != 'honor' and k[1] in (3, 7):
            return '边张'
        return '嵌张'
    if len(keys) == 2:
        a, b = keys
        if a[0] == b[0] and a[0] != 'honor' and b[1] - a[1] == 3:
            return '两面·幺九端' if any(v in (1, 9) for _, v in keys) else '两面·纯中张'
        return '双碰'
    return '多面'


def _can_melds(cnt, need):
    items = sorted((k, v) for k, v in cnt.items() if v > 0)
    if not items:
        return need == 0
    if need == 0:
        return False
    k, v = items[0]
    suit, val = k
    if v >= 3:
        c = dict(cnt)
        c[k] -= 3
        if _can_melds(c, need - 1):
            return True
    if suit != 'honor' and val <= 7:
        k2 = (suit, val + 1)
        k3 = (suit, val + 2)
        if cnt.get(k2, 0) > 0 and cnt.get(k3, 0) > 0:
            c = dict(cnt)
            c[k] -= 1
            c[k2] -= 1
            c[k3] -= 1
            if _can_melds(c, need - 1):
                return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tag', default='before')
    ap.add_argument('--games', type=int, default=60)
    ap.add_argument('--seed0', type=int, default=9000)
    ap.add_argument('--policy', default='bb')
    a = ap.parse_args()

    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    REC = []
    SKIP = Counter()
    SEEN = set()
    bb = S.BlackBox(mod, GUI)
    app = bb.app

    def _record(best_tile):
        try:
            if not best_tile:
                SKIP['no_best'] += 1
                return
            bt = mod.MahjongTile.from_str(str(best_tile))
            if bt is None:
                SKIP['parse_fail'] += 1
                return
            my_pos = app.turn_manager.get_my_position()
            hand = list(app.player_hands.get(my_pos) or [])
            if len(hand) != 14:
                SKIP['hand_not14_%d' % len(hand)] += 1
                return
            if app.player_melds.get(my_pos):
                SKIP['has_meld'] += 1
                return
            sig = (my_pos, tuple(sorted(tile_key(t) for t in hand)),
                   tile_key(bt))
            if sig in SEEN:
                SKIP['dup'] += 1
                return
            SEEN.add(sig)
            sim = list(hand)
            for i, t in enumerate(sim):
                if tile_key(t) == tile_key(bt):
                    sim.pop(i)
                    break
            if len(sim) != 13:
                SKIP['best_not_in_hand'] += 1
                return
            waits = app._find_winning_tiles(sim)
            if not waits:
                SKIP['not_tenpai'] += 1
                return
            known = Counter()
            for pos, tiles in (app.public_discards or {}).items():
                for t in tiles:
                    known[t] += 1
            for pos, ms in (app.player_melds or {}).items():
                for m in ms:
                    for t in (m.get('tiles') or []):
                        known[t] += 1
            for ind in (getattr(app, 'current_dora_indicators', None) or []):
                known[ind] += 1
            rate = app._akagi_agari_rate(
                list(waits), known_ct=known,
                my_river=list(app.public_discards.get(my_pos) or []))
            # 待牌花色 vs 别家河密度（用户假设：听别人不要的花色）
            # ★口径★ 1.0 = 均匀。分母按**牌种数**加权（万筒条各 9、字牌 7），
            # 否则字牌只有 7 种却按 1/3 分账，会把 0.92 读成 0.45（踩过一次）。
            opp_disc = Counter()
            for pos, tiles in (app.public_discards or {}).items():
                if pos != my_pos:
                    for t in tiles:
                        opp_disc[t.suit] += 1
            tot = sum(opp_disc.values()) or 1
            wsuits = {k[0] for k in {tile_key(t) for t in waits}}
            _kinds = {'man': 9, 'pin': 9, 'sou': 9, 'honor': 7}
            _exp = sum(_kinds.get(s, 9) for s in wsuits) / 34.0
            _act = sum(opp_disc[s] for s in wsuits) / tot
            cold = (_act / _exp) if _exp else 1.0
            REC.append({'rate': float(rate or 0.0),
                        'shape': classify(sim, waits),
                        'nw': len({tile_key(t) for t in waits}),
                        'best': str(best_tile),
                        'cold': round(cold, 3),
                        'waits': sorted('%s%d' % (k[0][:2], k[1]) for k in
                                        {tile_key(t) for t in waits})})
        except Exception as e:
            SKIP['exc:' + repr(e)[:70]] += 1

    _stub = app._maybe_auto_play

    def _ap(best_tile, *ar, **kw):
        _record(best_tile)
        return _stub(best_tile, *ar, **kw)

    app._maybe_auto_play = _ap

    def run():
        for i in range(a.games):
            S.simulate_one(a.seed0 + i, a.policy, bb, mod)

    th = threading.Thread(target=run, daemon=True)
    th.start()
    app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            app.root.after(150, _watch)
        else:
            app.root.quit()

    app.root.after(150, _watch)
    app.root.mainloop()
    th.join(timeout=30)
    bb.close()

    ok = [r for r in REC if 'rate' in r]
    by = defaultdict(list)
    for r in ok:
        by[r['shape']].append(r['rate'])
    out = {'tag': a.tag, 'games': a.games, 'policy': a.policy, 'n': len(ok),
           'n_total_calls': len(ok) + sum(SKIP.values()),
           'skip': dict(SKIP),
           'avg_rate': (sum(r['rate'] for r in ok) / len(ok)) if ok else 0.0,
           'avg_cold': (sum(r['cold'] for r in ok) / len(ok)) if ok else 0.0,
           'shapes': dict(Counter(r['shape'] for r in ok)),
           'rates_by_shape': {k: sum(v) / len(v) for k, v in by.items()},
           'rec': ok}

    fn = os.path.join(HERE, '..', 'tmp', '_waits_%s.json' % a.tag)
    with open(fn, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    print('样本 %d 个听牌决策 / 共 %d 次推荐（%d 局）'
          % (len(ok), out['n_total_calls'], a.games))
    print('平均待牌和率 %.1f%%   待牌花色相对别家河密度 %.3f'
          % (out['avg_rate'], out['avg_cold']))
    for k in sorted(by, key=lambda x: -len(by[x])):
        print('  %-12s %5d (%.1f%%) 和率 %.1f%%'
              % (k, len(by[k]), 100.0 * len(by[k]) / max(len(ok), 1),
                 out['rates_by_shape'][k]))
    if SKIP:
        print('跳过:', dict(SKIP.most_common(12)))
    print('→ %s' % fn)
    return 0


def diff(t1, t2):
    def load(t):
        fn = os.path.join(HERE, '..', 'tmp', '_waits_%s.json' % t)
        return json.load(open(fn, encoding='utf-8'))
    A, B = load(t1), load(t2)
    print('%-14s %12s %12s %10s' % ('牌形', A['tag'], B['tag'], 'Δ和率'))
    print('%-14s %6d %5.1f  %6d %5.1f  %+9.1f'
          % ('总体', A['n'], A['avg_rate'], B['n'], B['avg_rate'],
             B['avg_rate'] - A['avg_rate']))
    ks = sorted(set(A['shapes']) | set(B['shapes']),
                key=lambda k: -(B['shapes'].get(k, 0)))
    for k in ks:
        ca, cb = A['shapes'].get(k, 0), B['shapes'].get(k, 0)
        ra, rb = A['rates_by_shape'].get(k, 0.0), B['rates_by_shape'].get(k, 0.0)
        print('%-14s %6d %5.1f  %6d %5.1f  %+9.1f'
              % (k, ca, ra, cb, rb, rb - ra))
    print('\n冷花色密度 %.3f → %.3f' % (A['avg_cold'], B['avg_cold']))
    return 0


if __name__ == '__main__':
    if '--diff' in sys.argv:
        i = sys.argv.index('--diff')
        sys.exit(diff(sys.argv[i + 1], sys.argv[i + 2]))
    sys.exit(main())
