# -*- coding: utf-8 -*-
"""把「组内秩目标」搬到**可部署**的模型上：线性 与 纯-numpy MLP。

★★ 为什么必须做这一步 ★★
`train_gbm_v2.py` 里 rank 目标（组内秩 → [−1,1]）拿到 Q 0.4317 / ρ 0.7512，
比部署中的线性头好一大截。但 GBM 的部署代价高：
  · 引擎要 import sklearn 并 pickle 反序列化（版本漂移 = 静默错分）
  · `neural_brain._read` 只认 w/b/mu/sd 的 npz 格式
  · 组内去均值依赖「拿到完整候选池」，而运行时 `filtered_results`
    在 base_shanten≤2 时是**子集**，去均值的基准会漂

所以这里测两条零风险路线：
  A. **线性 + rank 目标**：格式完全不变，只是换了训练目标。
  B. **MLP（2 隐层）+ rank 目标**：权重是纯 numpy 矩阵，导出成
     W1/b1/W2/b2/W3/b3 就能用 `Z@W+b` 逐层算，不需要 torch/sklearn。
     而且 MLP 天然支持**不做特征去均值**（用 raw 特征 + rank 目标），
     这样运行时只依赖「候选池内的秩尺度」，与池大小无关。

★★ 一个关键的设计选择 ★★
rank 目标天然是**池内相对量**：y = 组内秩归一化到 [−1,1]。
这正好匹配运行时语义 —— 模型的工作就是「在当前给我的这堆候选里排序」，
不管这堆是 11 个还是 3 个。所以：
  · 训练用 raw 特征 + rank 目标（不去均值）
  · 预测输出直接就是 [−1,1] 尺度的排序分
  · 危险闸门的 λ 必须重标定（输出尺度从「点」变成「秩」）

用法：
  python train_nn_v3.py
"""
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd  # noqa: E402
from grid_oof import spearman, paired_t  # noqa: E402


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
    X = F2[:, cols]
    return dict(q=q, ptr=ptr, seed=seed, X=X, pd=pd, rel=rel,
                hz=hz, dcost=np.where(np.isfinite(hv), hz * hv, 0.0), cols=cols)


def make_rank_target(q, ptr, ids):
    rk = np.zeros(len(q))
    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        v = q[s:e]
        order = np.argsort(np.argsort(v, kind='stable'), kind='stable')
        rk[s:e] = (order / max(e - s - 1, 1)) * 2.0 - 1.0
    return rk


def train_mlp(Xtr, ytr, Xte, hidden=(64, 32), epochs=60, lr=3e-3,
              l2=1e-4, seed=0, batch=4096):
    """纯 numpy 可导出的 MLP：Linear→ReLU→Linear→ReLU→Linear。"""
    import torch
    torch.manual_seed(seed)
    dev = 'cpu'
    d = Xtr.shape[1]
    net = torch.nn.Sequential(
        torch.nn.Linear(d, hidden[0]), torch.nn.ReLU(),
        torch.nn.Linear(hidden[0], hidden[1]), torch.nn.ReLU(),
        torch.nn.Linear(hidden[1], 1))
    opt = torch.optim.Adam(net.parameters(), lr=lr, weight_decay=l2)
    Xt = torch.tensor(Xtr, dtype=torch.float32, device=dev)
    yt = torch.tensor(ytr.reshape(-1, 1), dtype=torch.float32, device=dev)
    n = len(Xt)
    for ep in range(epochs):
        perm = torch.randperm(n, device=dev)
        for k in range(0, n, batch):
            idx = perm[k:k + batch]
            opt.zero_grad()
            loss = torch.nn.functional.mse_loss(net(Xt[idx]), yt[idx])
            loss.backward()
            opt.step()
    net.eval()
    with torch.no_grad():
        p = net(torch.tensor(Xte, dtype=torch.float32, device=dev)).numpy().ravel()
    W = {}
    i = 0
    for m in net:
        if isinstance(m, torch.nn.Linear):
            W['W%d' % (i + 1)] = m.weight.detach().numpy().T.copy()
            W['b%d' % (i + 1)] = m.bias.detach().numpy().copy()
            i += 1
    return p, W


