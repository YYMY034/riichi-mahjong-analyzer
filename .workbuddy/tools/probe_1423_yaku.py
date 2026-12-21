# -*- coding: utf-8 -*-
"""实证 2026-10-27 14:23 那手「1筒有役 / 4筒无役」的混合役听牌。

手牌（从 replay + auto_debug 重建，见 diag_1423_hand.py）：
  副露: 789m, 789s
  暗手: 1p 1p 2p 3p 1s 2s 3s        (13 张等效)
  待牌: 1p, 4p

麻将事实（待验证）：
  和 1p → 123p + 11p(雀头) + 123s + 789m + 789s
         全部面子含幺九、且无字牌 ⇒ 純全帯幺九（有役）
  和 4p → 234p + 11p(雀头) + 123s + 789m + 789s
         234p 不含幺九 ⇒ 純全帯幺九断
         平和需要門前，本手已 2 副露 ⇒ 平和不成立 ⇒ 无役

若本脚本输出「4p 也有役」，则证明 _any_win_yaku_direct 的
is_menzen=True 硬编码把副露手洗白成门清（bug 2）。
"""
import sys, os, io, traceback

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')


def build():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'mjmod', os.path.join(ROOT, '日麻记牌器增强版.py'))
    m = importlib.util.module_from_spec(spec)
    # 不执行 GUI 主循环：只取类定义。主程序 __main__ 守卫需确认。
    spec.loader.exec_module(m)
    return m


def main():
    m = build()
    T = m.MahjongTile
    Y = m.YakuAnalyzer
    print('MahjongTile / YakuAnalyzer 取到 ✓')

    # 13 张等效手牌
    hand13 = [T('pin', 1), T('pin', 1), T('pin', 2), T('pin', 3),
              T('sou', 1), T('sou', 2), T('sou', 3),
              T('man', 7), T('man', 8), T('man', 9),
              T('sou', 7), T('sou', 8), T('sou', 9)]
    assert len(hand13) == 13

    for wt, tag in ((T('pin', 1), '1筒'), (T('pin', 4), '4筒')):
        print('\n===== 和牌张 %s =====' % tag)
        for menzen in (True, False):
            try:
                ys = Y.analyze_yaku(
                    list(hand13) + [wt], winning_tile=wt,
                    is_menzen=menzen, is_richi=False,
                    round_wind=None, seat_wind=None, is_sanma=False)
                print('  is_menzen=%-5s ⇒ %s' % (menzen, ys))
            except Exception:
                traceback.print_exc()


if __name__ == '__main__':
    main()
