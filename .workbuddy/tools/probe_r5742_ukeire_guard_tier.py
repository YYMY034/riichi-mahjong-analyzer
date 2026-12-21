# -*- coding: utf-8 -*-
"""r57.42 探针：进张护栏的「同向听档」判据在开局是恒等式（已修）

## 现场（logs/auto_debug_20261028.log，18:47 那一局）

  [18:47:35] 进张护栏：Top1 中 → 7筒（进张 46 → 62，少 26%）
  [18:47:50] 进张护栏：Top1 中 → 9筒（进张 33 → 60，少 45%）
  [18:48:03] 进张护栏：Top1 中 → 1万（进张 37 → 57，少 35%）
  [18:48:39] 进张护栏：Top1 中 → 2万（进张 39 → 60，少 35%）
  [18:48:55] 进张护栏：Top1 中 → 6万（进张 47 → 62，少 24%）

用户原话：「你看我这局怎么一开始就出了七筒啊，还拆顺子出一万，我没看懂」

## 根因

护栏（L9774 起）的立论写在注释里：「**只在同向听档内比**」，判据是
`r['shanten_change'] == _g1['shanten_change']`。

但 `shanten_change` 在开局根本不是向听差 —— L7178
`fast_shanten_mode = (base_shanten >= 3)`，fast 分支（L7548-7556）算的是

    new_shanten = max(2, 5 - _count_blocks(等效牌组))

`_count_blocks` 是**搭子组数**，13 个候选几乎恒等 ⇒ `shanten_change` 对
全员取同一个值 ⇒ 那道闸门等于不存在，护栏退化成「无条件取 raw 进张最大」。

而 raw 进张在真向听变差时**反而更大**（L7569 注释自己写了这个陷阱，
并用 `shanten_change <= 0` 把 `ukeire_loss_rate` 挡掉了 —— 但没管到护栏）。
于是护栏会主动挑「把牌打烂、进张数字变漂亮」的候选：
拆雀头、拆完成顺子都会被选中，还会报「进张多了 26%」。

这就是「开局打 7筒 / 拆顺子打 1万」的机制。

## 修法（r57.42）

每个候选多存一份 `exact_shanten_after`（精确向听，`_open_hand_shanten`，
实测 0.08ms/次、带缓存），护栏分档改用它。**不参与打分**，打分仍读
`shanten_change`，所以除护栏外的行为零变化。

## 断言

  T1 现场前提：开局 base_shanten>=3 ⇒ 走 fast 分支
  T2 fast 分支下 13 个候选的 `shanten_change` 恒等（旧判据是恒等式）
  T3 旧判据（按 shanten_change 分档）会选中「真向听变差」的候选
  T4 新判据（按 exact_shanten_after 分档）不再跨档，且仍取同档最优
  T5 新判据不会把护栏改废：同档内差 >20% 仍然必须触发
  T6 源码必须真的把 `exact_shanten_after` 写进结果字典并被护栏读到

用法: python probe_r5742_ukeire_guard_tier.py
"""
import importlib
import os
import sys
from collections import Counter

SRC = '日麻记牌器增强版.py'
PROJ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FAILS = []
RATIO = 0.80   # 与 UKEIRE_BUDGET_RATIO 一致


def ck(name, cond, detail=''):
    if cond:
        print(f'  PASS {name}')
    else:
        print(f'  FAIL {name}  {detail}')
        FAILS.append(name)


def build_instance(mod):
    gui_class = None
    for name in dir(mod):
        obj = getattr(mod, name)
        if isinstance(obj, type) and hasattr(obj, '_open_hand_yaku_routes'):
            gui_class = obj
            break
    if gui_class is None:
        raise RuntimeError('找不到 GUI 类')
    inst = gui_class.__new__(gui_class)

    import tkinter as tk
    inst.root = tk.Tk()
    inst.root.withdraw()

    class MockTM:
        def get_my_position(self):
            return 'south'

        def get_relative_positions(self):
            return {'self': 'south', 'next': 'west',
                    'opposite': 'north', 'prev': 'east'}

    inst.turn_manager = MockTM()
    inst.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.round_wind_var = tk.StringVar(value='东')
    inst.player_wind_var = tk.StringVar(value='南')
    inst.is_dealer_var = tk.BooleanVar(value=False)
    inst.riichi_players = set()
    inst.is_sanma = False
    inst.player_count = 4
    inst._my_zhenting = False
    inst._server_tingpais = []
    inst.current_dora_indicators = []
    inst._auto_play_enabled = False
    inst._opp_tsumogiri = {}
    inst._riichi_turn = {}
    inst._shanten_cache = {}
    inst._one_step_cache = {}
    inst._win_tiles_cache = {}
    inst._advance_count_cache = {}
    try:
        mod.auto_diag = lambda *a, **k: None
    except Exception:
        pass
    inst._update_work_log = lambda *a, **k: None
    return inst