def np_forward(W, X):
    """验证导出权重与 torch 前向逐位一致。"""
    h = X @ W['W1'] + W['b1']
    h = np.maximum(h, 0)
    h = h @ W['W2'] + W['b2']
    h = np.maximum(h, 0)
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

    def rows_of(dd):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in dd])

    all_i = rows_of(ids)
    games = np.array(sorted({int(seed[i]) for i in ids}))
    np.random.default_rng(20261028).shuffle(games)
    folds = [set(games[k::5].tolist()) for k in range(5)]

    rk = make_rank_target(q, ptr, ids)
    mu_in = np.zeros(len(q)); sd_in = np.zeros(len(q))
    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        mu_in[s:e] = q[s:e].mean()
        sd = q[s:e].std()
        sd_in[s:e] = sd if sd > 1e-9 else 1.0
    sd_med = float(np.median(sd_in[all_i]))

    pv = {k: np.full(len(q), np.nan) for k in
          ('lin_rank', 'mlp_rank', 'lin_pw', 'ens_lr', 'ens_mix')}

    print('5 折训练（线性 rank / MLP rank / 线性 pairwise）')
    t0 = time.time()
    W_last = None
    for k, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        rtr, rte = rows_of(tr), rows_of(te)

        # A. 线性 + rank 目标
        m = ridge_fit(X[rtr], rk[rtr], l2=3.0)
        pv['lin_rank'][rte] = ridge_pred(m, X[rte])

        # B. MLP + rank 目标（raw 特征，不去均值）
        p, W = train_mlp(X[rtr], rk[rtr], X[rte], seed=k)
        pv['mlp_rank'][rte] = p
        if k == 0:
            chk = np_forward(W, X[rte][:2000])
            print('  导出权重 vs torch 最大偏差 %.2e'
                  % float(np.abs(chk - p[:2000]).max()))
            W_last = W

        # C. 线性 pairwise（参照）
        TP.ptr_global = ptr
        mp = TP.fit_pairwise(X, q, ptr, tr, iters=400, lr=0.05)
        pv['lin_pw'][rte] = TP.pred(mp, X[rte])
        print('  折%d 完成（%.0fs）' % (k, time.time() - t0), flush=True)

    def z_in(v):
        o = v.copy()
        for i in ids:
            s, e = ptr[i], ptr[i + 1]
            seg = o[s:e]
            sd = seg.std()
            o[s:e] = (seg - seg.mean()) / (sd if sd > 1e-9 else 1.0)
        return o

    zz = {k: z_in(pv[k]) for k in pv}
    pv['ens_lr'] = 0.5 * zz['lin_rank'] + 0.5 * zz['mlp_rank']
    pv['ens_mix'] = (zz['lin_rank'] + zz['mlp_rank'] + zz['lin_pw']) / 3.0

    def evaluate(v, lam):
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

    print('\n' + '=' * 92)
    print('λ=0 对照（GBM rank 参照：Q 0.4317 / ρ +0.7512 / 点炮率 0.01021）')
    print('=' * 92)
    print('  %-10s %10s %10s %10s' % ('头', 'Q损失', 'ρ', '点炮率'))
    res = {}
    for nm in ('lin_pw', 'lin_rank', 'mlp_rank', 'ens_lr', 'ens_mix'):
        dq, rl, dh, dd = evaluate(pv[nm], 0.0)
        res[nm] = (dq, rl, dh, dd)
        print('  %-10s %10.4f %+10.4f %10.5f' % (nm, dq.mean(), np.nanmean(rl), dh.mean()))

    gid = np.array([int(seed[i]) for i in ids])
    ug = np.array(sorted(set(gid.tolist())))
    grp = {s: np.where(gid == s)[0] for s in ug}

    def gm(v):
        return np.array([np.nanmean(v[grp[s]]) for s in ug])

    print('\n  相对线性 pairwise：')
    for nm in ('lin_rank', 'mlp_rank', 'ens_lr', 'ens_mix'):
        a_q = res[nm][0] - res['lin_pw'][0]
        a_r = res[nm][1] - res['lin_pw'][1]
        t1, p1 = paired_t(gm(a_q)); t2, p2 = paired_t(gm(a_r))
        print('    %-9s ΔQ %+0.4f (t=%+0.2f p=%.3f)  Δρ %+0.4f (t=%+0.2f p=%.4f)'
              % (nm, a_q.mean(), t1, p1, np.nanmean(a_r), t2, p2))

    print('\n  λ 扫描（输出已是秩尺度，λ 必须重标定）：')
    for nm in ('lin_rank', 'mlp_rank', 'ens_mix'):
        cells = []
        for lam in (0.0, 0.02, 0.05, 0.1, 0.2, 0.4):
            dq, rl, dh, dd = evaluate(pv[nm], lam)
            cells.append('%5.3f/%6.4f' % (dq.mean(), dh.mean()))
        print('  %-10s %s' % (nm, '  '.join(cells)))
    print('  （每格：Q损失/点炮率；λ 序列 0/0.02/0.05/0.1/0.2/0.4）')

    print('\n  两半区稳健性（λ=0，Δ 相对线性 pairwise）：')
    g2 = ug.copy(); np.random.default_rng(7).shuffle(g2)
    h1 = set(g2[:len(g2) // 2].tolist())
    m1 = np.array([int(seed[i]) in h1 for i in ids])
    for nm in ('lin_rank', 'mlp_rank', 'ens_lr', 'ens_mix'):
        a_q = res[nm][0] - res['lin_pw'][0]
        a_r = res[nm][1] - res['lin_pw'][1]
        print('  %-10s ΔQ 半区1 %+0.4f / 半区2 %+0.4f    Δρ 半区1 %+0.4f / 半区2 %+0.4f'
              % (nm, a_q[m1].mean(), a_q[~m1].mean(),
                 np.nanmean(a_r[m1]), np.nanmean(a_r[~m1])))

    # 全量训练 MLP 并导出（供部署）
    print('\n全量训练 MLP 以导出权重…')
    p_all, W = train_mlp(X[all_i], rk[all_i], X[all_i][:5], seed=99, epochs=70)
    out = os.path.join(HERE, 'ckpt', 'rank_mlp_weights.npz')
    np.savez(out, **W, cols=D['cols'],
             meta=np.asarray(['{"role":"value","loss":"within_decision_rank",'
                              '"hidden":[64,32],"target":"rank[-1,1]",'
                              '"pool_invariant":true}']))
    print('→ %s' % out)
    print('  层形状：' + '  '.join('%s%s' % (k, v.shape) for k, v in W.items()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
