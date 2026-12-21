# -*- coding: utf-8 -*-
"""MLP 最后一轮：多 seed 集成 + listwise（softmax）损失。

★★ 为什么还要再跑一轮 ★★
`train_nn_v3.py` 里 `ens_lr`（lin_rank + mlp_rank）拿到 ρ 0.7455 / Q 0.4576，
已经是**可部署头**里最好的。但那个 MLP 只训了 1 个 seed、60 epoch、
隐层 (64,32)，远没到它的极限。三件事都便宜：
  1. **多 seed 平均**：MLP 方差大，3~5 个 seed 平均通常能稳定赚 ρ。
  2. **listwise 损失**：MSE-on-rank 让每个候选独立拟合一个标量，
     而决策只关心「相对顺序」。softmax 交叉熵直接对整块候选建模：
         p_i = softmax(s_i)，target = softmax(q_i / τ)
     这是 ListNet 的软标签版本，与评测指标（argmax）对齐更直接。
  3. **两种损失再集成**：rank 回归抓「差多少名」，listwise 抓「谁第一」。

★★ 为什么 τ 要扫 ★★
q 的组内标准差中位 2.2 点、p90 5.2 点。τ 太小 → 目标退化成 one-hot，
只学最优那一个，浪费其余排序信息；τ 太大 → 目标接近均匀，梯度被摊平。
所以 τ ∈ {1, 2, 5} 都试。

★★ 部署约束（贯穿全程）★★
· 只用 **raw 特征 + 池内归一化目标**，不做特征去均值
  —— 运行时 `filtered_results` 可能是子集，去均值基准会漂。
· 权重导出为纯 numpy 矩阵，引擎不需要 torch / sklearn。

用法：
  python train_mlp_v4.py
"""
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd  # noqa: E402
from grid_oof import spearman, paired_t  # noqa: E402
from train_nn_v3 import make_rank_target  # noqa: E402


