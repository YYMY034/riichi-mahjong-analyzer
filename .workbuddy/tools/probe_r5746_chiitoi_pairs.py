# -*- coding: utf-8 -*-
"""r57.46 探针：七对子保护的「对子」口径（刻子该不该算一对）

## 背景

r57.8 的判据用 `c >= 2` 数对子 ⇒ **刻子被算成一对**：

```python
_ct_pairs = sum(1 for c in _hc_ct.values() if c >= 2)
_chiitoi_voided = bool(_menzen_ct and _ct_pairs >= 4 and _ct_breaks)
```

`111m 222p 33s 44s 567s`（2 对 + 2 刻子）被数成「4 对」⇒ 碰牌被拦。
但这手牌：
  · 七对子实际 **3 向听**（还得摸 5s/6s/7s 三张**不同的**牌，
    同时把两个刻子各打掉一张）
  · 它恰恰是**对对和**的形，碰了正好
⇒ 拦错方向（拦住该碰的牌）。

同一份代码的注释声称"与 `_pair_structure_score` 同源、都用 c>=2"，
但那个函数**全文件不存在**；出牌链 L6908 实际用的是 `c == 2`。

## 修法（`CHIITOI_GUARD_EXACT_PAIRS`）

门槛改成双条件：**真对子（c==2）≥ 3 且 含刻子（c>=2）≥ 4**。

## 断言

  T1 常量存在且默认 True；判据里真的引用它（不是只定义不用）
  T2 纯逻辑：4 种典型牌型 × 新旧口径，逐项对照
  T3 端到端（走真 `_meld_yaku_tips`）：2 对+2 刻 新口径不再出「七对子作废」
  T4 端到端反向防呆：4 个真对子 新口径**仍然**出「七对子作废」
  T5 端到端：3 对+1 刻 新口径仍然拦（七对子 3 向听，还有戏）
  T6 文案不再谎报向听（`111m 22m 33p 44p` 不能报「4 对·2 向听」）

用法: python probe_r5746_chiitoi_pairs.py
"""
import os
import re
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
SRC = '日麻记牌器增强版.py'
FAILS = []

HONOR = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}


def ck(name, cond, detail=''):
    if cond:
        print(f'  PASS {name}')
    else:
        print(f'  FAIL {name}  {detail}')
        FAILS.append(name)


_SMAP = {'m': 'man', 'p': 'pin', 's': 'sou'}
# `111m` = 1m×3；`7z7z7z` = 7z×3；`123m` = 1m/2m/3m。字牌用数字：东=1…中=7。
_PAT = re.compile(r'(\d+)([mpsz])')


def H(mod, spec):
    out = []
    for digits, s in _PAT.findall(spec):
        for ch in digits:
            out.append(mod.MahjongTile(_SMAP.get(s, 'honor'), int(ch)))
    return out


def tile_of(mod, spec):
    """'3s' / '7z' -> MahjongTile"""
    digits, s = _PAT.findall(spec)[0]
    return mod.MahjongTile(_SMAP.get(s, 'honor'), int(digits[0]))


def counts(tiles):
    return Counter((t.suit, t.value) for t in tiles)


def old_gate(hand, tile, breaks_ok=True):
    c = counts(hand)
    return sum(1 for v in c.values() if v >= 2) >= 4


def new_gate(hand, tile, breaks_ok=True):
    c = counts(hand)
    ge2 = sum(1 for v in c.values() if v >= 2)
    eq2 = sum(1 for v in c.values() if v == 2)
    return (eq2 >= 3 and ge2 >= 4)


# 场景表：(名字, 手牌 13 张, 要碰的牌, 旧口径该不该拦, 新口径该不该拦)
#
# ★必须带一个成立役（中中中）★ 否则 `_meld_yaku_tips` 会在
# `if after['dead']: ... return tips`（L4765）就返回 ❌「副露后无役」，
# 根本走不到七对子那一段 —— 那样测的是别的东西。
CASES = [
    ('4 个真对子',    '11m 22m 33p 44p 5s 6s 7z7z7z',  '1m', True,  True),
    ('3 对 + 1 刻子', '111m 22m 33p 44p 5s 7z7z7z',    '2m', True,  True),
    ('2 对 + 2 刻子', '111m 222p 33s 44s 7z7z7z',      '3s', True,  False),
    ('5 个真对子',    '11m 22m 33p 44p 55s 7z7z7z',    '1m', True,  True),
]


