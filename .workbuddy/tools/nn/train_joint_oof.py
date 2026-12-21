# -*- coding: utf-8 -*-
"""全库嵌套 out-of-fold 预测 —— 让 top-k 网格能在 20k+ 候选上做局级聚类检验。

★★ 为什么必须做这个 ★★
之前的网格（policy_free / _tmp_grid）只在 `ab_off80` 的留出集上评估，
那里只有 **64 局 / 293 个决策**。ΔQ 的决策级标准差约 1.6，
均值标准误 = 1.6/√293 ≈ 0.09。而我们要分辨的效应是 0.03~0.18
⇒ 所有结论的 p 值都在 0.1~0.9 之间，全是「分不清」。
这不是策略没用，是**样本不够**。

★★ 嵌套 oof 怎么保证不偷看 ★★
外层按局 5 折（每折约 1/5 的局当测试集）。对每个外层折 k：
  1. 只用「外层训练局」做内层 4 折，得到内层 oof 危险预测
     —— 值头训练时看到的危险列，永远是它没见过的局上的预测；
  2. 用内层 oof 危险列训值头；
  3. 用「外层训练局」训一个完整危险头，去预测外层测试局的危险值
     —— 这就是运行时的口径（运行时危险头也是全量训的）；
  4. 值头在外层测试局上出预测。
⇒ 每个候选行的 (pv, pd) 都来自「没见过这个局」的模型，可以直接当
   线上表现的估计，误差只来自「训练集比线上小 20%」。

★★ 口径对齐 ★★
危险列用 `pd_rel`（决策内相对位置），与绝对尺度无关 ⇒ 内层 oof 与
外层全量头的尺度差不会污染值头。这是 train_joint 已经验证过的选择。

用法：
  python train_joint_oof.py --folds 5
  python train_joint_oof.py --folds 5 --out buffer/j1_oof.npz
"""
import argparse
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd, design_d          # noqa: E402
from train_danger import ridge_fit, ridge_pred             # noqa: E402
from train_joint import pd_rel, rows_of                    # noqa: E402

