# -*- coding: utf-8 -*-
"""「加数据」和「改特征」哪个有用？—— 固定数据量做对照。

★★ 为什么必须做这个实验 ★★
learning_curve.py 已经证明：训练局数从 137 → 274（翻倍），
    不放铳头 ρ  +0.0036
    牌效头   ρ  +0.0014
基本等于零。但这只否证了「堆同分布数据」，不能证明「改特征有用」。
如果不给出一个能涨的对照，结论就只是「此路不通」而不是「该走哪条路」。

★★ 三个对照（数据量完全相同，只动特征）★★
  A  baseline   现有 86 维
  B  -dead      删掉 6 个恒为 0 的死特征（86 → 80）
  C  +inter     在 86 维上再加 14 个交互项
如果 B ≈ A 而 C 明显 > A，结论就锁死了：
    瓶颈在特征表达力，不在样本量。

★★ 还有一件事：错在哪儿 ★★
把测试集每个决策的 ρ 拆开看，按巡目 / 向听 / 候选数分桶。
如果错误集中在某个可识别的子集里，那「多跑」的正确形式就不是
「随机多跑」，而是「定向补那个子集的局」—— 这是唯一还值得花的采样预算。

用法：
  python feature_vs_data.py
"""
import io
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from train_danger import build_design, ridge_fit, ridge_pred, spearman  # noqa: E402

EPS = 1e-4
OUT = os.path.join(ROOT, 'logs', 'feature_vs_data.json')
L2 = 3.0


def group_center(M, ptr):
    """决策内去均值：把「绝对水平」变成「组内相对」，这才是排序用的信号。"""
    C = np.empty_like(M)
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        if e > s:
            C[s:e] = M[s:e] - M[s:e].mean(axis=0)
    return C


def within_dec_rho(pred, truth, ptr):
    vals = []
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        if e - s < 3:
            continue
        r = spearman(pred[s:e], truth[s:e])
        if r == r:
            vals.append(r)
    return float(np.mean(vals)) if vals else float('nan'), np.array(vals)


def main():
    d = np.load(os.path.join(HERE, 'buffer', 'real_v3.npz'), allow_pickle=True)
    feats = d['feats'].astype(np.float64)
    aux = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    turn = d['turn'].astype(np.int64)
    terms = [str(t) for t in d['terms']]
    aux_keys = [str(t) for t in d['aux_keys']]
    n_dec = len(ptr) - 1

    ok_hz = np.isfinite(hz)
    hzc = np.clip(hz, EPS, 1 - EPS)
    y_hz = np.log(hzc / (1 - hzc))

    # ---------- 与 learning_curve 完全一致的划分，保证可比 ----------
    seeds = np.unique(seed)
    rng = np.random.default_rng(20261028)
    rng.shuffle(seeds)
    n_test = max(8, int(round(len(seeds) * 0.2)))
    test_seeds = set(seeds[:n_test].tolist())
    pool_seeds = set(seeds[n_test:].tolist())

    dec_tr = np.isin(seed, list(pool_seeds))
    dec_te = np.isin(seed, list(test_seeds))

    def to_cand(dm):
        out = np.zeros(len(feats), dtype=bool)
        for i in np.where(dm)[0]:
            out[ptr[i]:ptr[i + 1]] = True
        return out

    c_tr = to_cand(dec_tr)
    c_te = to_cand(dec_te)

    # 测试集只保留 hz 齐全的决策（两个头共用，保证可比）
    keep = np.zeros(len(feats), dtype=bool)
    ptr_keep = [0]
    for i in range(n_dec):
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2 or not dec_te[i] or not ok_hz[s:e].all():
            continue
        keep[s:e] = True
        ptr_keep.append(ptr_keep[-1] + (e - s))
    ptr_keep = np.array(ptr_keep, dtype=np.int64)

    print('训练 %d 候选 / 测试 %d 候选（%d 局固定测试集）'
          % (c_tr.sum(), keep.sum(), n_test))

    # ---------- 构造三套特征 ----------
    X_base = build_design(feats, aux)

    dead = [j for j, t in enumerate(terms) if feats[:, j].std() < 1e-9]
    # build_design 布局 = [φ37, aux6, φ组内相对37, aux组内相对6]
    # 死特征在「原始」和「组内相对」两块里各出现一次，要一起删
    dead_pos = set(dead) | {len(terms) + len(aux_keys) + j for j in dead}
    keep_cols = [j for j in range(X_base.shape[1]) if j not in dead_pos]
    X_ded = X_base[:, keep_cols]

    # 交互项：全部用「决策内去均值」后的相对量相乘，这才是排序信号
    F = group_center(feats, ptr)
    A = group_center(aux, ptr)
    def col(name):
        return F[:, terms.index(name)]
    def acol(name):
        return A[:, aux_keys.index(name)]

    inter = np.column_stack([
        col('shanten') * col('shanten'),                                          # 向听二次
        col('shanten') * acol('shanten_change'),                                  # 向听 × 推进
        col('shanten') * col('ukeire_rate'),                                      # 向听 × 进张率
        col('shanten') * col('compound'),                                         # 向听 × 复合形
        col('shanten') * col('block_eff'),                                        # 向听 × 块效率
        col('shanten') * col('defense'),                                          # 向听 × 安全度
        col('shanten') * col('float_value'),                                      # 向听 × 浮牌价值
        col('shanten') * col('type_value'),                                       # 向听 × 牌型价值
        col('improvement') * acol('shanten_change'),                              # 改良 × 推进
        col('ukeire_rate') * col('block_eff'),                                    # 进张 × 块效率
        col('defense') * acol('danger_score'),                                    # 安全 × 危险
        col('defense') * col('defense'),                                          # 安全度二次
        col('ukeire_abs') * col('good_shape'),                                    # 进张数 × 好形
        col('compound') * col('block_quality'),                                   # 复合 × 质量
    ])
    # 组内标准化，避免量纲压制（交互项尺度差异极大）
    sd = inter.std(axis=0)
    sd[sd < 1e-9] = 1.0
    inter = inter / sd
    X_int = np.hstack([X_base, inter])

    variants = [
        ('A baseline  86维', X_base),
        ('B -dead     80维', X_ded),
        ('C +inter    100维', X_int),
    ]

    res = {'n_train': int(c_tr.sum()), 'n_test': int(keep.sum()),
           'dead_features': [terms[j] for j in dead], 'variants': {}}

    for target, label in (('danger', '不放铳率'), ('value', '牌效')):
        y = y_hz if target == 'danger' else q
        truth = hz if target == 'danger' else q
        tr = c_tr & ok_hz if target == 'danger' else c_tr
        print('\n' + '=' * 66)
        print('%s  目标=%s   训练样本 %d'
              % (label, 'logit(放铳率)' if target == 'danger' else 'Mortal Q',
                 tr.sum()))
        print('=' * 66)
        print('  %-18s %10s %10s' % ('特征集', '决策内ρ', '相对A'))
        base_rho = None
        for name, X in variants:
            m = ridge_fit(X[tr], y[tr], l2=L2)
            pr = ridge_pred(m, X[keep])
            rho, _ = within_dec_rho(pr, truth[keep], ptr_keep)
            if base_rho is None:
                base_rho = rho
            print('  %-18s %10.4f %+10.4f'
                  % (name, rho, rho - base_rho))
            res['variants'].setdefault(name, {})[target] = {
                'rho': rho, 'delta_vs_A': rho - base_rho}

    json.dump(res, io.open(OUT, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)


if __name__ == '__main__':
    sys.exit(main())