def t1_static():
    print('\n[T1] 静态：常量 + 判据接线')
    src = open(os.path.join(PROJ, SRC), encoding='utf-8').read()
    m = re.search(r'^CHIITOI_GUARD_EXACT_PAIRS\s*=\s*(\w+)', src, re.M)
    ck('T1.1 常量已定义且默认 True', bool(m) and m.group(1) == 'True',
       'm=%r' % (m.group(0) if m else None))
    ck('T1.2 判据里真的引用它（不是只定义不用）',
       src.count('CHIITOI_GUARD_EXACT_PAIRS') >= 3,
       '出现 %d 次' % src.count('CHIITOI_GUARD_EXACT_PAIRS'))
    # 新口径的两个条件必须在同一行附近
    ck('T1.3 双条件写在同一处',
       bool(re.search(r'_ct_ok\s*=\s*\(_ct_true\s*>=\s*3\s*and\s*'
                      r'_ct_pairs\s*>=\s*4\)', src)),
       '未找到 `_ct_ok = (_ct_true >= 3 and _ct_pairs >= 4)`')
    ck('T1.4 文案改用真对子数（不再谎报向听）',
       '_ct_show = _ct_true if CHIITOI_GUARD_EXACT_PAIRS' in src,
       '未找到 _ct_show 定义')
    ck('T1.5 旧口径仍可一键退回',
       bool(re.search(r'else:\s*\n\s*_ct_ok\s*=\s*\(_ct_pairs\s*>=\s*4\)', src)),
       '未找到 else 分支')


def t2_logic(mod):
    print('\n[T2] 纯逻辑：5 种牌型 × 新旧口径')
    for name, spec, tk, exp_old, exp_new in CASES:
        hand = H(mod, spec)
        c = counts(hand)
        ge2 = sum(1 for v in c.values() if v >= 2)
        eq2 = sum(1 for v in c.values() if v == 2)
        o = old_gate(hand, tile_of(mod, tk))
        n = new_gate(hand, tile_of(mod, tk))
        print('  %-16s %-30s c>=2=%d c==2=%d  旧=%-5s 新=%-5s'
              % (name, spec, ge2, eq2, o, n))
        ck('T2.%s 张数 13' % name, len(hand) == 13, '实际 %d' % len(hand))
        ck('T2.%s 旧口径=%s' % (name, exp_old), o == exp_old, '实际 %r' % o)
        ck('T2.%s 新口径=%s' % (name, exp_new), n == exp_new, '实际 %r' % n)


def make_app(mod):
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    inst = GUI.__new__(GUI)
    for a, v in [('_shanten_cache', {}), ('_one_step_cache', {}),
                 ('_win_tiles_cache', {}), ('_advance_count_cache', {}),
                 ('is_sanma', False), ('player_count', 4),
                 ('_opp_tsumogiri', {}), ('_my_recent_discards', []),
                 ('player_melds', {}), ('player_hands', {}),
                 ('public_discards', {}), ('current_dora_indicators', [])]:
        setattr(inst, a, v)

    class _TM:
        """最小 turn_manager：`_meld_yaku_tips` 只用到 get_my_position()。"""

        def get_my_position(self):
            return 'east'

        def get_my_wind(self):
            return '东'

    inst.turn_manager = _TM()
    return inst


def call_tips(inst, mod, spec, tk):
    hand = H(mod, spec)
    tile = tile_of(mod, tk)
    try:
        tips = inst._meld_yaku_tips(hand, [], tile, 'pon')
    except Exception as e:
        import traceback
        traceback.print_exc()
        return None, 'EXC:%r' % (e,)
    return list(tips or []), ''


def has_chiitoi(tips):
    """出现「七对子」提示即可 —— 判据**触发**了。
    力度分两档（📌 放行 / ⚠️ 拦截），这里只问判据有没有触发。"""
    return any('七对子' in str(t) for t in tips)


def t3_e2e(mod, inst):
    print('\n[T3] 端到端：2 对 + 2 刻子（对对和形）新口径彻底不触发')
    for flag, expect in ((False, True), (True, False)):
        mod.CHIITOI_GUARD_EXACT_PAIRS = flag
        tips, err = call_tips(inst, mod, '111m 222p 33s 44s 7z7z7z', '3s')
        if tips is None:
            ck('T3 口径=%s 调用成功' % flag, False, err)
            continue
        got = has_chiitoi(tips)
        print('  口径=%-5s 触发七对子作废=%s' % (flag, got))
        for t in tips:
            if '七对子' in str(t):
                print('     %s' % t)
        ck('T3 口径=%s 期望触发=%s' % (flag, expect), got == expect,
           'tips=%r' % [t for t in tips if '七对子' in str(t)])


def t4_e2e(mod, inst):
    print('\n[T4] 端到端反向防呆：4 个真对子 新口径**仍然**拦')
    mod.CHIITOI_GUARD_EXACT_PAIRS = True
    tips, err = call_tips(inst, mod, '11m 22m 33p 44p 5s 6s 7z7z7z', '1m')
    if tips is None:
        ck('T4 调用成功', False, err)
        return
    got = has_chiitoi(tips)
    print('  触发=%s' % got)
    for t in tips:
        if '七对子' in str(t):
            print('     %s' % t)
    ck('T4 真 4 对仍然拦（不能一刀切放宽）', got,
       'tips=%r' % [t for t in tips if '七对子' in str(t)])