EPS = 1e-4
L2 = 3.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--folds', type=int, default=5)
    ap.add_argument('--inner-folds', type=int, default=4)
    ap.add_argument('--ckpt', default='j1', help='沿用哪个 ckpt 的列集')
    ap.add_argument('--npz', default='buffer/real_v4.npz',
                    help='在哪个数据集上算 oof（键必须和 --out 的行一一对应）')
    ap.add_argument('--out', default='buffer/j1_oof.npz')
    ap.add_argument('--save-prefix', default='',
                    help='给了就在 ckpt 下产出 <prefix>_value.npz / <prefix>_danger.npz（全量训练）')
    ap.add_argument('--ckpt-dir', default='ckpt',
                    help='产出目录（换数据集重导时指向 ckpt_v6，别动线上 ckpt/）')
    args = ap.parse_args()

    d = np.load(os.path.join(HERE, args.npz), allow_pickle=True)
    feats = d['feats'].astype(np.float64)
    aux = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    n_dec = len(ptr) - 1
    n_rows = len(q)

    F = build_design_pd(feats, aux, ptr)
    D = design_d(F, ptr)

    # 沿用已部署值头的列集（cols 里 86=pd_raw、87=pd_rel）
    zp = os.path.join(HERE, 'ckpt', '%s_value.npz' % args.ckpt)
    z = np.load(zp, allow_pickle=True)
    cols = z['cols'].astype(np.int64)
    need_raw = 86 in cols.tolist()
    need_rel = 87 in cols.tolist()
    base_cols = [int(c) for c in cols if c < 86]
    print('沿用 %s：%d 维（pd_raw=%s pd_rel=%s）'
          % (os.path.basename(zp), len(cols), need_raw, need_rel))

    hzc = np.clip(hz, EPS, 1 - EPS)
    yh = np.log(hzc / (1 - hzc))
    ok = np.isfinite(hz)
    # 危险头只在「有定义的决策」上训：整个决策块 hz 必须有限
    dec_ok = np.zeros(n_dec, bool)
    for i in range(n_dec):
        s, e = ptr[i], ptr[i + 1]
        dec_ok[i] = e > s and np.isfinite(hz[s:e]).all()

    games = np.array(sorted({int(seed[i]) for i in range(n_dec)}))
    print('全库 %d 决策 / %d 局 / %d 候选行；可用决策 %d'
          % (n_dec, len(games), n_rows, int(dec_ok.sum())))

    rng = np.random.default_rng(20261028)
    rng.shuffle(games)
    folds = [set(games[k::args.folds].tolist()) for k in range(args.folds)]

    pv = np.full(n_rows, np.nan)
    pd = np.full(n_rows, np.nan)

    def build_F2(pd_vec):
        """★布局必须与 train_joint 完全一致★：永远补两列（86=pd_raw, 87=pd_rel）。
        哪怕值头只选了 87，矩阵也要留出 86 这个位置，否则 cols 里的 87 会错位。
        """
        pf = np.nan_to_num(pd_vec, nan=0.0)
        return np.concatenate([F, pf.reshape(-1, 1),
                               pd_rel(pf, ptr).reshape(-1, 1)], axis=1)

    t0 = time.time()
    for k, hold in enumerate(folds):
        tr_ids = [i for i in range(n_dec)
                  if int(seed[i]) not in hold and dec_ok[i]]
        te_ids = [i for i in range(n_dec)
                  if int(seed[i]) in hold and dec_ok[i]]
        tr_i, te_i = rows_of(ptr, tr_ids), rows_of(ptr, te_ids)
        if len(tr_ids) < 50 or len(te_ids) < 10:
            print('  折%d 太小，跳过' % k)
            continue

        # ---- 内层 oof 危险列（只喂给值头的训练行）----
        ig = np.array(sorted({int(seed[i]) for i in tr_ids}))
        rng2 = np.random.default_rng(7000 + k)
        rng2.shuffle(ig)
        ifolds = [set(ig[j::args.inner_folds].tolist())
                  for j in range(args.inner_folds)]
        pd_in = np.full(n_rows, np.nan)
        for hold2 in ifolds:
            itr = [i for i in tr_ids if int(seed[i]) not in hold2]
            ite = [i for i in tr_ids if int(seed[i]) in hold2]
            itr_i, ite_i = rows_of(ptr, itr), rows_of(ptr, ite)
            mi = ridge_fit(D[itr_i], yh[itr_i], l2=L2)
            pd_in[ite_i] = ridge_pred(mi, D[ite_i])
        cov = int(np.isfinite(pd_in[tr_i]).sum())
        if cov < len(tr_i):
            print('  折%d 内层覆盖 %d/%d（用 0 填充）' % (k, cov, len(tr_i)))

        # ---- 外层全量危险头（预测测试局，= 运行时口径）----
        m_d = ridge_fit(D[tr_i], yh[tr_i], l2=L2)
        pd[te_i] = ridge_pred(m_d, D[te_i])

        # ---- 值头：训练用内层 oof 列，预测用外层全量头 ----
        X_tr = build_F2(pd_in)[tr_i][:, cols]
        X_te = build_F2(pd)[te_i][:, cols]
        mv = ridge_fit(X_tr, q[tr_i], l2=L2)
        pv[te_i] = ridge_pred(mv, X_te)
        print('  折%d：训 %d 决策 / 测 %d 决策（%d 局）  %.1fs'
              % (k, len(tr_ids), len(te_ids), len(hold), time.time() - t0))

    cov_v = int(np.isfinite(pv).sum())
    cov_d = int(np.isfinite(pd).sum())
    print('\noof 覆盖：值头 %d/%d 行，危险头 %d/%d 行' % (cov_v, n_rows, cov_d, n_rows))
    a = pd[np.isfinite(pd)]
    print('oof 危险预测 均值 %+0.3f std %.3f' % (a.mean(), a.std()))

    op = args.out if os.path.isabs(args.out) else os.path.join(HERE, args.out)
    np.savez(op, pv=pv, pd=pd, cols=cols,
             meta=np.asarray([json.dumps(dict(
                 role='oof', folds=args.folds, inner=args.inner_folds,
                 src_ckpt=args.ckpt, n_rows=n_rows))]))
    print('→ %s' % op)

    # ---------- 产出线上头：全量训练，危险列用 oof ----------
    # 为什么用 oof 而不是全量危险头的预测：
    #   值头若看到「危险头在自己训练过的局上的预测」，会把这一列当成近似真值
    #   而给出过大权重；运行时危险头面对新局，精度掉下来 ⇒ 值头过度信任。
    #   oof 列的分布与运行时更接近（实测 std 比 0.99），尺度差异由 pd_rel 兜住。
    if args.save_prefix:
        all_i = rows_of(ptr, [i for i in range(n_dec) if dec_ok[i]])
        X = build_F2(pd)[all_i][:, cols]
        mv = ridge_fit(X, q[all_i], l2=L2)
        md = ridge_fit(D[all_i], yh[all_i], l2=L2)
        vp = os.path.join(HERE, args.ckpt_dir, '%s_value.npz' % args.save_prefix)
        dp = os.path.join(HERE, args.ckpt_dir, '%s_danger.npz' % args.save_prefix)
        os.makedirs(os.path.dirname(vp), exist_ok=True)
        np.savez(vp, w=mv['w'], b=np.asarray([mv['b']]),
                 mu=mv['mu'], sd=mv['sd'],
                 cols=np.asarray(cols, dtype=np.int64),
                 meta=np.asarray([json.dumps(dict(
                     role='value', layout='G+danger', use_danger=1,
                     danger_col='pd_rel', n_cols=len(cols),
                     trained_on='all', n_dec=int(len(all_i)),
                     danger_col_src='oof%d' % args.folds))]))
        np.savez(dp, w=md['w'], b=np.asarray([md['b']]),
                 mu=md['mu'], sd=md['sd'],
                 cols=np.arange(D.shape[1], dtype=np.int64),
                 meta=np.asarray([json.dumps(dict(
                     role='danger', layout='D', trained_on='all'))]))
        print('→ %s（%d 维，全量 %d 候选行）' % (vp, len(cols), len(all_i)))
        print('→ %s' % dp)
    return 0


if __name__ == '__main__':
    sys.exit(main())
