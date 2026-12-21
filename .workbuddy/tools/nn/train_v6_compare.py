# -*- coding: utf-8 -*-
"""`real_v4`（2440 决策）vs `real_v6`（4348 决策）—— 同一套口径下"多数据有没有用"。

★★ 为什么要单独跑这一份★★
2026-10-28 之前"加数据无用"的结论来自 `learning_curve.py`：固定 86 维 + **岭回归**，
在 `real_v3` 上 137 局就饱和（137→274 局 ρ 只 +0.0014）。但那个实验有两个
前提已经不成立：
  1. 用的是**线性**模型。当前最优是秩目标 + MLP（OOF ρ 0.7519），
     非线性模型的样本效率完全不同，不能拿线性曲线的结论外推。
  2. 当时以为"444 个 mjson 已全用"。实测只用了 **355 局 / 2440 决策**，
     可导出上限是 **436 局 / 4348 决策** —— 少了 44%。

所以这份脚本只回答一件事：**同样的特征、同样的目标、同样的折划分，
把决策数从 2440 提到 4348，OOF 指标动不动。**

★★ 口径纪律★★
· 折划分按**局**分组（同一局的决策不跨折），种子固定，两份数据用**同一套折**。
· 评估同时给"全量"和"两份数据的**公共局**"两个口径 —— 后者才是苹果对苹果，
  因为 v6 多了 81 局，全量口径下测试集本身就变了。
· `pd`（Mortal 估的放铳概率）列来自 `j1_oof.npz`，它按行对齐 `real_v4`。
  v6 的行数不同，所以按 `(seed, turn, 候选牌码)` 三元组 join；join 不上的行
  填 0 并报出比例（`pd` 缺失只影响危险通道，不影响"数据量"这个自变量）。

用法：
  python train_v6_compare.py --npz buffer/real_v4.npz --tag v4
  python train_v6_compare.py --npz buffer/real_v6.npz --tag v6
  python train_v6_compare.py --compare v4 v6
"""
import argparse
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from train_heads import build_design_pd          # noqa: E402
from grid_oof import spearman, paired_t          # noqa: E402
from train_nn_v3 import make_rank_target         # noqa: E402

OUT = os.path.join(HERE, 'buffer', 'v6cmp')
N_FOLD = 5
FOLD_SEED = 20261028


def load_npz(path):
    d = np.load(path, allow_pickle=True)
    return dict(feats=d['feats'].astype(np.float64),
                aux=d['aux'].astype(np.float64),
                q=d['q'].astype(np.float64),
                ptr=d['ptr'].astype(np.int64),
                seed=d['seed'].astype(np.int64),
                turn=d['turn'].astype(np.int64),
                pai=np.asarray(d['pai']).astype(str),
                hz=d['hz'].astype(np.float64),
                hv=d['hv'].astype(np.float64))


def join_pd(D, pd_path, keys_path):
    """把危险头 OOF 的 pd/cols 按 (seed, turn, 候选牌) join 到目标数据集。

    `pd` 是危险头对"打这张牌会点炮"的 OOF 预测，是 `ens_b` 的一路输入。
    它按行对齐**某个** npz（`keys_path`），v6 的行数不同，直接切片会错位，
    所以必须按语义键 join。

    ★ 关键：pd 必须在**同一份数据**上重算，不能跨版本搬。
      v5 有 65% 的决策挂在错误的事件下标上（我方 trigger_pai 是摸牌不是打牌
      → 贪心匹配整链顺移），所以 v5 的 (seed,turn,pai) 键在 v6 里大半不存在。
      跨版本 join 实测只有 13.7%，剩下的填 0 ⇒ pd 列 86% 是瞎的。
      正确做法：`train_joint_oof.py --npz buffer/real_v6.npz` 重算。
    """
    z = np.load(pd_path, allow_pickle=True)
    pd_ref = z['pd'].astype(np.float64)
    cols = z['cols'].astype(np.int64)
    ref = np.load(keys_path, allow_pickle=True)
    rptr = ref['ptr'].astype(np.int64)
    rseed = ref['seed'].astype(np.int64)
    rturn = ref['turn'].astype(np.int64)
    rpai = np.asarray(ref['pai']).astype(str)
    if len(pd_ref) != len(rpai):
        raise SystemExit('pd 行数 %d 与键源 %s 的 %d 行不匹配'
                         % (len(pd_ref), os.path.basename(keys_path), len(rpai)))

    table = {}
    for i in range(len(rptr) - 1):
        s, e = rptr[i], rptr[i + 1]
        for k in range(s, e):
            table[(int(rseed[i]), int(rturn[i]), rpai[k])] = pd_ref[k]

    pd = np.zeros(len(D['q']))
    hit = 0
    for i in range(len(D['ptr']) - 1):
        s, e = D['ptr'][i], D['ptr'][i + 1]
        for k in range(s, e):
            v = table.get((int(D['seed'][i]), int(D['turn'][i]), D['pai'][k]))
            if v is not None:
                pd[k] = v
                hit += 1
    return pd, cols, hit / max(len(pd), 1)


