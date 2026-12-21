# -*- coding: utf-8 -*-
"""_diag_craft_fires.py —— 自检：`RIICHI_CRAFT_TY` 在仿真里到底会不会触发

为什么单独验这一条
------------------
`_apply_model` 修好了能写类属性，但"写进去了" ≠ "这个开关真的改变决策"。
必须看**埋点计数**：做牌窗口触发时 `auto_diag(tag='CRAFT')` 会留痕。
  · 关闸（默认）：CRAFT 计数应为 0
  · 开闸：CRAFT 计数应 > 0
两边一样 ⇒ 开关是死的，后面拿它做的排名赛全部作废。

★纪律★ 同一 seed 跑两臂（同一副墙），只换常量。
用法：python _diag_craft_fires.py [seed数，默认 3]
"""
import sys
import threading

import bb_selfplay as SP
import bb_sim2 as S

NSEED = int(sys.argv[1]) if len(sys.argv) > 1 else 3

MOD_OFF = {'RIICHI_CRAFT_TY': False}
MOD_ON = {'RIICHI_CRAFT_TY': True}


def main():
    mod = S.load_mod()
    SP.set_mod(mod)
    bb = S.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)

    counts = {'off': {}, 'on': {}}
    arm = {'cur': 'off'}
    orig = bb._hook

    def hook(msg, tag='AUTO'):
        arm['cur'] and counts[arm['cur']].__setitem__(
            tag, counts[arm['cur']].get(tag, 0) + 1)
        return orig(msg, tag)

    mod.auto_diag = hook
    deltas = {'off': [], 'on': []}
    err = {}

    def work():
        try:
            for seed in range(9100, 9100 + NSEED):
                for name, model in (('off', MOD_OFF), ('on', MOD_ON)):
                    arm['cur'] = name
                    brains = {s: SP.AlgoBrain(bb, 'P_' + s, model=model,
                                             melds=True) for s in SP.SEATS}
                    r = SP.simulate_game(seed, brains, dealer=SP.SEATS[0])
                    dl = [r['seats'][s]['delta'] for s in SP.SEATS]
                    deltas[name].append(dl)
                    print('  seed %d  %-3s delta=%s' % (seed, name, dl))
        except BaseException:
            import traceback
            err['tb'] = traceback.format_exc()
        finally:
            try:
                bb.app.root.after(0, bb.app.root.quit)
            except Exception:
                pass

    th = threading.Thread(target=work, daemon=True)
    th.start()
    bb.app.root.mainloop()
    th.join(timeout=900)
    mod.auto_diag = bb._orig_diag
    unapplied = list(getattr(bb, 'unapplied', []))
    bb.close()

    if 'tb' in err:
        print(err['tb'])
        return 1

    print('\n埋点计数')
    print('  关闸 %s' % counts['off'])
    print('  开闸 %s' % counts['on'])
    print('  模型里没写进去的常量: %s' % (unapplied or '无'))

    ok = True
    if unapplied:
        print('  !! %s 没能写进去 ⇒ 两臂是同一版本' % unapplied)
        ok = False
    cf, cn = counts['off'].get('CRAFT', 0), counts['on'].get('CRAFT', 0)
    if cf == 0 and cn > 0:
        print('  PASS  关闸 CRAFT=0 / 开闸 CRAFT=%d ⇒ 开关是活的' % cn)
    else:
        print('  FAIL  关闸 %d / 开闸 %d ⇒ 开关没区分开（%d 个 seed 太短也可能）'
              % (cf, cn, NSEED))
        ok = False
    diff = sum(1 for a, b in zip(deltas['off'], deltas['on']) if a != b)
    print('  决策真变了的 seed: %d/%d' % (diff, NSEED))
    print('\n结论: %s' % ('可用' if ok else '★不可用★'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
