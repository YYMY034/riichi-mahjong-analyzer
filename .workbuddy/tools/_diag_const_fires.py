# -*- coding: utf-8 -*-
"""某个常量到底在不在场上起作用：数它自己的埋点。

★解决的问题★ 竞技场报「Δ 全 0」，只有两种解释：
   (a) 这条常量确实不影响结果
   (b) 它压根没被触发/没被注入
  只看点数是分不开的。但这些护栏都带 `auto_diag(tag=...)` 埋点，
  **数埋点次数**就能分开：
   · ON 臂埋点 0 次  ⇒ 这条逻辑在这批牌局里根本没触发（结论=不可测）
   · ON 臂 N 次、OFF 臂 0 次 ⇒ 通道通、且它确实在改写顺序
   · 两臂都 N 次 ⇒ 参数没生效（测具故障）

用法：python _diag_const_fires.py [常量名] [值] [seed数]
     默认 UKEIRE_BUDGET_GUARD False 4
"""
import os
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding='utf-8')

import bb_sim2 as S
import bb_selfplay as SP

_CONST = sys.argv[1] if len(sys.argv) > 1 else 'UKEIRE_BUDGET_GUARD'
_VAL = sys.argv[2] if len(sys.argv) > 2 else 'False'
_NSEED = int(sys.argv[3]) if len(sys.argv) > 3 else 4
MODEL_ON = {}
MODEL_OFF = {_CONST: (False if _VAL.lower() in ('false', '0', 'off')
                      else (True if _VAL.lower() in ('true', '1', 'on')
                            else float(_VAL)))}


def main():
    mod = S.load_mod()
    SP.set_mod(mod)
    bb = S.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)

    counts = {'on': {}, 'off': {}}
    arm = {'cur': 'on'}
    orig = bb._hook

    def hook(msg, tag='AUTO'):
        d = counts[arm['cur']]
        d[tag] = d.get(tag, 0) + 1
        s = str(msg)
        if tag == 'UKEIRE' and '进张护栏' in s:
            key = 'UKEIRE.GUARD'
            d[key] = d.get(key, 0) + 1
        # 立直判决分桶：护栏若真的把 ⚠️ 抬成 ✅，这两桶的比例必然变
        if '立直判断' in s:
            for mark, key in (('✅', 'RIICHI.✅'), ('⚠️', 'RIICHI.⚠️'),
                              ('❌', 'RIICHI.❌')):
                if mark in s:
                    d[key] = d.get(key, 0) + 1
                    break
        return orig(msg, tag)

    mod.auto_diag = hook
    out = {'on': [], 'off': []}
    box, err = {}, {}

    def work():
        try:
            for seed in range(9000, 9000 + _NSEED):
                for name, model in (('on', MODEL_ON), ('off', MODEL_OFF)):
                    arm['cur'] = name
                    brains = {s: SP.AlgoBrain(bb, 'P_' + s, model=model,
                                              melds=True) for s in SP.SEATS}
                    r = SP.simulate_game(seed, brains, dealer=SP.SEATS[0])
                    out[name].append(
                        (seed, [r['seats'][s]['delta'] for s in SP.SEATS]))
                    print('  seed %d  %s  delta=%s'
                          % (seed, name, [r['seats'][s]['delta']
                                          for s in SP.SEATS]))
        except BaseException as e:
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
    bb.close()

    if 'tb' in err:
        print(err['tb'])
        return 1

    print('\n埋点计数（tag → 次数）')
    for name in ('on', 'off'):
        print('  [%s] 臂 %s ⇒ %s' % (name, MODEL_OFF if name == 'off'
                                     else '基线', counts[name]))
    on_g = counts['on'].get('UKEIRE.GUARD', 0)
    off_g = counts['off'].get('UKEIRE.GUARD', 0)
    same = all(a[1] == b[1] for a, b in zip(out['on'], out['off']))
    print('\n结论')
    print('  护栏触发：ON 臂 %d 次 ｜ OFF 臂 %d 次' % (on_g, off_g))
    print('  两臂每局 delta 完全相同：%s' % same)
    if on_g == 0 and off_g == 0:
        print('  ⇒ 这条逻辑在这批牌局里**从未触发**，'
              '任何"Δ=0"都不可用于判定它好不好')
    elif on_g > 0 and off_g == 0 and same:
        print('  ⇒ 触发了但没改变最终点数 —— 要么改写的是无关候选，'
              '要么点数守恒，需要看具体牌局')
    elif off_g > 0:
        print('  ⇒ OFF 臂也在触发 ⇒ 参数没生效（测具故障）')
    else:
        print('  ⇒ 通道通、且有影响')
    return 0


if __name__ == '__main__':
    sys.exit(main())