def build_X(D, pd, cols):
    """86 维基础设计 + [pd, 组内相对 pd]，再按 cols 取子集（与 train_mlp_v4 同构）。"""
    F = build_design_pd(D['feats'], D['aux'], D['ptr'])
    rel = np.zeros(len(D['q']))
    for i in range(len(D['ptr']) - 1):
        s, e = D['ptr'][i], D['ptr'][i + 1]
        p = pd[s:e]
        mn, mx = p.min(), p.max()
        rel[s:e] = (p - mn) / (mx - mn) if mx - mn > 1e-6 else 0.0
    F2 = np.concatenate([F, pd.reshape(-1, 1), rel.reshape(-1, 1)], axis=1)
    return F2[:, cols], rel


def folds_of(seed, ids):
    games = np.array(sorted({int(seed[i]) for i in ids}))
    np.random.default_rng(FOLD_SEED).shuffle(games)
    return [set(games[k::N_FOLD].tolist()) for k in range(N_FOLD)]


def run(npz, tag, with_pd, pd_path='', pd_keys=''):
    import train_pairwise as TP
    from train_danger import ridge_fit, ridge_pred
    from train_mlp_v4 import mlp_fit_predict

    D = load_npz(npz)
    q, ptr, seed = D['q'], D['ptr'], D['seed']
    if with_pd:
        # 默认：pd 与键源都用**本次数据**（自洽口径）。
        if not pd_path:
            cand = os.path.join(HERE, 'buffer', 'j1_oof_%s.npz' % tag)
            pd_path = cand if os.path.exists(cand) else os.path.join(
                HERE, 'buffer', 'j1_oof.npz')
        if not pd_keys:
            pd_keys = npz
        pd, cols, jr = join_pd(D, pd_path, pd_keys)
        print('   pd 源 %s / 键源 %s'
              % (os.path.basename(pd_path), os.path.basename(pd_keys)))
    else:
        pd = np.zeros(len(q))
        cols = np.arange(88)
        jr = 0.0
    X, rel = build_X(D, pd, cols)
    dcost = np.where(np.isfinite(D['hv']), D['hz'] * D['hv'], 0.0)
    hz = D['hz']

    n_dec = len(ptr) - 1
    ids = [i for i in range(n_dec)
           if ptr[i + 1] - ptr[i] >= 2
           and np.isfinite(X[ptr[i]:ptr[i + 1]]).all()]
    print('[%s] 局 %d / 决策 %d / 候选 %d / pd join %.1f%%'
          % (tag, len({int(seed[i]) for i in ids}), len(ids),
             len(q), 100 * jr))

    rk = make_rank_target(q, ptr, ids)
    folds = folds_of(seed, ids)

    def rows_of(dd):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in dd])

    keys = ['lin_pw', 'lin_rank', 'mlp_rank_avg', 'mlp_lw2', 'ens_b']
    pv = {k: np.full(len(q), np.nan) for k in keys}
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
        ps = []
        for s in range(3):
            p, _ = mlp_fit_predict(X[rtr], rk[rtr], X[rte], ptr, tr, te,
                                   seed=s * 17 + k, loss='mse')
            ps.append(p)
        pv['mlp_rank_avg'][rte] = sum(ps) / 3.0
        p, _ = mlp_fit_predict(X[rtr], q[rtr], X[rte], ptr, tr, te,
                               seed=5 + k, loss='listwise', tau=2.0)
        pv['mlp_lw2'][rte] = p
        print('  折%d (%.0fs)' % (k, time.time() - t0), flush=True)

    def z_in(v):
        o = v.copy()
        for i in ids:
            s, e = ptr[i], ptr[i + 1]
            seg = o[s:e]
            sd = seg.std()
            o[s:e] = (seg - seg.mean()) / (sd if sd > 1e-9 else 1.0)
        return o

    zz = {k: z_in(pv[k]) for k in keys}
    pv['ens_b'] = (zz['mlp_rank_avg'] + zz['mlp_lw2'] + zz['lin_pw']) / 3.0

    os.makedirs(OUT, exist_ok=True)
    np.savez(os.path.join(OUT, tag + '.npz'),
             ids=np.asarray(ids), seed=np.asarray([int(seed[i]) for i in ids]),
             turn=np.asarray([int(D['turn'][i]) for i in ids]),
             **{k: pv[k] for k in keys}, q=q, ptr=ptr, hz=hz, dcost=dcost,
             with_pd=np.asarray([with_pd]))
    print('  预测已存 buffer/v6cmp/%s.npz' % tag)
    return ids, pv, q, ptr, seed, hz, dcost


def evaluate(ids, v, q, ptr, hz, dcost, mask=None):
    dq, rl, dh = [], [], []
    for i in ids:
        s, e = ptr[i], ptr[i + 1]
        b = s + int(np.argmax(q[s:e]))
        j = s + int(np.argmax(v[s:e]))
        dq.append(q[b] - q[j])
        dh.append(hz[j])
        rl.append(spearman(v[s:e], q[s:e]))
    dq, dh, rl = np.array(dq), np.array(dh), np.array(rl)
    # 相对点炮率的分母：这些决策里"随便打一张"的平均危险度。
    # v5 被系统性截断在开局前七巡（hz 基线 0.0157），v6 打到底（0.0206），
    # 绝对点炮率不可直接比，必须除以各自的基线。
    bh = np.array([np.nanmean(hz[ptr[i]:ptr[i + 1]]) for i in ids])
    if mask is not None:
        dq, dh, rl, bh = dq[mask], dh[mask], rl[mask], bh[mask]
    return dq.mean(), np.nanmean(rl), dh.mean(), len(dq), np.nanmean(bh)