def build_data():
    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    z = np.load(os.path.join(HERE, 'buffer', 'j1_oof.npz'), allow_pickle=True)
    q = d['q'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    F = build_design_pd(d['feats'].astype(np.float64),
                        d['aux'].astype(np.float64), ptr)
    pd = np.nan_to_num(z['pd'].astype(np.float64), nan=0.0)
    cols = z['cols'].astype(np.int64)
    rel = np.zeros(len(q))
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        p = pd[s:e]
        mn, mx = p.min(), p.max()
        rel[s:e] = (p - mn) / (mx - mn) if mx - mn > 1e-6 else 0.0
    F2 = np.concatenate([F, pd.reshape(-1, 1), rel.reshape(-1, 1)], axis=1)
    return dict(q=q, ptr=ptr, seed=seed, X=F2[:, cols], rel=rel,
                hz=hz, dcost=np.where(np.isfinite(hv), hz * hv, 0.0), cols=cols)


def mlp_fit_predict(Xtr, ytr, Xte, ptr, tr_ids, te_ids,
                    hidden=(96, 48), epochs=80, lr=2.5e-3, l2=1e-4,
                    seed=0, loss='mse', tau=2.0):
    """训练 MLP 并返回 (测试预测, 权重字典)。loss ∈ {'mse','listwise'}。"""
    import torch
    torch.manual_seed(seed)
    d = Xtr.shape[1]
    net = torch.nn.Sequential(
        torch.nn.Linear(d, hidden[0]), torch.nn.ReLU(),
        torch.nn.Linear(hidden[0], hidden[1]), torch.nn.ReLU(),
        torch.nn.Linear(hidden[1], 1))
    opt = torch.optim.Adam(net.parameters(), lr=lr, weight_decay=l2)
    Xt = torch.tensor(Xtr, dtype=torch.float32)
    yt = torch.tensor(ytr, dtype=torch.float32)

    # listwise 需要「决策边界 → 样本下标」，训练集内重建
    if loss == 'listwise':
        # tr_ids 里的 ptr 是全局下标；Xtr 按 tr_ids 顺序拼成
        segs, off = [], 0
        for i in tr_ids:
            n = int(ptr[i + 1] - ptr[i])
            segs.append((off, off + n))
            off += n
        qq = np.asarray(ytr, dtype=np.float64)
        tgt = []
        for (a, b) in segs:
            v = qq[a:b]
            t = np.exp((v - v.max()) / tau)
            tgt.append(t / t.sum())
        # 各段长度不一，用 flat 拼接 + index 做 softmax
        seg_idx = torch.zeros(len(Xt), dtype=torch.long)
        for k, (a, b) in enumerate(segs):
            seg_idx[a:b] = k
        tgt_flat = torch.tensor(np.concatenate(tgt), dtype=torch.float32)
        n_seg = len(segs)
        n_in_seg = torch.tensor([b - a for (a, b) in segs], dtype=torch.float32)

    n = len(Xt)
    batch = 8192
    for ep in range(epochs):
        perm = torch.randperm(n)
        for k in range(0, n, batch):
            idx = perm[k:k + batch]
            opt.zero_grad()
            s = net(Xt[idx]).ravel()
            if loss == 'mse':
                loss_v = torch.nn.functional.mse_loss(s, yt[idx])
            else:
                # 段内 softmax 交叉熵；batch 内段不完整时按段重新归一
                # 简化：对整个 batch 按 seg 做 logsumexp 归一
                mx = torch.full((n_seg,), -1e9)
                mx.scatter_reduce_(0, seg_idx[idx], s, reduce='amax',
                                   include_self=True)
                e = torch.exp(s - mx[seg_idx[idx]])
                den = torch.zeros(n_seg).scatter_add_(0, seg_idx[idx], e)
                logp = s - mx[seg_idx[idx]] - torch.log(den[seg_idx[idx]] + 1e-9)
                # 目标按 batch 内可见部分重新归一
                tw = tgt_flat[idx]
                tw_sum = torch.zeros(n_seg).scatter_add_(0, seg_idx[idx], tw)
                w = tw / (tw_sum[seg_idx[idx]] + 1e-9)
                loss_v = -(w * logp).sum() / max(n_seg, 1)
            loss_v.backward()
            opt.step()
    net.eval()
    with torch.no_grad():
        p = net(torch.tensor(Xte, dtype=torch.float32)).numpy().ravel()
    W = {}
    i = 0
    for m in net:
        if isinstance(m, torch.nn.Linear):
            W['W%d' % (i + 1)] = m.weight.detach().numpy().T.copy()
            W['b%d' % (i + 1)] = m.bias.detach().numpy().copy()
            i += 1
    return p, W


def np_forward(W, X):
    h = np.maximum(X @ W['W1'] + W['b1'], 0)
    h = np.maximum(h @ W['W2'] + W['b2'], 0)
    return (h @ W['W3'] + W['b3']).ravel()


def main():
    import train_pairwise as TP
    from train_danger import ridge_fit, ridge_pred

    D = build_data()
    q, ptr, seed, X, rel = D['q'], D['ptr'], D['seed'], D['X'], D['rel']
    hz, dcost = D['hz'], D['dcost']
    n_dec = len(ptr) - 1
    ids = [i for i in range(n_dec) if ptr[i + 1] - ptr[i] >= 2
           and np.isfinite(X[ptr[i]:ptr[i + 1]]).all()]
    games = np.array(sorted({int(seed[i]) for i in ids}))
    np.random.default_rng(20261028).shuffle(games)
    folds = [set(games[k::5].tolist()) for k in range(5)]
    rk = make_rank_target(q, ptr, ids)

    def rows_of(dd):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in dd])

    all_i = rows_of(ids)
    keys = ['lin_rank', 'lin_pw', 'mlp_rank_s0', 'mlp_rank_s1', 'mlp_rank_s2',
            'mlp_rank_avg', 'mlp_lw2', 'mlp_lw5', 'mlp_lw1',
            'ens_a', 'ens_b', 'ens_c']
    pv = {k: np.full(len(q), np.nan) for k in keys}

    print('5 折 × 多配置（预计 6~8 分钟）')
    t0 = time.time()
    for k, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        rtr, rte = rows_of(tr), rows_of(te)

        pv['lin_rank'][rte] = ridge_pred(
            ridge_fit(X[rtr], rk[rtr], l2=3.0), X[rte])
        TP.ptr_global = ptr
        mp = TP.fit_pairwise(X, q, ptr, tr, iters=400, lr=0.05)
        pv['lin_pw'][rte] = TP.pred(mp, X[rte])

        for s in range(3):
            p, _ = mlp_fit_predict(X[rtr], rk[rtr], X[rte], ptr, tr, te,
                                   seed=s * 17 + k, loss='mse')
            pv['mlp_rank_s%d' % s][rte] = p
        for tau, nm in ((1.0, 'mlp_lw1'), (2.0, 'mlp_lw2'), (5.0, 'mlp_lw5')):
            p, _ = mlp_fit_predict(X[rtr], q[rtr], X[rte], ptr, tr, te,
                                   seed=5 + k, loss='listwise', tau=tau)
            pv[nm][rte] = p
        print('  折%d 完成（%.0fs）' % (k, time.time() - t0), flush=True)

    pv['mlp_rank_avg'] = (pv['mlp_rank_s0'] + pv['mlp_rank_s1']
                          + pv['mlp_rank_s2']) / 3.0

    def z_in(v):
        o = v.copy()
        for i in ids:
            s, e = ptr[i], ptr[i + 1]
            seg = o[s:e]
            sd = seg.std()
            o[s:e] = (seg - seg.mean()) / (sd if sd > 1e-9 else 1.0)
        return o

    z = {k: z_in(pv[k]) for k in keys}
    pv['ens_a'] = 0.5 * z['mlp_rank_avg'] + 0.5 * z['lin_pw']
    pv['ens_b'] = (z['mlp_rank_avg'] + z['mlp_lw2'] + z['lin_pw']) / 3.0
    pv['ens_c'] = (z['mlp_rank_avg'] + z['mlp_lw2'] + z['lin_rank']
                   + z['lin_pw']) / 4.0

    def evaluate(v, lam=0.0):
        dq = np.zeros(len(ids)); rl = np.full(len(ids), np.nan)
        dh = np.zeros(len(ids)); dd = np.zeros(len(ids))
        for m, i in enumerate(ids):
            s, e = ptr[i], ptr[i + 1]
            b = s + int(np.argmax(q[s:e]))
            sc = v[s:e] - lam * rel[s:e] if lam > 0 else v[s:e]
            j = s + int(np.argmax(sc))
            dq[m] = q[b] - q[j]; dh[m] = hz[j]
            dd[m] = dcost[b] - dcost[j]
            rl[m] = spearman(v[s:e], q[s:e])
        return dq, rl, dh, dd

    print('\n' + '=' * 96)
    print('λ=0 全对照（参照：GBM-rank 0.4317/+0.7512/0.01021；GBM-ens3 0.4077/+0.7519/0.00987）')
    print('=' * 96)
    print('  %-16s %10s %10s %10s' % ('头', 'Q损失', 'ρ', '点炮率'))
    res = {}
    for nm in keys:
        res[nm] = evaluate(pv[nm], 0.0)
        print('  %-16s %10.4f %+10.4f %10.5f'
              % (nm, res[nm][0].mean(), np.nanmean(res[nm][1]), res[nm][2].mean()))

    gid = np.array([int(seed[i]) for i in ids])
    ug = np.array(sorted(set(gid.tolist())))
    grp = {s: np.where(gid == s)[0] for s in ug}

    def gm(v):
        return np.array([np.nanmean(v[grp[s]]) for s in ug])

    print('\n  相对 lin_pw 的配对检验：')
    for nm in ('mlp_rank_avg', 'mlp_lw2', 'ens_a', 'ens_b', 'ens_c'):
        a_q = res[nm][0] - res['lin_pw'][0]
        a_r = res[nm][1] - res['lin_pw'][1]
        t1, p1 = paired_t(gm(a_q)); t2, p2 = paired_t(gm(a_r))
        print('    %-14s ΔQ %+0.4f (t=%+0.2f p=%.3f)  Δρ %+0.4f (t=%+0.2f p=%.4f)'
              % (nm, a_q.mean(), t1, p1, np.nanmean(a_r), t2, p2))

    print('\n  两半区（λ=0，Δ 相对 lin_pw）：')
    g2 = ug.copy(); np.random.default_rng(7).shuffle(g2)
    h1 = set(g2[:len(g2) // 2].tolist())
    m1 = np.array([int(seed[i]) in h1 for i in ids])
    for nm in ('mlp_rank_avg', 'mlp_lw2', 'ens_a', 'ens_b', 'ens_c'):
        a_q = res[nm][0] - res['lin_pw'][0]
        a_r = res[nm][1] - res['lin_pw'][1]
        print('  %-14s ΔQ 半区1 %+0.4f / 半区2 %+0.4f    Δρ %+0.4f / %+0.4f'
              % (nm, a_q[m1].mean(), a_q[~m1].mean(),
                 np.nanmean(a_r[m1]), np.nanmean(a_r[~m1])))

    print('\n  λ 扫描（z 尺度，λ 序列 0/0.1/0.3/0.6/1.0）：')
    for nm in ('lin_pw', 'mlp_rank_avg', 'ens_b', 'ens_c'):
        cells = []
        for lam in (0.0, 0.1, 0.3, 0.6, 1.0):
            dq, rl, dh, dd = evaluate(pv[nm], lam)
            cells.append('%5.3f/%6.4f' % (dq.mean(), dh.mean()))
        print('  %-14s %s' % (nm, '  '.join(cells)))

    # 通道分解
    print('\n  通道分解（剩余损失里打点 vs 放铳）：')
    for nm in ('lin_pw', 'ens_b', 'ens_c'):
        dq, rl, dh, dd = res[nm]
        v = dq - dd
        print('    %-10s 打点 %+0.4f（%.0f%%）  放铳 %+0.4f（%.0f%%）'
              % (nm, v.mean(), 100 * v.mean() / dq.mean(),
                 dd.mean(), 100 * dd.mean() / dq.mean()))

    # 导出：mlp_rank 3 seed + listwise，全量训练
    print('\n全量训练导出权重…')
    t0 = time.time()
    for s in range(3):
        _, W = mlp_fit_predict(X[all_i], rk[all_i], X[all_i][:5], ptr, ids, ids,
                               seed=s * 17 + 99, loss='mse')
        np.savez(os.path.join(HERE, 'ckpt', 'rank_mlp_s%d.npz' % s), **W,
                 cols=D['cols'])
    _, W = mlp_fit_predict(X[all_i], q[all_i], X[all_i][:5], ptr, ids, ids,
                           seed=199, loss='listwise', tau=2.0)
    np.savez(os.path.join(HERE, 'ckpt', 'lw_mlp.npz'), **W, cols=D['cols'])
    print('  导出完成（%.0fs）' % (time.time() - t0))
    return 0


if __name__ == '__main__':
    sys.exit(main())