def t5_e2e(mod, inst):
    print('\n[T5] 端到端：3 对 + 1 刻子 新口径仍然触发（没被一刀切放宽）')
    mod.CHIITOI_GUARD_EXACT_PAIRS = True
    tips, err = call_tips(inst, mod, '111m 22m 33p 44p 5s 7z7z7z', '2m')
    if tips is None:
        ck('T5 调用成功', False, err)
        return
    got = has_chiitoi(tips)
    print('  触发=%s' % got)
    for t in tips:
        if '七对子' in str(t):
            print('     %s' % t)
    ck('T5 3 对 + 1 刻仍然触发', got,
       'tips=%r' % [t for t in tips if '七对子' in str(t)])


def t6_text(mod, inst):
    print('\n[T6] 文案不谎报向听')
    mod.CHIITOI_GUARD_EXACT_PAIRS = True
    tips, err = call_tips(inst, mod, '111m 22m 33p 44p 5s 7z7z7z', '2m')
    if tips is None:
        ck('T6 调用成功', False, err)
        return
    line = ''.join(str(t) for t in tips if '七对子' in str(t))
    print('  %s' % line)
    # 3 个真对子 ⇒ 6-3 = 3 向听；绝不能出现「4 对」或「2 向听」
    ck('T6.1 不报「门清4对」', '门清4对' not in line, line)
    ck('T6.2 不报「2向听」', '2向听' not in line, line)
    ck('T6.3 报的是「门清3对（3向听）」',
       '门清3对' in line and '3向听' in line, line)


def verdict_of(inst, tips, action='pon'):
    try:
        return str(inst._meld_verdict(tips, action) or '').strip()
    except Exception as e:
        return 'EXC:%r' % (e,)


def t7_real_sample(mod, inst):
    """★真实样本★ 刻子充数 ⇒ 多出一条**假的**理由，但不改变裁决。

    样本由随机搜索得到（`ge2>=4 且 eq2<3 且碰了不提速`，约 47000 手里才 5 个）：

        `2m2m5m6m8m8m8m9m9m9m2p2p3s` 碰 8m
        c>=2 = 4（2m 8m 9m 2p）  c==2 = 2（2m 2p）

    旧口径报「门清4对（2向听）」——**实际只有 2 个真对子**，七对子差 4 对。
    新口径不再报这条。

    ⚠️ 但两者裁决**相同**（都是 ⚠️谨慎，因为终盘无役 + 只有远景役路）：
    这说明本次修复是「去掉一条错误理由」，**不是放宽拦截** ⇒ 风险极低。
    这也是为什么它跑不出 A/B 差异 —— 见报告。
    """
    print('\n[T7] ★真实样本★ 刻子充数：去掉假理由，不改变裁决')
    spec, tk = '2m2m5m6m8m8m8m9m9m9m2p2p3s', '8m'
    hand = H(mod, spec)
    out = {}
    for flag in (False, True):
        mod.CHIITOI_GUARD_EXACT_PAIRS = flag
        try:
            tips = inst._meld_yaku_tips(hand, [], tile_of(mod, tk), 'pon')
        except Exception as e:
            ck('T7 口径=%s 调用成功' % flag, False, '%r' % (e,))
            return
        tips = list(tips or [])
        v = verdict_of(inst, tips)
        q = [t for t in tips if '七对子' in str(t)]
        out[flag] = (v, q)
        print('  口径=%-5s 裁决=%-8s 七对子条=%s'
              % (flag, v or '(中性)', (str(q[0])[:60] if q else '(无)')))
    ck('T7.1 旧口径有七对子提示', bool(out[False][1]), '%r' % (out[False],))
    ck('T7.2 新口径没有七对子提示', not out[True][1], '%r' % (out[True],))
    ck('T7.3 两者裁决相同（只去理由，不放宽拦截）',
       out[False][0] == out[True][0],
       'old=%r new=%r' % (out[False][0], out[True][0]))
    ck('T7.4 旧口径的「4对」是假的（实际 c==2 只有 2）',
       '门清4对' in str(out[False][1][0]) if out[False][1] else False,
       '%r' % (out[False][1][:1],))


def main():
    sys.path.insert(0, PROJ)
    sys.path.insert(0, HERE)
    t1_static()

    import bb_sim2 as S
    mod = S.load_mod()

    t2_logic(mod)

    inst = make_app(mod)
    t3_e2e(mod, inst)
    t4_e2e(mod, inst)
    t5_e2e(mod, inst)
    t6_text(mod, inst)
    t7_real_sample(mod, inst)

    mod.CHIITOI_GUARD_EXACT_PAIRS = True
    print('\n==== %s ====' % ('全部通过' if not FAILS
                              else 'FAIL: %d 项 → %s' % (len(FAILS), FAILS)))
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
