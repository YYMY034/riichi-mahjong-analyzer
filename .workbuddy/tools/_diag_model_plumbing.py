# -*- coding: utf-8 -*-
"""测具自检：`model` 字典到底有没有真的进到算法里。

★为什么必须做★ bb_arena 的 A/A 空检验只能证明"赛制对称"，
  **不能**证明"参数注入通道是通的"。A/A 天然 Δ=0，一条断掉的水管
  也能通过 A/A。r57.63 实测 `UKEIRE_BUDGET_GUARD=False` 跑 400 seed
  得到 Δ 全 +0 —— 这个结果有两种解释，必须先分开：
    (a) 这条常量对决策没有影响（真结论）
    (b) 常量压根没写进被测模块（测具坏了，得到的是假结论）
  判据：**同一手牌、同一公开信息，只换 model，决策/诊断必须变**。

用法：python _diag_model_plumbing.py
"""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding='utf-8')

import bb_sim2 as S
import bb_selfplay as SP

MOD = None


def ensure():
    global MOD
    if MOD is None:
        MOD = S.load_mod()
        SP.set_mod(MOD)
    return MOD


def main():
    mod = ensure()
    print('模块: %s' % getattr(mod, '__name__', '?'))
    # ★必须用同一个 GUI 类★ bb_arena 用的是 CompleteMahjongRecordEnhancedGUI；
    # MajsoulMiniOverlay 的 __init__ 要 parent_root，签名不同。
    bb = S.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
    try:
        # ── ① 通道自检：随便换一个必然影响排序的常量，看 decide 有没有变 ──
        #   `_EV_CEIL` 直接把 EV 项压成 0 ⇒ 只要 EV 参与过决策，结果就会变。
        #   这里用"S 家视角的同一手牌"跑两次，只差 model。
        hand = [S._MK('man', 1), S._MK('man', 2), S._MK('man', 3),
                S._MK('pin', 4), S._MK('pin', 5), S._MK('pin', 6),
                S._MK('sou', 7), S._MK('sou', 8), S._MK('sou', 9),
                S._MK('honor', 1), S._MK('honor', 1),
                S._MK('honor', 5), S._MK('honor', 5)]
        pd = {s: [] for s in SP.SEATS}
        ml = {s: [] for s in SP.SEATS}

        def ask(model):
            return bb.decide(hand, pd, ml, None, [], False, '东', 'south',
                             model=model)

        ck = []

        def chk(name, cond, extra=''):
            ck.append((name, cond))
            print('  %s  %s%s' % ('PASS' if cond else 'FAIL', name,
                                  ('  [%s]' % extra) if extra else ''))

        base_best, base_v, base_diag = ask({})
        print('  基线决策 = %r  诊断 %d 条' % (base_best, len(base_diag)))

        # 目标常量：UKEIRE_BUDGET_GUARD。它控制 L10526 整段护栏。
        # 先确认这个常量真的存在于模块（不存在则 _apply_model 会静默跳过）
        chk('① 模块里存在 UKEIRE_BUDGET_GUARD', hasattr(mod, 'UKEIRE_BUDGET_GUARD'),
            '值=%r' % getattr(mod, 'UKEIRE_BUDGET_GUARD', '缺失'))

        # 直接验证 _apply_model 的写穿透：写进去读出来必须变
        old = bb._apply_model({'UKEIRE_BUDGET_GUARD': 'PROBE_SENTINEL'})
        got = getattr(mod, 'UKEIRE_BUDGET_GUARD', None)
        bb._restore_model(old)
        chk('② _apply_model 写穿透（值能被读到）', got == 'PROBE_SENTINEL',
            '读回 %r' % (got,))
        chk('② restore 复原', getattr(mod, 'UKEIRE_BUDGET_GUARD', None) is True,
            '复原为 %r' % (getattr(mod, 'UKEIRE_BUDGET_GUARD', None),))

        # ③ 决策层：同一手牌，UKEIRE_BUDGET_GUARD 关掉，决策或诊断必须变
        off_best, off_v, off_diag = ask({'UKEIRE_BUDGET_GUARD': False})
        changed = (off_best != base_best) or (off_diag != base_diag)
        chk('③ 关护栏 ⇒ 决策/诊断有变化（证明通道通）', changed,
            'best %r→%r 诊断 %d→%d'
            % (base_best, off_best, len(base_diag), len(off_diag)))

        # ④ 更强的正对照：把 EV 项掐死（_EV_CEIL=1e-9），必须变
        zero_best, zero_v, zero_diag = ask({'_EV_CEIL': 1e-9,
                                           '_EV_TERM_WEIGHT': 0.0})
        chk('④ 掐死 EV 项 ⇒ 决策/诊断有变化',
            (zero_best != base_best) or (zero_diag != base_diag),
            'best %r→%r' % (base_best, zero_best))

        # ⑤ 逐手牌扫描：至少 N 手在"关护栏"下决策不同
        #   （单一手牌可能是"这条护栏本来就不触发"，需要多手样本）
        diff = 0
        total = 0
        import random
        for seed in range(9000, 9006):
            wall = S.build_wall(random.Random(seed), S._MK)
            hh = wall[:14]          # 14 张随机牌：只探测护栏是否触发，不要求成和
            try:
                b1, _, d1 = bb.decide(hh, pd, ml, None, [], False, '东',
                                      'south', model={})
                b2, _, d2 = bb.decide(hh, pd, ml, None, [], False, '东',
                                      'south',
                                      model={'UKEIRE_BUDGET_GUARD': False})
                total += 1
                if b1 != b2 or d1 != d2:
                    diff += 1
            except Exception:
                traceback.print_exc()
        chk('⑤ 6 副随机手牌里至少 1 副因关护栏而变化', diff > 0,
            '%d/%d' % (diff, total))
    finally:
        bb.close()

    bad = [n for n, c in ck if not c]
    print('\n汇总: %d PASS / %d FAIL' % (len(ck) - len(bad), len(bad)))
    if bad:
        print('FAILED:', bad)
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main())
