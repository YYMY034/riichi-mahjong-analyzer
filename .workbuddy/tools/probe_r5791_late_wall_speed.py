# -*- coding: utf-8 -*-
"""r57.91 探针：晚盘听牌速度判据，真的能纠正「保向听保到摸不到」吗？

用户 2026-11-01 实盘质疑（08:22:20，余牌 23）：
  手牌 13446m 23479p 456s 2z（南）
    · 打 南（危险 0）⇒ 1 向听，进张只有 6 张（13m + 79p 双嵌张）
    · 打 9筒（危险 0）⇒ 2 向听，进张 38 张
  引擎打 南，理由「摸切：刚摸的南对手牌没帮助（进张仍6张）」。
  两张危险度都是 0 ⇒ 纯粹速度取舍。独立向听器复算：南≈31%、9筒≈49%。

断言：
  A. DP 概率模型自洽（边界/单调）
  B1 实锤局：余牌 23 时必须把 9筒 顶到 Top1（南 退到第 2）
  B2 反向控制：余牌 60（早盘）时**一位不动**
  B3 安全边界：挑战者危险度越过守门线 ⇒ 不换
  B4 安全边界：副露手（is_open_hand）⇒ 不换
  B5 安全边界：Top1 是主动弃和（fold_mode）⇒ 不换
  B6 增益不足：两张概率接近 ⇒ 不换
  C1 开关：ZSMJ_LATE_WALL_SPEED=0 时可复现旧行为

用法: python .workbuddy/tools/probe_r5791_late_wall_speed.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.chdir(PROJ)
sys.stdout.reconfigure(encoding='utf-8')

os.environ['ZSMJ_NO_LOCK'] = '1'

import bb_sim2  # noqa: E402

mod = bb_sim2.load_mod(None)
CLS = mod.CompleteMahjongRecordEnhancedGUI
FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print('  ✅ %s %s' % (name, detail))
    else:
        print('  ❌ %s %s' % (name, detail))
        FAILS.append(name)


def bare():
    """不跑 GUI 初始化，只借方法。"""
    return CLS.__new__(CLS)


def cand(tile, sh, uk, danger=0):
    return {'tile': tile, 'exact_shanten_after': sh, 'new_ukeire': uk,
            'danger_score': danger, 'opp_danger': {}, 'total_score': 0,
            'reasons': [], 'shanten_change': 0}


# 场上已见牌（舍牌+副露）—— 与 08:22:20 那局同量级：47 张。
# ⇒ 未见面 = 136 - 14(我手牌) - 47 = 75 张，这才是真实分母。
KNOWN = {'seen': 47}


def run(results, top_idx, tiles_left, is_open_hand=False, apply_thr=6,
        known_ct=None):
    """跑一次判据，返回 (是否换位, 新的 Top1 名字)。"""
    obj = bare()
    top = list(results[top_idx:top_idx + 1])
    changed = obj._apply_late_wall_speed(
        results, top, tiles_left=tiles_left, is_open_hand=is_open_hand,
        apply_thr=apply_thr, riichi_now=False,
        known_ct=known_ct or KNOWN)
    return changed, str(top[0].get('tile'))


def main():
    print('=' * 76)
    print('r57.91 晚盘听牌速度判据 探针')
    print('=' * 76)

    obj = bare()

    # ── A. DP 模型 ─────────────────────────────────────────────
    print('\nA. 到听牌概率 DP')
    p_tenpai_0 = obj._late_p_tenpai(0, 10, 5, 75)
    ck('A1 已听牌 ⇒ 1.0', abs(p_tenpai_0 - 1.0) < 1e-9, '%.3f' % p_tenpai_0)
    p0 = obj._late_p_tenpai(1, 15, 0, 75)
    ck('A2 没摸牌机会 ⇒ 0', p0 == 0.0, '%.3f' % p0)
    a = obj._late_p_tenpai(1, 6, 5, 75)
    b = obj._late_p_tenpai(1, 38, 5, 75)
    ck('A3 同向听：进张多 ⇒ 概率高', b > a, '6张%.0f%% < 38张%.0f%%' % (100 * a, 100 * b))
    c = obj._late_p_tenpai(2, 38, 5, 75)
    ck('A4 实锤局：2向38张 快过 1向6张', c > a,
       '2向38张 %.0f%% > 1向6张 %.0f%%' % (100 * c, 100 * a))
    d = obj._late_p_tenpai(1, 15, 5, 75)
    e = obj._late_p_tenpai(1, 15, 1, 75)
    ck('A5 摸牌次数多 ⇒ 概率高', d > e, '5摸%.0f%% > 1摸%.0f%%' % (100 * d, 100 * e))

    # ── B1. 实锤局：余牌 23 ─────────────────────────────────────
    print('\nB1 实锤局（08:22:20，余牌 23）：南(1向6张) vs 9筒(2向38张)')
    rs = [cand('南', 1, 6, 0), cand('9筒', 2, 38, 0), cand('2筒', 2, 32, 0)]
    ch, top = run(rs, 0, 23)
    ck('B1a 换位发生了', ch is True)
    ck('B1b Top1 变成 9筒', top == '9筒', '实际 %s' % top)
    ck('B1c 南 退到第 2', str(rs[1].get('tile')) == '南',
       '实际 %s' % rs[1].get('tile'))
    ck('B1d 换位理由写进了 reasons',
       any('牌山只剩 23 张' in s for s in rs[0].get('reasons') or []),
       str((rs[0].get('reasons') or [''])[:1]))

    # ── B2. 早盘不干预 ─────────────────────────────────────────
    print('\nB2 反向控制：同样的牌，余牌 60（早盘）')
    rs2 = [cand('南', 1, 6, 0), cand('9筒', 2, 38, 0)]
    ch2, top2 = run(rs2, 0, 60)
    ck('B2a 不换位', ch2 is False)
    ck('B2b Top1 仍是 南', top2 == '南', '实际 %s' % top2)

    # ── B3. 挑战者越守门线 ─────────────────────────────────────
    print('\nB3 安全边界：9筒 危险度 8 >= 守门线 6 ⇒ 不许顶上来')
    rs3 = [cand('南', 1, 6, 0), cand('9筒', 2, 38, 8)]
    ch3, top3 = run(rs3, 0, 23, apply_thr=6)
    ck('B3a 不换位', ch3 is False)
    ck('B3b Top1 仍是 南', top3 == '南', '实际 %s' % top3)

    # ── B4. 副露手 ─────────────────────────────────────────────
    print('\nB4 安全边界：副露手 ⇒ 不动（怕副露后无役）')
    rs4 = [cand('南', 1, 6, 0), cand('9筒', 2, 38, 0)]
    ch4, top4 = run(rs4, 0, 23, is_open_hand=True)
    ck('B4a 不换位', ch4 is False)
    ck('B4b Top1 仍是 南', top4 == '南', '实际 %s' % top4)

    # ── B5. 主动弃和 ───────────────────────────────────────────
    print('\nB5 安全边界：Top1 是主动弃和 ⇒ 不动')
    _t = cand('南', 1, 6, 0)
    _t['fold_mode'] = True
    rs5 = [_t, cand('9筒', 2, 38, 0)]
    ch5, top5 = run(rs5, 0, 23)
    ck('B5a 不换位', ch5 is False)
    ck('B5b Top1 仍是 南', top5 == '南', '实际 %s' % top5)

    # ── B6. 增益不足 ───────────────────────────────────────────
    print('\nB6 增益不足：1向15张 vs 1向14张 ⇒ 不动')
    rs6 = [cand('5万', 1, 15, 0), cand('5筒', 1, 14, 0)]
    ch6, top6 = run(rs6, 0, 23)
    ck('B6a 不换位', ch6 is False)
    ck('B6b Top1 仍是 5万', top6 == '5万', '实际 %s' % top6)

    # ── C1. 开关 ───────────────────────────────────────────────
    print('\nC1 开关：ZSMJ_LATE_WALL_SPEED=0')
    mod.LATE_WALL_SPEED_GUARD = False
    rs7 = [cand('南', 1, 6, 0), cand('9筒', 2, 38, 0)]
    ch7, top7 = run(rs7, 0, 23)
    ck('C1a 关闭后不换位', ch7 is False)
    ck('C1b Top1 仍是 南', top7 == '南', '实际 %s' % top7)
    mod.LATE_WALL_SPEED_GUARD = True

    print('\n' + '=' * 76)
    if FAILS:
        print('❌ %d 项失败：%s' % (len(FAILS), ', '.join(FAILS)))
        return 1
    print('✅ 全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
