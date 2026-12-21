# -*- coding: utf-8 -*-
"""把「不被放铳」训进值头：危险头的 out-of-fold 预测作为值头的输入列。

★★ 为什么不是「事后罚分」★★
现在的做法是 `score = 值头 − λ·危险头`，λ 默认 0（叠加后放铳反而变差）。
事后罚分有两个毛病：
  1. λ 是一个**全局常数**，但「危险该扣多少」取决于局面
     （终盘 1000 点差 vs 开局 25000 点，同一张危险牌代价完全不同）；
  2. 两个头各自独立训练，值头不知道危险头的存在，
     危险头也不知道值头在排序什么。

★改成 stacking★
把危险头的预测 `pd` 当成值头的**一列输入**，值头自己在决策内学
「pd 高 → q 低 → 该扣多少」。这样：
  · 权重不是常数，而是随其他特征联动（值头是线性模型，
    但 pd 与 shanten/ukeire 的联合分布让它等价于分段权重）；
  · 一个头、一次点积，运行时没有第二套逻辑，也不会出现
    「闸门开了放铳变差」这种两头打架的事。

★★ 必须 out-of-fold，否则是自欺 ★★
危险头在自己训练过的决策上预测极准（训练集 AUC 会到 0.95+），
值头会把这一列当成「几乎等于真值」而给出过大权重。
运行时危险头面对的是没见过的局面，精度掉回 0.85 ⇒ 值头就会过度信任。
所以按**局**做 5 折，每折用其余 4 折训危险头，只预测自己那折。

★★ 为什么用「组内相对」那一列 ★★
oof 预测与全量预测的绝对尺度不完全一致（oof 通常更"平"）。
`pd_rel = (pd − min)/(max − min)` 是**决策内**的相对位置，与绝对尺度无关，
所以训练和运行时的口径天然一致。`pd_raw` 保留作对照。

用法：
  python train_joint.py                       # 留出 ab_off80 的 64 局
  python train_joint.py --folds 5 --out-prefix j1
"""
import argparse
import io
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from train_heads import (build_design_pd, design_d, within_abs_corr,  # noqa: E402
                         within_rho, within_r2)
from train_danger import ridge_fit, ridge_pred  # noqa: E402

EPS = 1e-4
L2 = 3.0
TOPK_COLS = 18
CKPT = os.path.join(HERE, 'ckpt')
OUT = os.path.join(ROOT, 'logs', 'joint_report.json')


def rows_of(ptr, ids):
    return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in ids])


def pd_rel(pd, ptr):
    """决策内相对位置 ∈ [0,1]（1 = 本次决策里最危险）。

    与尺度无关 ⇒ 训练用 oof 预测、运行时用全量预测，口径一致。
    """
    out = np.empty_like(pd)
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        if e <= s:
            continue
        blk = pd[s:e]
        mn, mx = blk.min(), blk.max()
        out[s:e] = (blk - mn) / max(mx - mn, 1e-6)
    return out


def oof_danger(D, yh, ok, ptr, seed, ids, n_folds, l2=L2):
    """按局 K 折，产出每个候选的 out-of-fold 危险预测（logit 空间）。"""
    games = sorted({int(seed[i]) for i in ids})
    rng = np.random.default_rng(20261028)
    g = np.array(games)
    rng.shuffle(g)
    folds = [set(g[k::n_folds].tolist()) for k in range(n_folds)]
    pred = np.full(len(yh), np.nan)
    for k, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        tr_i, te_i = rows_of(ptr, tr), rows_of(ptr, te)
        tr_d = tr_i[ok[tr_i]]
        if len(tr_d) < 100 or len(te_i) < 10:
            continue
        m = ridge_fit(D[tr_d], yh[tr_d], l2=l2)
        te_d = te_i[ok[te_i]]
        pred[te_d] = ridge_pred(m, D[te_d])
    return pred


