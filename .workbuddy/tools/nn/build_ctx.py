# -*- coding: utf-8 -*-
"""把「场况 / 剩余牌数」对齐到已有的 real_v4.npz —— 不重跑引擎，纯 JSON 干跑。

★★ 为什么需要这个文件 ★★
`real_v4.npz` 里的 `turn` 是 **review 记录下标**，不是巡目。
之前所有「巡目 ≥ 12 是晚盘」的分层分析都是误读：
实测 turn ∈ [0, 72]、中位 18，它其实是**全局打牌序号**（四家合计），
所以「turn ≥ 12」= 自己第 3~4 巡，是**开局**而不是晚盘。

真正的「晚盘」必须用 `tiles_left`（活牌山剩余）。它不在旧 npz 里，
而重跑一次引擎要 20 分钟 —— 但它**不需要引擎**：
`replay_game()` 只解析 mjai 事件，`tiles_left = 70 − tsumo 计数`。

★★ 为什么不能随便按文件名 join ★★
`seed`（= gi）不是文件序号，而是「**产生了决策点**的文件」的序号：
没有 review 记录、或 replay_game 返回空的文件会被 `continue` 掉，不占号。
所以必须逐字复刻 replay_export 的 gi 递增规则，否则整张表错位。

★★ 场况为什么只有一半 ★★
实测 444 个 mjson 里每个只有 **1 个 start_kyoku**，且 `scores` 恒为
[25000,25000,25000,25000]（分差 0 的文件 444/444）。
⇒ 这批牌谱是**逐局导出**的，点差 / 供托 / 本场全部丢失，
   任何依赖它们的特征都无法构造。只有 `tiles_left` / `is_dealer` /
   `round_prog`（场风+局数）是可用的。

用法：
  python build_ctx.py                    # 产出 buffer/ctx_v4.npz
  python build_ctx.py --check            # 只做对齐校验，不写文件
"""
import argparse
import glob
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from replay_export import (MJAI_DIR, CTX_KEYS, detect_layout,  # noqa: E402
                           load_review, replay_game)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default='buffer/real_v4.npz')
    ap.add_argument('--out', default='buffer/ctx_v4.npz')
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()

    rev = load_review()
    files = sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson')))
    print('牌谱 %d 个' % len(files))

    rows = []          # (gi, idx, ctx...)
    gi = 0
    n_skip_rec = n_skip_pts = 0
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        rec = rev.get(name)
        if not rec:
            n_skip_rec += 1
            continue
        pos_map, my_mjai = detect_layout(path, rec)
        pts = replay_game(path, my_mjai, rec, pos_map)
        if not pts:
            n_skip_pts += 1
            continue
        for d in pts:
            rows.append([gi, int(d['idx'])] + list(d.get('ctx') or [0.0] * 6))
        gi += 1
    print('有决策的牌谱 %d 个；跳过（无 review %d / 无决策点 %d）'
          % (gi, n_skip_rec, n_skip_pts))
    print('干跑产出 %d 条 (gi, idx, ctx)' % len(rows))

    A = np.asarray(rows, dtype=np.float64)
    key = {}
    for r in A:
        key[(int(r[0]), int(r[1]))] = r[2:]

    d = np.load(os.path.join(HERE, args.data), allow_pickle=True)
    seed = d['seed'].astype(np.int64)
    turn = d['turn'].astype(np.int64)
    n = len(seed)
    ctx = np.full((n, len(CTX_KEYS)), np.nan)
    miss = 0
    for i in range(n):
        v = key.get((int(seed[i]), int(turn[i])))
        if v is None:
            miss += 1
        else:
            ctx[i] = v
    hit = n - miss
    print('对齐：%d/%d 命中（%.1f%%），缺失 %d' % (hit, n, 100 * hit / n, miss))

    if hit:
        ok = np.isfinite(ctx).all(axis=1)
        print('\n特征活性（std=0 就是空壳）：')
        for j, nm in enumerate(CTX_KEYS):
            c = ctx[ok, j]
            print('  %-13s min %7.3f  mean %7.3f  max %7.3f  std %6.3f  %s'
                  % (nm, c.min(), c.mean(), c.max(), c.std(),
                     '← 空壳（这批牌谱里没有变化）' if c.std() < 1e-6 else ''))

    if miss and hit:
        print('\n缺失样本的 seed 范围：%d..%d；已命中 seed 范围：%d..%d'
              % (seed[~np.isfinite(ctx).all(axis=1)].min(),
                 seed[~np.isfinite(ctx).all(axis=1)].max(),
                 seed[ok].min(), seed[ok].max()))

    if args.check:
        return 0 if hit == n else 1
    op = os.path.join(HERE, args.out)
    np.savez(op, seed=seed, turn=turn, ctx=ctx.astype(np.float32),
             ctx_keys=np.asarray(CTX_KEYS))
    print('\n→ %s' % op)
    return 0 if hit == n else 1


if __name__ == '__main__':
    sys.exit(main())
