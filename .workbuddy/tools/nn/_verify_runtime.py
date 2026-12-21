# -*- coding: utf-8 -*-
"""运行时复验：用 neural_brain.rescore 逐决策跑一遍，确认线上口径确实改善。

★为什么必须有这一步★
离线训练（train_q.py）用的是自己算的特征；
线上（neural_brain.rescore）是另一份实现。
两份实现只要有一处布局/缩放不同，ckpt 就会"看起来加载成功、实际不生效"。
本项目已经踩过两次这类坑：
  · 采样器 chosen 位置与排序列表语义不一致
  · ckpt 的 meta 存成 Python repr，json.loads 失败被 except 吞掉

所以每次训练完，必须用**线上那份代码**把 962 个决策重跑一遍，
确认：① 翻转行为正确（只改第2名、且改后确实变成最小）；
      ② Q 损失真的降了；③ 改善量级与训练端一致。

用法：
  python _verify_runtime.py                 # 默认 VAL_GUARD=5.0
  python _verify_runtime.py --val-guard 0   # 关闭打点保护对照
"""
import argparse
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default=os.path.join(HERE, 'buffer', 'real_v1.npz'))
    ap.add_argument('--val-guard', type=float, default=None)
    args = ap.parse_args()

    if not os.path.exists(args.data):
        print('!! 数据不存在：%s' % args.data)
        return 1

    import neural_brain as NB
    if args.val_guard is not None:
        NB.VAL_GUARD = float(args.val_guard)

    z = np.load(args.data, allow_pickle=False)
    Fm, Am, Qa, ptr = z['feats'], z['aux'], z['q'], z['ptr']
    terms = list(z['terms'])
    names = list(terms)

    if NB.policy_id() == 0:
        print('!! ckpt 未加载（ckpt/q_pair.npz 不存在或读取失败）')
        return 2

    # 打点项（与 neural_brain.VAL_KEYS 同口径）
    vk = [names.index(k) for k in NB.VAL_KEYS if k in names]

    regs, bregs, vals, bvals = [], [], [], []
    ok = bad = nflip = 0
    for i in range(len(ptr) - 1):
        st, en = int(ptr[i]), int(ptr[i + 1])
        if en - st < 2:
            continue
        rs = []
        for k in range(en - st):
            r = {'tile': str(k),
                 'phi': {t: float(Fm[st + k][j]) for j, t in enumerate(terms)},
                 'total_score': float(Fm[st + k].sum())}
            for j, t in enumerate(NB.AUX_KEYS):
                r[t] = float(Am[st + k][j])
            rs.append(r)
        before = [r['total_score'] for r in rs]
        order = np.argsort(before)
        i1, i2 = int(order[0]), int(order[1])
        q = Qa[st:en]
        bregs.append(float(q.max() - q[i1]))
        bvals.append(float(sum(Fm[st + i1][j] for j in vk)))

        NB.rescore(rs, terms)
        after = [r['total_score'] for r in rs]
        pick = int(np.argmin(after))
        ch = [k for k in range(len(rs)) if after[k] != before[k]]
        regs.append(float(q.max() - q[pick]))
        vals.append(float(sum(Fm[st + pick][j] for j in vk)))

        if not ch:
            ok += 1
        elif ch == [i2] and pick == i2:
            ok += 1
            nflip += 1
        else:
            bad += 1
            if bad <= 3:
                print('  异常 决策%d: 改动 %s  i1=%d i2=%d  改后最小=%d'
                      % (i, ch, i1, i2, pick))

    regs = np.asarray(regs)
    bregs = np.asarray(bregs)
    d = bregs - regs
    n = len(d)
    sd = d.std(ddof=1) if n > 1 else 1e-9
    t = d.mean() / (sd / np.sqrt(n)) if sd > 1e-9 else 0.0

    print('翻转行为正确 %d / 异常 %d   （实际翻转 %d 次 = %.1f%%）'
          % (ok, bad, nflip, nflip / max(1, n) * 100))
    print('Q损失 %.4f → %.4f  改善 %+.4f  t=%+.2f  %s'
          % (bregs.mean(), regs.mean(), d.mean(), t,
             '显著' if abs(t) >= 2.0 else '不显著'))
    print('打点变化 %+.2f（0 = 与基线持平）'
          % (np.mean(vals) - np.mean(bvals)))

    if bad > 0:
        print('!! 翻转行为异常 ⇒ 不要上线')
        return 3
    if d.mean() <= 0 or t < 2.0:
        print('!! 运行时口径没有显著改善 ⇒ 不要上线')
        return 4
    print('✓ 运行时复验通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