def eval_cols(name, X, y, tr_i, te_i, ptr, te_ids, q, dcost, cols=None):
    m = ridge_fit(X[tr_i], y[tr_i], l2=L2)
    p = np.full(len(q), np.nan)
    p[te_i] = ridge_pred(m, X[te_i])
    rho = within_rho(p, q, ptr, te_ids)
    ql, dv, dd = [], [], []
    for i in te_ids:
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2:
            continue
        j = s + int(np.argmax(p[s:e]))
        b = s + int(np.argmax(q[s:e]))
        ql.append(q[b] - q[j])
        if np.isfinite(dcost[b]) and np.isfinite(dcost[j]):
            dv.append((q[b] - dcost[b]) - (q[j] - dcost[j]))
            dd.append(dcost[b] - dcost[j])
        else:
            dv.append(np.nan)
            dd.append(np.nan)
    ql, dv, dd = np.array(ql), np.array(dv), np.array(dd)
    okd = np.isfinite(dv) & np.isfinite(dd)
    print('  %-30s ρ %+.4f  Q损失 %.4f  （打点 %+.4f / 放铳 %+.4f）'
          % (name, rho, ql.mean(),
             dv[okd].mean() if okd.sum() else float('nan'),
             dd[okd].mean() if okd.sum() else float('nan')))
    return dict(name=name, rho=rho, q=float(ql.mean()), ql=ql, cols=cols,
                dv=float(dv[okd].mean()) if okd.sum() else None,
                dd=float(dd[okd].mean()) if okd.sum() else None, m=m)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--holdout', default='buffer/ab_off80.npz')
    ap.add_argument('--folds', type=int, default=5)
    ap.add_argument('--out-prefix', default='j1')
    args = ap.parse_args()

    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    feats = d['feats'].astype(np.float64)
    aux = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    terms = [str(t) for t in d['terms']]
    aux_keys = [str(t) for t in d['aux_keys']]
    n_dec = len(ptr) - 1
    n_t, n_a = len(terms), len(aux_keys)

    F = build_design_pd(feats, aux, ptr)     # 86 维
    D = design_d(F, ptr)                     # 80 维（危险头）
    dcost = hz * hv

    hzc = np.clip(hz, EPS, 1 - EPS)
    yh = np.log(hzc / (1 - hzc))
    ok = np.isfinite(hz)

    # ---------- 留出划分 ----------
    hp = args.holdout if os.path.isabs(args.holdout) \
        else os.path.join(HERE, args.holdout)
    ho = set(np.load(hp, allow_pickle=True)['seed'].astype(int).tolist())
    ho &= set(np.unique(seed).tolist())
    tr_ids = [i for i in range(n_dec) if int(seed[i]) not in ho]
    te_ids = [i for i in range(n_dec) if int(seed[i]) in ho]
    tr_i, te_i = rows_of(ptr, tr_ids), rows_of(ptr, te_ids)
    print('训练 %d 决策 / 留出 %d 决策（%d 局）'
          % (len(tr_ids), len(te_ids), len(ho)))

    # ---------- out-of-fold 危险预测（只在训练集内做折，留出集完全不见） ----------
    pd_oof = oof_danger(D, yh, ok, ptr, seed, tr_ids, args.folds)
    print('oof 危险预测覆盖：训练集 %d/%d'
          % (int(np.isfinite(pd_oof[tr_i]).sum()), len(tr_i)))

    # 全量危险头（运行时用的那个）—— 用来检查 oof 与它的尺度是否一致
    m_d_full = ridge_fit(D[tr_i[ok[tr_i]]], yh[tr_i[ok[tr_i]]], l2=L2)
    pd_full = np.full(len(q), np.nan)
    pd_full[te_i] = ridge_pred(m_d_full, D[te_i])
    a = pd_oof[tr_i][np.isfinite(pd_oof[tr_i])]
    b = pd_full[te_i][np.isfinite(pd_full[te_i])]
    print('  oof  预测：均值 %+0.3f  std %.3f' % (a.mean(), a.std()))
    print('  全量 预测：均值 %+0.3f  std %.3f' % (b.mean(), b.std()))
    print('  ⇒ 尺度差异 %.2f 倍（组内相对列不受影响）'
          % (b.std() / max(a.std(), 1e-9)))

    # ---------- 选列（沿用原规则，只在训练集上算） ----------
    sig = np.array([within_abs_corr(F[:, j], q, ptr, tr_ids)
                    for j in range(n_t + n_a)])
    top = list(np.argsort(-sig)[:TOPK_COLS])
    rel_of = {}
    for j in range(n_t):
        rel_of[j] = n_t + n_a + j
    for j in range(n_a):
        rel_of[n_t + j] = 2 * n_t + n_a + j
    base_cols = sorted(set(top) | {rel_of[j] for j in top if j in rel_of})
    print('\n基准设计 %d 维' % len(base_cols))

    # ---------- 三种设计 ----------
    # 布局：[86 维原样 | 86 = pd_raw | 87 = pd_rel]
    F2 = np.concatenate([
        F,
        np.nan_to_num(pd_oof, nan=0.0).reshape(-1, 1),
        np.nan_to_num(pd_rel(np.nan_to_num(pd_oof, nan=0.0), ptr), nan=0.0).reshape(-1, 1),
    ], axis=1)

    print('\n' + '=' * 74)
    print('设计对照（留出集，标签 = Mortal Q 值）')
    print('=' * 74)
    r0 = eval_cols('① 基准（无危险列）', F, q, tr_i, te_i, ptr, te_ids, q, dcost,
                   cols=base_cols)

    def eval_with(name, cols):
        return eval_cols(name, F2[:, cols], q, tr_i, te_i, ptr, te_ids, q,
                         dcost, cols=cols)

    r1 = eval_with('② 基准 + pd_rel', base_cols + [87])
    r2 = eval_with('③ 基准 + pd_raw + pd_rel', base_cols + [86, 87])
    r3 = eval_with('④ 全部 43 原始 + pd_rel', sorted(set(
        range(n_t + n_a)) | {rel_of[j] for j in range(n_t + n_a)} | {87}))

    # ---------- 双半区 ----------
    def halves(r, tag):
        sd = np.array([int(seed[i]) for i in te_ids
                       if ptr[i + 1] - ptr[i] >= 2])
        # eval_cols 的 ql 顺序与上面一致（跳过 K<2 的）
        n = min(len(sd), len(r['ql']))
        sd, ql = sd[:n], r['ql'][:n]
        games = sorted(set(sd.tolist()))
        h = len(games) // 2
        m1 = np.array([g in set(games[:h]) for g in sd])
        d = ql - r0['ql'][:n]
        print('  %-26s 半区1 ΔQ %+0.4f  半区2 ΔQ %+0.4f'
              % (tag, d[m1].mean(), d[~m1].mean()))

    print('\n  双半区（ΔQ 相对①）：')
    for r in (r1, r2, r3):
        halves(r, r['name'])

    # ---------- 保存最好的 ----------
    best = min((r1, r2, r3), key=lambda r: r['q'])
    if best['q'] < r0['q'] - 1e-4:
        cols = list(best['cols'])
        path = os.path.join(CKPT, '%s_value.npz' % args.out_prefix)
        np.savez(path, w=best['m']['w'], b=np.asarray([best['m']['b']]),
                 mu=best['m']['mu'], sd=best['m']['sd'],
                 cols=np.asarray(cols, dtype=np.int64),
                 meta=np.asarray([json.dumps(dict(
                     role='value', layout='G+danger', use_danger=1,
                     danger_col='pd_rel' if 87 in cols else '',
                     n_cols=len(cols),
                     **{k: best[k] for k in ('rho', 'q', 'dv', 'dd')}))]))
        print('\n→ %s（%d 维，含危险列）' % (path, len(cols)))
        # 危险头也存一份，运行时成对加载
        np.savez(os.path.join(CKPT, '%s_danger.npz' % args.out_prefix),
                 w=m_d_full['w'], b=np.asarray([m_d_full['b']]),
                 mu=m_d_full['mu'], sd=m_d_full['sd'],
                 cols=np.arange(D.shape[1], dtype=np.int64),
                 meta=np.asarray([json.dumps({'role': 'danger', 'layout': 'D'})]))
        print('→ %s' % os.path.join(CKPT, '%s_danger.npz' % args.out_prefix))
    else:
        print('\n⇒ 危险列没有带来改善，不保存')

    json.dump({r['name']: {k: r[k] for k in ('rho', 'q', 'dv', 'dd')}
               for r in (r0, r1, r2, r3)},
              io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print('→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())


# ---------------------------------------------------------------- 共用工具
def value_matrix(F, ptr, value_path, danger_path=None):
    """构造「值头的输入矩阵」（含危险列，若 ckpt 声明 use_danger）。

    离线工具（policy_free / analyze_value）必须走这个函数，
    否则会漏掉第 86/87 列，值头拿到的是错位的特征。
    返回 (矩阵, cols)。
    """
    z = np.load(value_path, allow_pickle=True)
    cols = z['cols'].astype(np.int64)
    meta = {}
    try:
        meta = json.loads(str(z['meta'][0]))
    except Exception:
        pass
    M = F
    if int(meta.get('use_danger', 0) or 0):
        if danger_path is None:
            danger_path = value_path.replace('_value.npz', '_danger.npz')
        zd = np.load(danger_path, allow_pickle=True)
        md = {'w': zd['w'], 'b': float(zd['b'][0]),
              'mu': zd['mu'], 'sd': zd['sd']}
        D = design_d(F, ptr)
        pd = ridge_pred(md, D)
        M = np.concatenate([F, pd.reshape(-1, 1),
                            pd_rel(pd, ptr).reshape(-1, 1)], axis=1)
    return M, cols
