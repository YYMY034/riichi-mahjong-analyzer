# -*- coding: utf-8 -*-
"""剩余损失的天花板诊断：现在的 0.52~0.59 Q 损失里，还有多少是**模型能学到的**？

★★ 为什么先做这个，而不是直接换损失函数 ★★
换损失、加特征、加容量，都是「假设瓶颈在模型」。但如果瓶颈在**信息**——
即给定这些特征，任何模型都分不清谁该赢——那所有改进都是徒劳，
只是把过拟合挪个位置。所以先量天花板，再决定往哪走。

★★ 四个量 ★★
1. **in-sample 损失**（全量训练、全量评测）：模型的**容量上限**。
   线性模型在 26856 行 / 86 维上几乎必然过拟合到接近 0，
   所以这个数只用来确认「实现没 bug」，不用来当上界。
2. **泛化 gap** = oof 损失 − in-sample 损失。gap 大 → 加正则/加数据有效；
   gap 小 → 过拟合不是问题，信息才是。
3. **损失集中度**：ΔQ 的重尾到底多重？前 1% 的决策贡献多少损失？
   如果 80% 的损失来自 20 个决策，那「平均 ΔQ 降 0.07」这种结论
   本质是在描述这 20 个决策的运气，不是策略水平。
4. **不可约损失**：把 q 量化到 ε 后，允许模型在 ε 内随便排，
   算出的最小损失就是「分辨率极限」。它告诉我们
   有多少 ΔQ 是**本来就无法分辨**的小差距。

★★ 还有一个「特征够不够」的直接检验 ★★
**决策内残差的可解释度**：对每个决策，看 q 的组内方差有多少能被
特征解释（组内 R²）。如果组内 R² 只有 0.3，说明 70% 的候选间差异
特征根本没描述——那答案就是「加特征」，不是「换损失」。

用法：
  python diag_headroom.py
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd  # noqa: E402
from train_danger import ridge_fit, ridge_pred  # noqa: E402
from grid_oof import paired_t, spearman  # noqa: E402


def load():
    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    z = np.load(os.path.join(HERE, 'buffer', 'j1_oof.npz'), allow_pickle=True)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    Fm = d['feats'].astype(np.float64)
    Am = d['aux'].astype(np.float64)
    F = build_design_pd(Fm, Am, ptr)
    pd = z['pd'].astype(np.float64)
    cols = z['cols'].astype(np.int64)
    pf = np.nan_to_num(pd, nan=0.0)
    # 87 维：与 train_joint 同构
    F2 = np.concatenate([F, pf.reshape(-1, 1), pf.reshape(-1, 1)], axis=1)
    F2[:, 86] = pf
    F2[:, 87] = 0.0  # pd_rel 需要 ptr，下面补
    # pd_rel：决策内 min-max 归一化
    n_dec = len(ptr) - 1
    rel = np.zeros(len(q))
    for i in range(n_dec):
        s, e = ptr[i], ptr[i + 1]
        p = pf[s:e]
        mn, mx = p.min(), p.max()
        rel[s:e] = (p - mn) / (mx - mn) if mx - mn > 1e-6 else 0.0
    F2[:, 87] = rel
    X = F2[:, cols]
    return dict(q=q, hz=hz, hv=hv, ptr=ptr, seed=seed, X=X, pd=pd, cols=cols,
                F=F, dcost=np.where(np.isfinite(hv), hz * hv, 0.0))


def main():
    D = load()
    q, ptr, seed, X = D['q'], D['ptr'], D['seed'], D['X']
    n_dec = len(ptr) - 1

    ids = [i for i in range(n_dec) if ptr[i + 1] - ptr[i] >= 2
           and np.isfinite(X[ptr[i]:ptr[i + 1]]).all()]
    print('决策 %d / 候选行 %d / 特征 %d 维' % (len(ids), X.shape[0], X.shape[1]))

    sz = np.array([ptr[i + 1] - ptr[i] for i in ids])
    print('候选数：中位 %d  均值 %.2f  max %d'
          % (np.median(sz), sz.mean(), sz.max()))

    def rows_of(dd):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in dd])

    # ============================================================
    # 1. in-sample vs oof 的泛化 gap
    # ============================================================
    print('\n' + '=' * 84)
    print('1. 泛化 gap（同一线性 ridge，全量训练 vs 5 折 oof）')
    print('=' * 84)
    all_i = rows_of(ids)
    m_full = ridge_fit(X[all_i], q[all_i], l2=3.0)
    pv_in = ridge_pred(m_full, X)

    games = np.array(sorted({int(seed[i]) for i in ids}))
    np.random.default_rng(20261028).shuffle(games)
    folds = [set(games[k::5].tolist()) for k in range(5)]
    pv_oof = np.full(len(q), np.nan)
    for k, hold in enumerate(folds):
        tr = [i for i in ids if int(seed[i]) not in hold]
        te = [i for i in ids if int(seed[i]) in hold]
        m = ridge_fit(X[rows_of(tr)], q[rows_of(tr)], l2=3.0)
        pv_oof[rows_of(te)] = ridge_pred(m, X[rows_of(te)])

    def loss(pv):
        d = np.array([q[ptr[i] + int(np.argmax(q[ptr[i]:ptr[i + 1]]))]
                      - q[ptr[i] + int(np.argmax(pv[ptr[i]:ptr[i + 1]]))]
                      for i in ids])
        r = np.array([spearman(pv[ptr[i]:ptr[i + 1]], q[ptr[i]:ptr[i + 1]])
                      for i in ids])
        return d, r

    d_in, r_in = loss(pv_in)
    d_oof, r_oof = loss(pv_oof)
    print('  %-12s %10s %10s' % ('', 'Q损失', 'ρ'))
    print('  %-12s %10.4f %+10.4f' % ('in-sample', d_in.mean(), np.nanmean(r_in)))
    print('  %-12s %10.4f %+10.4f' % ('oof', d_oof.mean(), np.nanmean(r_oof)))
    print('  → 泛化 gap：Q %+0.4f  ρ %+0.4f'
          % (d_oof.mean() - d_in.mean(), np.nanmean(r_oof) - np.nanmean(r_in)))
    print('  解读：gap 大→加正则/加数据有效；gap 小→过拟合不是瓶颈，信息才是')

    # 训练集内的「完美拟合」参照：线性模型能否记住训练集
    print('\n  训练集自身（in-sample 全部 %d 行）：ρ %+.4f'
          % (len(all_i), np.nanmean(r_in)))

    # ============================================================
    # 2. 损失集中度（重尾有多重）
    # ============================================================
    print('\n' + '=' * 84)
    print('2. ΔQ 的集中度（用 oof 头）')
    print('=' * 84)
    d = d_oof[np.isfinite(d_oof)]
    tot = d.sum()
    srt = np.sort(d)[::-1]
    print('  总 ΔQ %.1f 点 / %d 个决策，均值 %.4f' % (tot, len(d), d.mean()))
    for pct in (1, 5, 10, 25, 50):
        k = max(1, int(len(srt) * pct / 100))
        print('    前 %2d%% 决策（%4d 个）贡献 %6.1f%% 的损失'
              % (pct, k, 100 * srt[:k].sum() / tot))
    print('  ΔQ 分位数：')
    for p in (50, 75, 90, 95, 99, 99.9):
        print('    p%-5s %8.2f' % (p, np.percentile(d, p)))
    print('  ΔQ == 0（选对）的决策 %d 个 = %.1f%%'
          % (int((d < 1e-9).sum()), 100 * (d < 1e-9).mean()))
    print('  ΔQ < 0.5（几乎无损）的决策 %d 个 = %.1f%%，占损失 %.1f%%'
          % (int((d < 0.5).sum()), 100 * (d < 0.5).mean(),
             100 * d[d < 0.5].sum() / tot))
    print('  ΔQ > 10（重创）的决策 %d 个 = %.1f%%，占损失 %.1f%%'
          % (int((d > 10).sum()), 100 * (d > 10).mean(),
             100 * d[d > 10].sum() / tot))

    # ============================================================
    # 3. 不可约损失（分辨率极限）
    # ============================================================
    print('\n' + '=' * 84)
    print('3. 分辨率极限：允许在 ε 内随便排时的最小 ΔQ')
    print('=' * 84)
    print('  %-8s %12s %12s' % ('ε(点)', '最小ΔQ', '相对现值'))
    base = d_oof.mean()
    for eps in (0.1, 0.5, 1.0, 2.0, 5.0):
        mn = 0.0
        for i in ids:
            s, e = ptr[i], ptr[i + 1]
            qq = q[s:e]
            top = qq.max()
            # 只要选到 top-ε 以内的候选，就算无损
            cand = np.where(qq >= top - eps)[0]
            # 模型实际选的那个是否落在 cand 里
            j = int(np.argmax(pv_oof[s:e]))
            if j not in cand:
                mn += top - qq[j]
        print('  %-8g %12.4f %11.1f%%' % (eps, mn / len(ids), 100 * mn / len(ids) / base))
    print('  解读：ε 越大、「最小ΔQ」越接近 0，说明大部分剩余损失是**小差距**，')
    print('        任何模型都难以分辨，也不值得分辨（差 0.3 点不影响胜负）。')

    # ============================================================
    # 4. 特征对组内差异的解释度
    # ============================================================
    print('\n' + '=' * 84)
    print('4. 组内 R²：特征能解释多少候选间的 q 差异')
    print('=' * 84)
    # 组内去均值后做回归，R² = 1 - SS_res/SS_tot
    Xd = X.copy()
    qd = q.copy()
    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        Xd[s:e] -= Xd[s:e].mean(axis=0)
        qd[s:e] -= qd[s:e].mean()
    ss_tot = (qd[all_i] ** 2).sum()
    # 用 oof 预测的组内偏差
    pvd = pv_oof.copy()
    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        pvd[s:e] -= pvd[s:e].mean()
    ss_res = ((qd[all_i] - pvd[all_i]) ** 2).sum()
    r2 = 1 - ss_res / ss_tot
    print('  组内 SS_tot %.1f   SS_res %.1f' % (ss_tot, ss_res))
    print('  组内 R²（oof）= %.4f' % r2)
    print('  → 若 R² 低，说明特征没描述候选间差异，该加特征而不是换损失')

    # 组内 q 的总方差 vs 组间
    qb = np.array([q[ptr[i]:ptr[i + 1]].mean() for i in ids])
    ss_between = sum((ptr[i + 1] - ptr[i]) * (qb[k] - q[all_i].mean()) ** 2
                     for k, i in enumerate(ids))
    print('  q 的总方差分解：组间 %.1f%% / 组内 %.1f%%'
          % (100 * ss_between / (ss_between + ss_tot),
             100 * ss_tot / (ss_between + ss_tot)))

    # ============================================================
    # 5. 剩余损失按候选数 / 阶段分组
    # ============================================================
    print('\n' + '=' * 84)
    print('5. 剩余损失结构（找「还差在哪」）')
    print('=' * 84)
    turn = np.load(os.path.join(HERE, 'buffer', 'ctx_v4.npz'), allow_pickle=True)
    tl = turn['ctx'][:, 2] if 'ctx' in turn.files else None
    print('  %-16s %6s %10s %10s' % ('分组', '决策', 'Q损失', 'ρ'))
    groups = [
        ('候选≤6', np.array([ptr[i + 1] - ptr[i] <= 6 for i in ids])),
        ('候选7~12', np.array([6 < ptr[i + 1] - ptr[i] <= 12 for i in ids])),
        ('候选13~20', np.array([12 < ptr[i + 1] - ptr[i] <= 20 for i in ids])),
        ('候选>20', np.array([ptr[i + 1] - ptr[i] > 20 for i in ids])),
    ]
    if tl is not None:
        # ctx 是按决策一行，但顺序可能不同 —— 用 seed+turn 对齐太麻烦，
        # 这里直接用 real_v4 自己的 turn（全局打牌序号，仅作粗分组）
        tu = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'),
                     allow_pickle=True)['turn']
        groups += [
            ('打牌序号<10', np.array([tu[i] < 10 for i in ids])),
            ('打牌序号10~25', np.array([10 <= tu[i] < 25 for i in ids])),
            ('打牌序号≥25', np.array([tu[i] >= 25 for i in ids])),
        ]
    for nm, m in groups:
        if m.sum() < 10:
            continue
        print('  %-16s %6d %10.4f %+10.4f'
              % (nm, m.sum(), d_oof[m].mean(), np.nanmean(r_oof[m])))

    # q 差距分组：最优与次优的差距
    gap = np.array([np.sort(q[ptr[i]:ptr[i + 1]])[-1]
                    - np.sort(q[ptr[i]:ptr[i + 1]])[-2] for i in ids])
    print('\n  最优 vs 次优的 q 差距分位数：')
    for p in (10, 25, 50, 75, 90):
        print('    p%-3s %7.2f 点' % (p, np.percentile(gap, p)))
    tight = gap < 1.0
    print('  差距 <1 点（几乎并列）的决策 %d 个 = %.1f%%'
          % (tight.sum(), 100 * tight.mean()))
    if tight.sum() > 10:
        print('    这些决策的 Q损失 %.4f / ρ %+.4f'
              % (d_oof[tight].mean(), np.nanmean(r_oof[tight])))
        print('    其余决策的 Q损失 %.4f / ρ %+.4f'
              % (d_oof[~tight].mean(), np.nanmean(r_oof[~tight])))

    print('\n' + '=' * 84)
    print('结论')
    print('=' * 84)
    print('  · 泛化 gap 小 → 加容量没用，要加**信息**（特征/数据）')
    print('  · 组内 R² 低 → 特征没描述候选间差异')
    print('  · 损失高度集中 → 平均 ΔQ 的显著性检验不可信，要看集中度')
    return 0


if __name__ == '__main__':
    sys.exit(main())
