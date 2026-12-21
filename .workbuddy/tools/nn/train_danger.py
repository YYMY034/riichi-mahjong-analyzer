# -*- coding: utf-8 -*-
"""训「危险度预测头」：从局面特征预测「这张牌打出去会不会点炮」。

★★ 为什么做这个而不是 RL ★★
见 logs/最终结论_该训什么_20261028.md。一句话：
  局结果当奖励 d=−0.007（四重否证）；而「放铳概率」这个决策级标签
  对真放铳牌有 7.8 倍区分度（t=+4.14, p=3.5e-5），且我们 32.2% 的决策
  比 Mortal 最优更危险，每局多丢 1.221 点（t=−8.68）。

本脚本用 real_v3.npz（含 hz 标签）训一个岭回归，输出可解释的指标：

  · 单特征 Spearman 排行  ← 先看现有特征里哪个已经在测危险
  · 整体 / 决策内 Spearman
  · AUC（hz > 0.02 视为危险）
  · 「决策内最危险那张」命中率 vs 随机基线
  · 按局分组 CV（避免同一局泄漏）

用法：
  python train_danger.py                       # 默认 real_v3.npz
  python train_danger.py --npz buffer/real_v3.npz --folds 5
"""
import argparse
import io
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
OUT_CKPT = os.path.join(HERE, 'ckpt', 'danger.npz')
OUT_REP = os.path.join(ROOT, 'logs', 'danger_model_report.json')

EPS = 1e-4


# ---------------------------------------------------------------- 基础
def spearman(x, y):
    if len(x) < 3:
        return float('nan')
    rx, ry = _rank(x), _rank(y)
    return _pearson(rx, ry)


