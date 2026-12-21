# -*- coding: utf-8 -*-
"""验证 SCORE_W 是"活的"：改权重必须真的改变出牌。

这是"训练模型"能不能成立的前提。如果改权重决策不变，
所谓训练就只是在改一个没人读的变量。

★踩过的坑★ 不能在 `_smart_discard_analysis_core` 返回后读
`_current_best_discard` —— 那个字段是 `show_result` 里才写的，此时恒为 None，
于是"权重前后都是 None"会被误判成"决策没变"。必须包 `BlackBox.decide` 读返回值。
"""
import sys
import threading

import bb_sim2 as S

sys.stdout.reconfigure(encoding='utf-8')

SEED = 9000
N = 2


def run_games(mod, bb, weights):
    mod.score_weights_reset()
    mod.score_weights_load(weights)
    picked = []
    _orig = bb.decide

    def _decide(*a, **kw):
        best, verdict, diag = _orig(*a, **kw)
        picked.append(best)
        return best, verdict, diag

    bb.decide = _decide
    try:
        rows = [S.simulate_one(SEED + i, 'bb', bb, mod) for i in range(N)]
    finally:
        bb.decide = _orig
        mod.score_weights_reset()
    return picked, rows


def main():
    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)
    res = {}

    def work():
        res['base'] = run_games(mod, bb, {})
        res['def'] = run_games(mod, bb, {'defense': 5.0})
        res['uke'] = run_games(mod, bb, {'ukeire_abs': 3.0})
        res['sh'] = run_games(mod, bb, {'shanten': 2.0})

    th = threading.Thread(target=work, daemon=True)
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()
    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    th.join(timeout=30)
    bb.close()

    base = res['base'][0]
    print('决策样本 %d 次（%d 局）' % (len(base), N))
    if not base:
        print('!! 一次决策都没抓到')
        return 1
    print('  基准出牌：%s' % base[:8])
    for tag, lab in (('def', 'defense    ×5.0'),
                     ('uke', 'ukeire_abs ×3.0'),
                     ('sh',  'shanten    ×2.0')):
        p = res[tag][0]
        n = min(len(base), len(p))
        d = sum(1 for i in range(n) if base[i] != p[i])
        print('  %-18s ⇒ 出牌改变 %d/%d 次' % (lab, d, n))
    ok = any(len(set(x)) > 1 for x in
             [[res['base'][0][i], res['def'][0][i], res['uke'][0][i],
               res['sh'][0][i]] for i in range(len(base))])
    print('\n结论：%s' % ('权重是活的 ⇒ 训练链路成立' if ok
                        else '!! 权重无效'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