HONOR = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}


def H(mod, spec):
    """'123m 55p 789s 中中z 东z' -> tile list（字牌用汉字 + z 后缀）"""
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
    cnt = Counter((t.suit, t.value) for t in tiles)
    parts = []
    for s, tag in (('man', 'm'), ('pin', 'p'), ('sou', 's'), ('honor', 'z')):
        row = ''.join('%d%s' % (v, tag) for (su, v), n in sorted(cnt.items())
                      if su == s for _ in range(n))
        if row:
            parts.append(row)
    return ' '.join(parts)


def simulate(inst, hand, melds=None):
    """复刻 L7541-7566 + r57.42 的逐候选计算（不含打分）"""
    melds = melds or []
    meld_exp = []
    for m in melds:
        meld_exp.extend(m)
    base_shanten = inst._open_hand_shanten(hand, melds)
    fast = base_shanten >= 3
    rows = []
    for tile in sorted(set(hand), key=lambda t: (t.suit, t.value)):
        sim = list(hand)
        sim.remove(tile)
        equiv = sim + meld_exp
        if fast:
            new_sh = max(2, 5 - inst._count_blocks(equiv, Counter(equiv)))
        else:
            new_sh = inst._open_hand_shanten(sim, melds)
        exact_after = (inst._open_hand_shanten(sim, melds) if fast
                       else new_sh)
        rows.append({
            'tile': tile,
            'fast_delta': new_sh - base_shanten,
            'exact_after': exact_after,
            'ukeire': inst._count_ukeire(sim, Counter(), meld_exp),
        })
    return base_shanten, fast, rows


def pick_old(rows, top1):
    """旧判据：同 shanten_change 里取 new_ukeire 最大"""
    g_sh = top1['fast_delta']
    same = [r for r in rows if r['fast_delta'] == g_sh and r['ukeire'] > 0]
    if not same:
        return None
    best = max(same, key=lambda r: r['ukeire'])
    if best['ukeire'] > top1['ukeire'] and \
            top1['ukeire'] < RATIO * best['ukeire']:
        return best
    return None


def pick_new(rows, top1):
    """新判据（r57.42）：同 exact_shanten_after 里取 new_ukeire 最大"""
    tier = top1['exact_after']
    same = [r for r in rows
            if r['exact_after'] == tier and r['ukeire'] > 0]
    if not same:
        return None
    best = max(same, key=lambda r: r['ukeire'])
    if best['ukeire'] > top1['ukeire'] and \
            top1['ukeire'] < RATIO * best['ukeire']:
        return best
    return None


def dump(rows, base_shanten):
    print('      %-4s %-9s %-9s %-7s %s'
          % ('tile', 'fastΔ', '精确向听', '进张', '真向听Δ'))
    for r in sorted(rows, key=lambda x: -x['ukeire']):
        print('      %-4s %-9d %-9d %-7d %+d'
              % (str(r['tile']), r['fast_delta'], r['exact_after'],
                 r['ukeire'], r['exact_after'] - base_shanten))