def compare(tags, key_match=False):
    """在**公共局**上做配对检验；`key_match` 再收紧到公共**决策**（同 seed+turn）。

    为什么需要 key_match：v6 比 v4 多覆盖了一大批决策（v4 静默丢掉的），
    所以「公共局」口径下两边的 n 不同（2440 vs 3439）。分母不同时，
    Q损失/ρ/点炮率的差异里混进了「新增决策的难度」和「预测质量」两件事。
    key_match 只留两边都存在的那批决策，才是真正的同题对比。
    """
    Z = {t: np.load(os.path.join(OUT, t + '.npz'), allow_pickle=True)
         for t in tags}
    base = tags[0]
    bseed = Z[base]['seed']
    common = set(bseed.tolist())
    for t in tags[1:]:
        common &= set(Z[t]['seed'].tolist())
    print('公共局 %d' % len(common))

    kmask = None
    if key_match:
        kk = {}
        for t in tags:
            if 'turn' not in Z[t]:
                raise SystemExit('%s.npz 没有 turn 字段，请重跑该 tag' % t)
            kk[t] = [(int(s), int(u))
                     for s, u in zip(Z[t]['seed'], Z[t]['turn'])]
        ck = set(kk[base])
        for t in tags[1:]:
            ck &= set(kk[t])
        print('公共决策键 %d / %s'
              % (len(ck), ' '.join('%s %d' % (t, len(kk[t])) for t in tags)))
        kmask = {t: np.array([x in ck for x in kk[t]]) for t in tags}

    print('\n%-8s %-14s %8s %10s %10s %10s %8s'
          % ('数据', '头', 'n', 'Q损失', 'ρ', '点炮率', '相对点炮'))
    stats = {}
    for t in tags:
        Zt = Z[t]
        m = np.array([s in common for s in Zt['seed']])
        if kmask is not None:
            m = m & kmask[t]
        for k in ('lin_pw', 'mlp_rank_avg', 'ens_b'):
            q, r, h, n, bh = evaluate(Zt['ids'], Zt[k], Zt['q'], Zt['ptr'],
                                      Zt['hz'], Zt['dcost'], m)
            stats[(t, k)] = (q, r, h)
            print('%-8s %-14s %8d %10.4f %+10.4f %10.5f %8.3f'
                  % (t, k, n, q, r, h, h / bh if bh > 1e-9 else float('nan')))

    # 逐局配对（同一局在两份数据里的 ens_b 损失）
    print('\n逐局配对（ens_b，公共局%s）：' % ('，公共决策' if key_match else ''))
    per = {}
    for t in tags:
        Zt = Z[t]
        dq = []
        for idx, i in enumerate(Zt['ids']):
            if kmask is not None and not kmask[t][idx]:
                continue
            s, e = Zt['ptr'][i], Zt['ptr'][i + 1]
            b = s + int(np.argmax(Zt['q'][s:e]))
            j = s + int(np.argmax(Zt['ens_b'][s:e]))
            dq.append((int(Zt['seed'][idx]), Zt['q'][b] - Zt['q'][j]))
        agg = {}
        for s, v in dq:
            agg.setdefault(s, []).append(v)
        per[t] = {s: float(np.mean(v)) for s, v in agg.items()}
    for t in tags[1:]:
        gs = sorted(set(per[base]) & set(per[t]))
        a = np.array([per[base][s] for s in gs])
        b = np.array([per[t][s] for s in gs])
        d = a - b
        tt, p = paired_t(d)
        print('  %s → %s：ΔQ %+0.4f（t=%+0.2f, p=%.4f, 局数 %d，改善局 %d）'
              % (base, t, d.mean(), tt, p, len(gs), int((d > 0).sum())))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--npz', default='')
    ap.add_argument('--tag', default='')
    ap.add_argument('--with-pd', action='store_true')
    ap.add_argument('--pd-npz', default='', help='危险头 oof 文件；默认 buffer/j1_oof_<tag>.npz')
    ap.add_argument('--pd-keys', default='', help='pd 行对齐的键源；默认 --npz 本身')
    ap.add_argument('--compare', nargs='*', default=None)
    ap.add_argument('--key-match', action='store_true',
                    help='配对检验再收紧到公共决策（同 seed+turn），消除分母差异')
    args = ap.parse_args()
    if args.compare:
        compare(args.compare, args.key_match)
        return 0
    if not args.npz or not args.tag:
        print('需要 --npz 与 --tag，或 --compare')
        return 1
    run(args.npz, args.tag, args.with_pd, args.pd_npz, args.pd_keys)
    return 0


if __name__ == '__main__':
    sys.exit(main())
