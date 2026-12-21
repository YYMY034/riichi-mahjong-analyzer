# -*- coding: utf-8 -*-
"""隔离探针：bb_versus A/A 的 seed=9001 非确定性来自哪一层？

三个假设：
  H1 BlackBox/app 实例状态跨局残留（复用 bb 打第二局结果变）
  H2 module 级状态残留（同进程新开 BlackBox 也变）
  H3 真随机（每次跑结果都不同 ⇒ 直接排除/确认）

输出对照：
  X1 = 新进程 + 新 bb + seed 9001          （基准）
  X2 = 同进程同 bb 先打 9000 再打 9001      （复用 bb）
  X3 = 同进程打完 9000 后**新开 bb**打 9001 （复用 module）
"""
import os
import sys
import threading

sys.stdout.reconfigure(encoding='utf-8')
os.environ['ZSMJ_NO_LOCK'] = '1'
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import bb_sim2 as S


def play_one(bb, mod, seed):
    box = {}

    def work():
        try:
            box['r'] = S.simulate_one(seed, 'bb', bb, mod)
        finally:
            try:
                bb.app.root.after(0, bb.app.root.quit)
            except Exception:
                pass

    th = threading.Thread(target=work, daemon=True)
    th.start()
    bb.app.root.mainloop()
    th.join(timeout=300)
    r = box.get('r')
    return None if r is None else r['our_delta']


def snap_app(app):
    """抓 app 上所有非callable/非Module的可变属性名，供人工比对。"""
    ks = []
    for k in vars(app):
        v = getattr(app, k, None)
        if callable(v) or hasattr(v, '__func__'):
            continue
        ks.append(k)
    return sorted(ks)


def main():
    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI

    # X1：新进程语义（本进程第一个 bb）
    bb1 = S.BlackBox(mod, GUI)
    x1 = play_one(bb1, mod, 9001)
    snap1 = snap_app(bb1.app)
    bb1.close()

    # X2：同一个 bb 复用，先打 9000 再打 9001
    bb2 = S.BlackBox(mod, GUI)
    d0 = play_one(bb2, mod, 9000)
    x2 = play_one(bb2, mod, 9001)
    snap2 = snap_app(bb2.app)
    bb2.close()

    # X3：打完 9000 后新开 bb 打 9001
    bb2b = S.BlackBox(mod, GUI)
    play_one(bb2b, mod, 9000)
    bb2b.close()
    bb3 = S.BlackBox(mod, GUI)
    x3 = play_one(bb3, mod, 9001)
    snap3 = snap_app(bb3.app)
    bb3.close()

    print('=' * 70)
    print('X1 新bb        seed=9001 Δ=%s' % x1)
    print('X2 复用bb      seed=9000→9001 Δ=%s（9000 那局 Δ=%s）' % (x2, d0))
    print('X3 复用module  seed=9000→新bb→9001 Δ=%s' % x3)
    print('-' * 70)
    if x1 == x2 == x3:
        print('三处相等 ⇒ 非确定性不在这三层，可能是真随机或调度差异')
    elif x1 == x3 != x2:
        print('X2 != X1/X3 ⇒ **BlackBox/app 实例状态残留**（H1）')
    elif x1 == x2 != x3:
        print('X3 != X1/X2 ⇒ **module 级状态残留**（H2）')
    else:
        print('混合 ⇒ H1+H2 都有份')
    print('-' * 70)
    s1, s2, s3 = set(snap1), set(snap2), set(snap3)
    print('X1 有 X3 无的属性（新 bb 打过一局 vs 没打过——应关注差异）：')
    for k in sorted(s1 - s3):
        print('  - %s' % k)
    print('X3 有 X1 无的属性：')
    for k in sorted(s3 - s1):
        v = getattr(bb3.app, k, None)
        print('  + %s = %r' % (k, str(v)[:120]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