def main():
    sys.path.insert(0, PROJ)
    mod = importlib.import_module(SRC[:-3])
    inst = build_instance(mod)

    # 两个「旧判据会拆牌」的实测手牌（seed 搜索所得，均为 3-4 向听开局）
    cases = [
        ('H1 拆雀头', '东北中z 1m 4m 8m 33p 567899s'),
        ('H2 拆雀头', '西中z 1m 55m 7m 99m 46p 1577s'),
    ]
    # 修法不能把护栏改废：同档内差 >20% 必须仍然触发
    pos = ('H3 正例', '西白发z 1m 4578p 146789s')

    for title, spec in cases:
        hand = H(mod, spec)
        if len(hand) != 14:
            ck('%s 手牌 14 张' % title, False, 'len=%d' % len(hand))
            continue
        print('\n===== %s  %s' % (title, show(hand)))
        base, fast, rows = simulate(inst, hand)
        dump(rows, base)

        print('[T1] 现场前提：base_shanten>=3 ⇒ 走 fast 分支')
        ck('%s T1 base>=3' % title, base >= 3, 'base=%d' % base)
        ck('%s T1b fast=True' % title, fast is True, 'fast=%r' % fast)

        print('[T2] 旧判据的分档键是否恒等')
        deltas = set(r['fast_delta'] for r in rows)
        print('      fastΔ 取值集合 = %r（候选 %d 个）'
              % (sorted(deltas), len(rows)))
        ck('%s T2 fastΔ 全员相同（旧闸门=恒等式）' % title,
           len(deltas) == 1, 'deltas=%r' % sorted(deltas))

        # Top1 取「最差的那张」来模拟评分模块把它排第一的情形
        worst = min(rows, key=lambda r: (r['ukeire'], str(r['tile'])))
        print('[T3] 旧判据：Top1=%s（进张 %d）' % (worst['tile'],
                                                  worst['ukeire']))
        old = pick_old(rows, worst)
        if old:
            print('      旧 → %s（进张 %d，真向听 %d→%d）'
                  % (old['tile'], old['ukeire'], base, old['exact_after']))
            ck('%s T3 旧判据确实跨档（真向听变差）' % title,
               old['exact_after'] > base,
               'exact_after=%d base=%d' % (old['exact_after'], base))
        else:
            ck('%s T3 旧判据会触发覆盖' % title, False, '未触发')

        print('[T4] 新判据：同一 Top1')
        new = pick_new(rows, worst)
        if new:
            print('      新 → %s（进张 %d，真向听 %d→%d）'
                  % (new['tile'], new['ukeire'], base, new['exact_after']))
        else:
            print('      新 → 不覆盖（同档里没有进张多 20% 的候选）')
        same_tier_best = max([r for r in rows if r['exact_after'] ==
                              worst['exact_after']],
                             key=lambda r: r['ukeire'])
        ck('%s T4a 新判据绝不跨档' % title,
           new is None or new['exact_after'] == worst['exact_after'],
           'new=%r' % (new and new['exact_after']))
        ck('%s T4b 新判据仍取到同档最优进张' % title,
           new is None or new['ukeire'] == same_tier_best['ukeire'],
           'new_uk=%r best_uk=%d' % (new and new['ukeire'],
                                     same_tier_best['ukeire']))

    # ---------- T5 正例：护栏必须仍然会触发 ----------
    print('\n===== %s  %s' % (pos[0], show(H(mod, pos[1]))))
    hand = H(mod, pos[1])
    base, fast, rows = simulate(inst, hand)
    dump(rows, base)
    tiers = {}
    for r in rows:
        tiers.setdefault(r['exact_after'], []).append(r)
    hit = None
    for tier, lst in tiers.items():
        if len(lst) < 2:
            continue
        mx = max(lst, key=lambda r: r['ukeire'])
        mn = min(lst, key=lambda r: r['ukeire'])
        if mn['ukeire'] > 0 and mx['ukeire'] >= mn['ukeire'] / RATIO:
            hit = (tier, mn, mx)
            break
    if hit:
        tier, mn, mx = hit
        print('      同档 tier=%d: 最差 %s(%d) vs 最优 %s(%d)，差 %.0f%%'
              % (tier, mn['tile'], mn['ukeire'], mx['tile'], mx['ukeire'],
                 (1 - mn['ukeire'] / mx['ukeire']) * 100))
        got = pick_new(rows, mn)
        ck('T5a 新判据在同档差 >20% 时仍然触发', got is not None)
        ck('T5b 触发后取的是同档最优', got is not None and
           got['tile'] == mx['tile'], 'got=%r' % (got and str(got['tile'])))
    else:
        ck('T5 找到同档差 >20% 的正例', False, '未找到')

    # ---------- T6 源码接线 ----------
    print('\n[T6] 源码接线：结果字典带 exact_shanten_after，护栏读它')
    src = open(os.path.join(PROJ, SRC), encoding='utf-8').read()
    ck("T6a 结果字典写入 'exact_shanten_after'",
       "'exact_shanten_after': exact_shanten_after," in src)
    ck('T6b 护栏按 exact_shanten_after 分档',
       "r.get('exact_shanten_after') == _g_tier" in src)
    ck('T6c 保留旧判据兜底（字段缺失时）',
       '_g_tier is None' in src)
    ck('T6d 跨档被拦下时留痕',
       '拦下跨档候选' in src)

    print('\n==== %s ====' % ('全部通过' if not FAILS
                              else 'FAIL: %d 项 → %s' % (len(FAILS), FAILS)))
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