def _rank(v):
    v = np.asarray(v, dtype=np.float64)
    order = np.argsort(v, kind='mergesort')
    r = np.empty(len(v))
    r[order] = np.arange(1, len(v) + 1)
    # 处理并列：同值取平均秩
    s = v[order]
    i = 0
    n = len(v)
    while i < n:
        j = i
        while j + 1 < n and s[j + 1] == s[i]:
            j += 1
        if j > i:
            r[order[i:j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return r


def _pearson(x, y):
    x = x - x.mean()
    y = y - y.mean()
    sx, sy = np.sqrt((x * x).sum()), np.sqrt((y * y).sum())
    if sx < 1e-12 or sy < 1e-12:
        return float('nan')
    return float((x * y).sum() / (sx * sy))


def auc(scores, labels):
    labels = np.asarray(labels).astype(bool)
    npos, nneg = int(labels.sum()), int((~labels).sum())
    if npos == 0 or nneg == 0:
        return float('nan'), npos, nneg
    r = _rank(scores)
    a = (r[labels].sum() - npos * (npos + 1) / 2.0) / (npos * nneg)
    return float(a), npos, nneg


def auc_se(a, npos, nneg):
    if npos == 0 or nneg == 0:
        return float('nan')
    q1, q2 = a / (2 - a), 2 * a * a / (1 + a)
    v = (a * (1 - a) + (npos - 1) * (q1 - a * a) + (nneg - 1) * (q2 - a * a))
    return float(np.sqrt(max(v / (npos * nneg), 1e-12)))


# ---------------------------------------------------------------- 特征
def build_design(feats, aux):
    """φ(37) + aux(6) + 组内相对 φ + 组内相对 aux = 86 维。

    组内相对 = 该候选相对本决策其他候选的差（max 为 0、min 为 -10/-20 的尺度），
    与 neural_brain._full_feats 保持同构，便于直接把训好的头接进去。
    """
    K = feats.shape[0]
    mx = feats.max(0, keepdims=True)
    mn = feats.min(0, keepdims=True)
    rng = np.maximum(mx - mn, 1e-6)
    rel = (feats - mx) / rng * 10.0
    amx = aux.max(0, keepdims=True)
    amn = aux.min(0, keepdims=True)
    arng = np.maximum(amx - amn, 1e-6)
    arel = (aux - amn) / arng * 20.0
    return np.concatenate([feats, aux, rel, arel], axis=1)


def ridge_fit(X, y, l2=1.0):
    """标准化 + 闭式解。n×86 的小问题，不需要 torch。"""
    mu = X.mean(0)
    sd = X.std(0)
    sd[sd < 1e-8] = 1.0
    Z = (X - mu) / sd
    n, d = Z.shape
    A = Z.T @ Z + l2 * np.eye(d)
    b = Z.T @ (y - y.mean())
    w = np.linalg.solve(A, b)
    return {'w': w, 'b': float(y.mean()), 'mu': mu, 'sd': sd}


def ridge_pred(m, X):
    return ((X - m['mu']) / m['sd']) @ m['w'] + m['b']


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--npz', default=os.path.join(HERE, 'buffer', 'real_v3.npz'))
    ap.add_argument('--folds', type=int, default=5)
    ap.add_argument('--l2', type=float, default=3.0)
    ap.add_argument('--thresh', type=float, default=0.02,
                    help='hz 超过这个值算「危险」，用于算 AUC')
    args = ap.parse_args()

    if not os.path.exists(args.npz):
        print('找不到 %s —— 先跑 replay_export.py' % args.npz)
        return 1

    d = np.load(args.npz, allow_pickle=True)
    feats = d['feats'].astype(np.float64)
    aux = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64) if 'hz' in d else None
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    terms = [str(t) for t in d['terms']]
    aux_keys = [str(t) for t in d['aux_keys']]

    if hz is None:
        print('这个 npz 没有 hz 字段，先重新导出')
        return 1

    n_dec = len(ptr) - 1
    ok = np.isfinite(hz)
    print('数据集：%d 决策 / %d 候选 / hz 覆盖 %.1f%% / %d 局'
          % (n_dec, len(hz), 100.0 * ok.mean(), len(np.unique(seed))))

    # 标签：logit(hz)，截断避免 0 和 1
    hzc = np.clip(hz, EPS, 1.0 - EPS)
    y = np.log(hzc / (1.0 - hzc))

    # ---------------- 单特征 Spearman 排行 ----------------
    names = list(terms) + list(aux_keys)
    print('\n=== 单特征与放铳概率的 Spearman（负 = 该特征高则更安全）===')
    cors = []
    for j, nm in enumerate(names):
        src = feats[:, j] if j < len(terms) else aux[:, j - len(terms)]
        r = spearman(src[ok], hz[ok])
        cors.append((nm, r))
    cors.sort(key=lambda t: -abs(t[1]) if t[1] == t[1] else 0)
    for nm, r in cors[:12]:
        print('  %-16s %+.4f' % (nm, r))
    print('  ...')
    for nm, r in cors[-4:]:
        print('  %-16s %+.4f' % (nm, r))

    # ---------------- 设计矩阵 ----------------
    Xs, ys, gs, dec_id = [], [], [], []
    for i in range(n_dec):
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2:
            continue
        if not np.isfinite(hz[s:e]).all():
            continue
        Xs.append(build_design(feats[s:e], aux[s:e]))
        ys.append(y[s:e])
        gs.append(np.full(e - s, seed[i]))
        dec_id.append(np.full(e - s, i))
    if not Xs:
        print('没有可用决策')
        return 1
    X = np.concatenate(Xs)
    Y = np.concatenate(ys)
    G = np.concatenate(gs)
    DID = np.concatenate(dec_id)
    print('\n建模样本：%d 候选 / %d 决策 / %d 维特征'
          % (len(Y), len(np.unique(DID)), X.shape[1]))

    # ---------------- 按局分组 CV ----------------
    seeds = np.unique(G)
    rng = np.random.default_rng(20261028)
    rng.shuffle(seeds)
    fold_of = {s: i % args.folds for i, s in enumerate(seeds)}
    fold = np.array([fold_of[s] for s in G])

    pred = np.zeros(len(Y))
    for f in range(args.folds):
        tr, te = fold != f, fold == f
        m = ridge_fit(X[tr], Y[tr], l2=args.l2)
        pred[te] = ridge_pred(m, X[te])
        print('  fold %d: train %d / test %d' % (f, tr.sum(), te.sum()))

    # ---------------- 指标 ----------------
    print('\n' + '=' * 62)
    print('离线指标（按局分组 CV，无泄漏）')
    print('=' * 62)

    sp_all = spearman(pred, hz)
    print('\n  整体 Spearman(预测, 真实放铳概率) = %+.4f' % sp_all)

    # 决策内 Spearman（真正决定排序对不对）
    per_dec = []
    for i in np.unique(DID):
        m_ = DID == i
        if m_.sum() < 3:
            continue
        r = spearman(pred[m_], hz[m_])
        if r == r:
            per_dec.append(r)
    print('  决策内 Spearman 均值 = %+.4f （n=%d 决策）'
          % (float(np.mean(per_dec)), len(per_dec)))

    # AUC
    lab = hz > args.thresh
    a, npos, nneg = auc(pred, lab)
    se = auc_se(a, npos, nneg)
    z = (a - 0.5) / se if se and se == se else float('nan')
    print('\n  AUC(危险 hz>%.2f) = %.4f  se=%.4f  z=%+.2f  (pos=%d neg=%d)'
          % (args.thresh, a, se, z, npos, nneg))

    # 「决策内最危险那张」命中率
    hit, base = [], []
    for i in np.unique(DID):
        m_ = DID == i
        if m_.sum() < 2:
            continue
        k = int(np.argmax(hz[m_]))
        p_ = int(np.argmax(pred[m_]))
        hit.append(1.0 if k == p_ else 0.0)
        base.append(1.0 / m_.sum())
    print('  决策内最危险那张的命中率：%.1f%%   随机基线 %.1f%%'
          % (100 * np.mean(hit), 100 * np.mean(base)))

    # 与现有 danger_score 直接比
    if 'danger_score' in aux_keys:
        j = aux_keys.index('danger_score')
        ds = aux[:, j]
        print('\n  对照：现有 aux.danger_score')
        print('    整体 Spearman = %+.4f' % spearman(ds[ok], hz[ok]))
        ad, p_, n_ = auc(ds, lab)
        print('    AUC = %.4f' % ad)

    # ---------------- 保存 ----------------
    m_full = ridge_fit(X, Y, l2=args.l2)
    os.makedirs(os.path.dirname(OUT_CKPT), exist_ok=True)
    np.savez(OUT_CKPT, w=m_full['w'], b=np.asarray([m_full['b']]),
             mu=m_full['mu'], sd=m_full['sd'],
             meta=np.asarray([json.dumps({
                 'spearman': sp_all,
                 'spearman_within': float(np.mean(per_dec)),
                 'auc': a, 'auc_se': se, 'auc_thresh': args.thresh,
                 'n_dec': int(len(np.unique(DID))),
                 'n_cand': int(len(Y)),
                 'l2': args.l2, 'eps': EPS,
                 'layout': 'phi37+aux6+rel37+arel6'})]))
    print('\n→ %s' % OUT_CKPT)

    json.dump({'spearman': sp_all,
               'spearman_within': float(np.mean(per_dec)),
               'auc': a, 'auc_se': se, 'z': z,
               'hit_top1': float(np.mean(hit)),
               'hit_base': float(np.mean(base)),
               'single_feature': [{'name': n, 'spearman': r} for n, r in cors]},
              io.open(OUT_REP, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('→ %s' % OUT_REP)

    # 门槛判定
    print('\n' + '=' * 62)
    if np.mean(per_dec) >= 0.40:
        print('✅ 决策内 Spearman %.3f ≥ 0.40，可以进 Step 3（离线复验能回收多少点）'
              % np.mean(per_dec))
    elif np.mean(per_dec) >= 0.20:
        print('⚠️  决策内 Spearman %.3f 在 0.20~0.40 之间：有信号但弱，'
              '建议先补防守派生特征（现物数/筋/壁/立直者打点）' % np.mean(per_dec))
    else:
        print('❌ 决策内 Spearman %.3f < 0.20：现有 37 维 φ 表达不出防守，'
              '必须补特征' % np.mean(per_dec))
    return 0


if __name__ == '__main__':
    sys.exit(main())
