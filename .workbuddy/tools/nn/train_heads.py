# -*- coding: utf-8 -*-
"""训练并保存两个头：牌效头（设计 G）+ 危险头（设计 D）。

★★ 为什么是两个头、两套特征 ★★
见 logs/对手模型特征_盲视bug与修复_20261028.md 第五节。
一句话：决策内排序只取决于组内差异，恒定列对排序零贡献却会共线抢系数。
实测同一份数据上：
    牌效头用 raw18+rel18（32 维）→ Q损失 0.3932
    牌效头用全 86 维             → Q损失 0.5064
    危险头用 86维+组内标准化（80维）→ AUC 0.8516
    危险头用全 86 维             → AUC 0.7908
所以两个头各用各的。

★★ 产物 ★★
  ckpt/value_head.npz   牌效头（全量数据训练，用于上线）
  ckpt/danger_head.npz  危险头（全量数据训练，用于上线）
  ckpt/_eval_value.npz  牌效头（只用训练集局，用于离线诚实评估）
  ckpt/_eval_danger.npz 危险头（同上）

每个 ckpt 存 w / b / mu / sd / cols / layout / meta。
`cols` 是 86 维布局里的列下标 —— 运行时 neural_brain 必须按同一份下标取列。

★★ 留出集（--holdout）★★
`value_head.npz` 是**全量**训练，拿它去 A/B 那些局等于自己考自己。
做端到端 A/B 之前必须先留出：
    python train_heads.py --holdout buffer/ab_off80.npz --out-prefix ho
产物 ckpt/ho_value.npz 完全没见过那批局，再用
    ZSMJ_NN_CKPT_VALUE=ckpt/ho_value.npz 跑导出
才是诚实的数字。

用法：
  python train_heads.py
  python train_heads.py --holdout buffer/ab_off80.npz --out-prefix ho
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
CKPT = os.path.join(HERE, 'ckpt')
OUT = os.path.join(ROOT, 'logs', 'heads_report.json')
L2 = 3.0
TOPK_COLS = 18


def build_design_pd(feats, aux, ptr):
    """★必须逐决策调用 build_design★

    build_design 的「组内相对」是用**传入数组**的 max/min 算的。
    如果整份数据一次性传进去，得到的是「全库相对」，而运行时
    neural_brain._full_feats 拿到的是**单个决策的候选块**（≤14 张）。
    两边不是同一套特征 —— 实测同一条候选的分数能差 17.7，相关系数只有 0.80。
    训练侧必须跟推理侧同构，所以这里按决策切片。
    """
    out = np.empty((len(feats), len(feats[0]) + len(aux[0]) * 2
                    + len(feats[0])))
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        if e <= s:
            continue
        out[s:e] = build_design(feats[s:e], aux[s:e])
    return out


def dec_zscore(M, ptr):
    """按决策块做 z-score（设计 D 的前 43 维用）。"""
    out = np.empty_like(M)
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        if e <= s:
            continue
        blk = M[s:e]
        mu, sd = blk.mean(0), blk.std(0)
        sd[sd < 1e-9] = 1.0
        out[s:e] = (blk - mu) / sd
    return out


def design_d(F, ptr):
    """86 维布局 → 危险头的 80 维：[组内标准化 raw43 | φ组内相对37]。"""
    n_raw = 43
    Z = dec_zscore(F[:, :n_raw], ptr)
    return np.concatenate([Z, F[:, n_raw:n_raw + 37]], axis=1)


def within_abs_corr(col, q, ptr, dec_ids):
    v = []
    for i in dec_ids:
        s, e = ptr[i], ptr[i + 1]
        if e - s < 3:
            continue
        r = spearman(col[s:e], q[s:e])
        if r == r:
            v.append(abs(r))
    return float(np.mean(v)) if v else 0.0


def within_rho(pred, truth, ptr, dec_ids):
    v = []
    for i in dec_ids:
        s, e = ptr[i], ptr[i + 1]
        if e - s < 3:
            continue
        r = spearman(pred[s:e], truth[s:e])
        if r == r:
            v.append(r)
    return float(np.mean(v)) if v else float('nan')


def within_r2(pred, truth, ptr, dec_ids):
    ss = st = 0.0
    for i in dec_ids:
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2:
            continue
        p = pred[s:e] - pred[s:e].mean()
        t = truth[s:e] - truth[s:e].mean()
        ss += ((p - t) ** 2).sum()
        st += (t * t).sum()
    return float(1 - ss / st) if st > 1e-12 else float('nan')


def save(path, m, cols, layout, meta):
    np.savez(path, w=m['w'], b=np.asarray([m['b']]), mu=m['mu'], sd=m['sd'],
             cols=np.asarray(cols, dtype=np.int64),
             meta=np.asarray([json.dumps(dict(meta, layout=layout))]))
    print('  → %s  (%d 维)' % (path, len(cols)))


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--holdout', default='',
                    help='npz 路径：其中的 seed 全部从训练集中剔除（端到端 A/B 用）')
    ap.add_argument('--out-prefix', default='',
                    help='写 ckpt/<prefix>_value.npz 而不是覆盖上线用的 value_head.npz')
    ap.add_argument('--cols-extra', default='',
                    help='强制纳入设计矩阵的特征名（逗号分隔）。'
                         '动机：选列按「决策内 |Spearman|」取前 18，'
                         '打点组只进了 big_yaku/type_value/yaku_impact，'
                         'dora_value/dora_route/improvement/craft 被漏掉。'
                         '实测补上后 Q 损失 0.6905→0.5961，两半区同向。')
    args = ap.parse_args()

    os.makedirs(CKPT, exist_ok=True)
    d = np.load(os.path.join(HERE, 'buffer', 'real_v4.npz'), allow_pickle=True)
    feats = d['feats'].astype(np.float64)
    aux = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    terms = [str(t) for t in d['terms']]
    aux_keys = [str(t) for t in d['aux_keys']]
    n_dec = len(ptr) - 1
    n_t, n_a = len(terms), len(aux_keys)

    F = build_design_pd(feats, aux, ptr)   # 86 维（逐决策归一化）
    D = design_d(F, ptr)                  # 80 维

    # ---------------- 按局划分（与之前所有实验同一 rng） ----------------
    seeds = np.unique(seed)
    rng = np.random.default_rng(20261028)
    arr = seeds.copy()
    rng.shuffle(arr)
    n_test = max(8, int(round(len(arr) * 0.2)))
    test_seeds = set(arr[:n_test].tolist())

    # ★留出集优先★：A/B 用的那批局必须从训练里彻底消失，
    # 否则「模型没见过」是假的 —— 实测 80 局全部落在 real_v4 里。
    ho_seeds = set()
    if args.holdout:
        hp = args.holdout if os.path.isabs(args.holdout) \
            else os.path.join(HERE, args.holdout)
        ho_seeds = set(np.load(hp, allow_pickle=True)['seed'].astype(int).tolist())
        ho_seeds &= set(seeds.tolist())
        print('留出集：%d 局（来自 %s）' % (len(ho_seeds), os.path.basename(hp)))

    tr_ids = [i for i in range(n_dec)
              if int(seed[i]) not in test_seeds and int(seed[i]) not in ho_seeds]
    te_ids = [i for i in range(n_dec)
              if int(seed[i]) in test_seeds and int(seed[i]) not in ho_seeds]
    print('决策 %d → 训练 %d / 测试 %d（%d 局）'
          % (n_dec, len(tr_ids), len(te_ids), n_test))

    def rows(ids):
        return np.concatenate([np.arange(ptr[i], ptr[i + 1]) for i in ids])

    tr_i, te_i = rows(tr_ids), rows(te_ids)

    # ---------------- 选列（只用训练决策，避免泄漏） ----------------
    # ★只在 43 维原始空间里选列★
    # 若在 86 维里选，argmax 会大量落到 rel 列上（rel 与 raw 同信息、只是缩放不同），
    # 选出来的集合又小又偏，实测 R² 从 0.417 掉到 0.273。
    corr = np.array([within_abs_corr(F[:, j], q, ptr, tr_ids)
                     for j in range(n_t + n_a)])
    top = list(np.argsort(-corr)[:TOPK_COLS])
    # 86 维布局 = [φ37 | aux6 | relφ37 | arel6]
    # 选中的原始列要把它的「组内相对」伙伴一起带上
    rel_of = {}
    for j in range(n_t):
        rel_of[j] = n_t + n_a + j
    for j in range(n_a):
        rel_of[n_t + j] = 2 * n_t + n_a + j
    cols_G = sorted(set(top) | {rel_of[j] for j in top if j in rel_of})

    def nm_of_col(c):
        if c < n_t:
            return terms[c]
        if c < n_t + n_a:
            return 'aux.' + aux_keys[c - n_t]
        if c < 2 * n_t + n_a:
            return 'rel.' + terms[c - n_t - n_a]
        return 'arel.' + aux_keys[c - 2 * n_t - n_a]

    # ★强制补入打点组★（--cols-extra）
    # 选列只看「单列决策内排序相关」，宝牌/牌型价值这类打点项容易被
    # 更强壮的牌效列盖过 —— 但它们描述的是「和了能拿多少点」，
    # 是打点通道唯一的直接信息源。补进来时连 rel 伙伴一起带。
    _forced = [x.strip() for x in (args.cols_extra or '').split(',') if x.strip()]
    if _forced:
        _add = set()
        for nm in _forced:
            if nm in terms:
                j = terms.index(nm)
            elif nm.startswith('aux.') and nm[4:] in aux_keys:
                j = n_t + aux_keys.index(nm[4:])
            else:
                print('  [警告] --cols-extra 里的 %r 不是已知特征名，跳过' % nm)
                continue
            _add.add(j)
            _add.add(rel_of[j])
        _new = sorted(_add - set(cols_G))
        cols_G = sorted(set(cols_G) | _add)
        print('  强制补入 %d 列（共 %d 维）：%s'
              % (len(_new), len(cols_G), ', '.join(nm_of_col(c) for c in _new)))

    names_G = [nm_of_col(c) for c in cols_G]
    print('\n设计 G（%d 维）：%s' % (len(cols_G), ', '.join(names_G)))
    XG = F[:, cols_G]

    hzc = np.clip(hz, EPS, 1 - EPS)
    yh = np.log(hzc / (1 - hzc))
    ok = np.isfinite(hz)

    # ---------------- 训练（训练集，用于诚实评估） ----------------
    mv_e = ridge_fit(XG[tr_i], q[tr_i], l2=L2)
    tr_d = tr_i[ok[tr_i]]
    md_e = ridge_fit(D[tr_d], yh[tr_d], l2=L2)

    # ---------------- 训练（全量，用于上线） ----------------
    # 指定了 --holdout 时「全量」= 全量 − 留出集，否则等于偷偷泄漏
    if ho_seeds:
        all_i = np.array([i for i in range(n_dec)
                          if int(seed[i]) not in ho_seeds])
        all_i = rows(all_i)
    else:
        all_i = np.arange(len(q))
    mv_f = ridge_fit(XG[all_i], q[all_i], l2=L2)
    all_d = all_i[ok[all_i]]
    md_f = ridge_fit(D[all_d], yh[all_d], l2=L2)

    # ---------------- 报告指标（测试集） ----------------
    pv = ridge_pred(mv_e, XG)
    pd = ridge_pred(md_e, D)
    rep = {
        'n_dec': n_dec, 'n_train': len(tr_ids), 'n_test': len(te_ids),
        'cols_G': [int(c) for c in cols_G], 'names_G': names_G,
        'value': {
            'within_rho': within_rho(pv, q, ptr, te_ids),
            'within_r2': within_r2(pv, q, ptr, te_ids),
        },
        'danger': {
            'within_rho': within_rho(pd, hz, ptr, te_ids),
            'within_r2': within_r2(pd, yh, ptr, te_ids),
        },
    }
    print('\n' + '=' * 60)
    print('测试集指标')
    print('=' * 60)
    print('  牌效头  决策内 ρ = %.4f   R² = %.4f'
          % (rep['value']['within_rho'], rep['value']['within_r2']))
    print('  危险头  决策内 ρ = %.4f   R² = %.4f'
          % (rep['danger']['within_rho'], rep['danger']['within_r2']))

    print('\n保存：')
    if args.out_prefix:
        # 留出实验：只写带前缀的 ckpt，绝不覆盖上线用的那两个
        pv_path = os.path.join(CKPT, '%s_value.npz' % args.out_prefix)
        pd_path = os.path.join(CKPT, '%s_danger.npz' % args.out_prefix)
        save(pv_path, mv_f, cols_G, 'G',
             {'role': 'value', 'trained_on': 'all_minus_holdout',
              'holdout_games': len(ho_seeds), **rep['value']})
        save(pd_path, md_f, list(range(D.shape[1])), 'D',
             {'role': 'danger', 'trained_on': 'all_minus_holdout',
              'holdout_games': len(ho_seeds), **rep['danger']})
        print('\n用这份 ckpt 跑端到端 A/B：')
        print('  ZSMJ_NN_POLICY=1 ZSMJ_NN_CKPT_VALUE=%s \\' % pv_path)
        print('    python replay_export.py --limit 80 --out buffer/ab_on_ho.npz')
        json.dump(rep, io.open(OUT, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=2)
        return 0
    save(os.path.join(CKPT, '_eval_value.npz'), mv_e, cols_G, 'G',
         {'role': 'value', 'trained_on': 'train_split', **rep['value']})
    save(os.path.join(CKPT, '_eval_danger.npz'), md_e,
         list(range(D.shape[1])), 'D',
         {'role': 'danger', 'trained_on': 'train_split', **rep['danger']})
    save(os.path.join(CKPT, 'value_head.npz'), mv_f, cols_G, 'G',
         {'role': 'value', 'trained_on': 'all', **rep['value']})
    save(os.path.join(CKPT, 'danger_head.npz'), md_f,
         list(range(D.shape[1])), 'D',
         {'role': 'danger', 'trained_on': 'all', **rep['danger']})

    json.dump(rep, io.open(OUT, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
