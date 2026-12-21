# -*- coding: utf-8 -*-
"""运行时复验（v7）：集成头（组内秩 MLP ×3 + listwise + 线性 pairwise）。

★★ 验两件事，缺一不可 ★★
1. **管线逐位一致**：线上 `neural_brain.predict_value` 算出的分数，
   必须等于离线用同一批 ckpt 手算的分数（误差 <1e-10）。
   这一步只验「特征构造 / 列选择 / 危险列 / z 标准化」有没有错位，
   不验权重好坏 —— 权重好坏是 oof 的事。
2. **端到端方向一致**：在 2440 个决策上跑真 `rescore_final`，
   Q 损失 / 放铳率 / 换手率要与离线 ens_b 的估计同量级、同方向。

★为什么第 1 步不能省★
本项目已经因为「布局错位」踩过两次坑（`_design_d` 用全库 z-score 而训练用
逐决策 z-score，差 0.518；ckpt meta 存成 Python repr 被 except 吞掉）。
集成头引入了三处新错位风险：
  · MLP 的 cols 是 87 维（含 pd_raw/pd_rel），线性头是 87 维但语义不同
  · 同组成员要**先平均原始分再 z**，跨组要**先 z 再平均** —— 顺序反了就错
  · z 必须用**本次候选池**的均值/标准差，不能用全库的

用法：
  python verify_runtime_v7.py
  ZSMJ_NN_ENS="rank_mlp_s0+rank_mlp_s1+rank_mlp_s2,lw_mlp,pw_value" \
      ZSMJ_NN_LAMBDA=0 python verify_runtime_v7.py
"""
import argparse
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

ENS_SPEC = 'rank_mlp_s0+rank_mlp_s1+rank_mlp_s2,lw_mlp,pw_value'


def build_recs(d, NB):
    Fm = d['feats'].astype(np.float64)
    Am = d['aux'].astype(np.float64)
    terms = [str(t) for t in d['terms']]
    ptr = d['ptr'].astype(np.int64)
    blocks = []
    for i in range(len(ptr) - 1):
        s, e = int(ptr[i]), int(ptr[i + 1])
        if e - s < 2:
            continue
        rs = []
        for k in range(e - s):
            r = {'tile': 'T%d_%d' % (i, k),
                 'phi': {t: float(Fm[s + k][j]) for j, t in enumerate(terms)},
                 'total_score': float(k)}
            for j, t in enumerate(NB.AUX_KEYS):
                r[t] = float(Am[s + k][j])
            rs.append(r)
        blocks.append((i, s, e, rs))
    return blocks, terms


def offline_ens(NB, results, terms, spec, ckpt_dir='ckpt'):
    """完全独立地手算一遍集成分：只用 ckpt 里的矩阵，不碰 NB 的推理路径。"""
    # 跨组权重：与线上同一份 ens_meta.npz。没有就等权（老目录照常工作）。
    # ★命名不要用 W★：下面 MLP 分支里 `for k, (W, b) in enumerate(layers)`
    # 会把它覆盖成权重矩阵，导致 .get 报错（踩过一次）。
    wpath = os.path.join(HERE, ckpt_dir, 'ens_meta.npz')
    WENS = {}
    if os.path.exists(wpath):
        try:
            m = np.load(wpath, allow_pickle=False)
            WENS = {str(k): float(v) for k, v in
                    zip(np.asarray(m['keys']), np.asarray(m['w']).ravel())}
        except Exception:
            WENS = {}
    zs, ws = [], []
    for grp in spec.split(','):
        acc = None
        for tok in grp.split('+'):
            pth = tok if os.path.isabs(tok) else os.path.join(HERE, ckpt_dir,
                                                              tok + '.npz')
            z = np.load(pth, allow_pickle=False)
            cols = z['cols'].astype(np.int64)
            X, A = NB._mat(results, terms)
            F = NB._full_feats(X, A)
            F = NB._danger_cols(F)
            F = F[:, cols]
            if 'W1' in z.files:
                h = F
                layers = []
                i = 1
                while ('W%d' % i) in z.files:
                    layers.append((z['W%d' % i], z['b%d' % i]))
                    i += 1
                for k, (W, b) in enumerate(layers):
                    h = h @ W + b
                    if k < len(layers) - 1:
                        h = np.maximum(h, 0.0)
                v = h.reshape(-1)
            else:
                v = ((F - z['mu']) / z['sd']) @ z['w'] + float(z['b'][0])
            acc = v if acc is None else acc + v
        acc = acc / float(len(grp.split('+')))
        sd = float(acc.std())
        zs.append((acc - acc.mean()) / (sd if sd > 1e-9 else 1.0))
        # 组签名必须与 `_grp_sig` 完全一致：文件名（去 .npz）用 '+' 连起来
        # 只有真带 .npz 才截掉 4 个字符；否则 'rank_mlp_s0' 会被截成 'rank_mlp'
        sig = '+'.join(os.path.basename(p)[:-4] if p.endswith('.npz')
                       else os.path.basename(p) for p in grp.split('+'))
        ws.append(WENS.get(sig, 1.0))
    if len(zs) == 1:
        return zs[0]
    return np.average(np.stack(zs, axis=0), axis=0, weights=np.asarray(ws))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default='buffer/real_v4.npz')
    ap.add_argument('--spec', default=ENS_SPEC)
    ap.add_argument('--ckpt-dir', default='ckpt',
                    help='从哪个目录读集成成员与危险头（换数据集重导时用 ckpt_v6）')
    ap.add_argument('--danger', default='',
                    help='危险头路径；默认 <ckpt-dir>/j2_danger.npz')
    ap.add_argument('--ref', default='', help='离线参照数字（只用于打印）')
    args = ap.parse_args()

    # ★`_parse_ens` 只对**相对**名字拼 HERE/ckpt★，所以换目录时必须把成员
    #   展开成绝对路径写回 ZSMJ_NN_ENS，否则线上还在读 ckpt/ 的旧头，
    #   离线读 ckpt_v6 的新头 —— 两边一比对就是 2.0 的假偏差。
    spec = args.spec
    if args.ckpt_dir != 'ckpt':
        groups = []
        for grp in spec.split(','):
            toks = []
            for t in grp.split('+'):
                t = t.strip()
                if not t:
                    continue
                if not t.endswith('.npz'):
                    t += '.npz'
                toks.append(t if os.path.isabs(t)
                            else os.path.join(HERE, args.ckpt_dir, t))
            if toks:
                groups.append('+'.join(toks))
        spec = ','.join(groups)

    os.environ['ZSMJ_NN_ENS'] = spec
    os.environ.setdefault('ZSMJ_NN_LAMBDA', '0')
    if args.ckpt_dir != 'ckpt':
        # 集成成员的 pd 列由危险头现算；换数据重导时必须同步换危险头，
        # 否则值头看到的 pd 分布和训练时不是同一个 ⇒ 静默退化。
        dp = args.danger or os.path.join(HERE, args.ckpt_dir, 'j2_danger.npz')
        os.environ['ZSMJ_NN_CKPT_DANGER'] = dp
        vp = os.path.join(HERE, args.ckpt_dir, 'j2_value.npz')
        if os.path.exists(vp):
            os.environ['ZSMJ_NN_CKPT_VALUE'] = vp
        print('危险头 → %s' % dp)
    import importlib
    import neural_brain as NB
    importlib.reload(NB)          # 让 _ENS 从环境变量重新解析

    d = np.load(os.path.join(HERE, args.data), allow_pickle=True)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    dcost = np.where(np.isfinite(hv), hz * hv, 0.0)
    blocks, terms = build_recs(d, NB)

    print('决策 %d 个' % len(blocks))
    print('集成成员：%s' % args.spec)
    print('NN_TOPK=%s  λ=%s'
          % (NB.NN_TOPK if NB.NN_TOPK > 0 else '全部', NB.NN_LAMBDA))
    if not NB._ENS:
        print('!! ZSMJ_NN_ENS 没生效')
        return 2

    # ---------- 1. 管线逐位一致 ----------
    print('\n' + '=' * 84)
    print('1. 管线逐位一致（线上 predict_value vs 离线手算）')
    print('=' * 84)
    worst = 0.0
    worst_i = -1
    for i, s, e, rs in blocks[:400]:
        a = NB.predict_value(rs, terms)
        b = offline_ens(NB, rs, terms, args.spec, args.ckpt_dir)
        if a is None or len(a) != len(b):
            print('  !! 决策%d 维度不符' % i)
            return 3
        err = float(np.abs(a - b).max())
        if err > worst:
            worst, worst_i = err, i
    print('  前 400 个决策最大偏差 %.3e（决策 %d）' % (worst, worst_i))
    if worst > 1e-10:
        print('  !! 偏差过大 ⇒ 布局/缩放错位，不要上线')
        return 3
    print('  ✓ 逐位一致')

    # ---------- 2. 端到端 ----------
    print('\n' + '=' * 84)
    print('2. 端到端（真 rescore_final）')
    print('=' * 84)
    ql = np.zeros(len(blocks)); hl = np.zeros(len(blocks))
    dl = np.zeros(len(blocks)); old_q = np.zeros(len(blocks))
    old_h = np.zeros(len(blocks)); old_d = np.zeros(len(blocks))
    nflip = 0; bad = 0; errs = 0
    for n, (i, s, e, rs) in enumerate(blocks):
        b = s + int(np.argmax(q[s:e]))
        tiles0 = [r['tile'] for r in rs]
        pool = rs
        tr = rs[:2]
        pv0 = NB.predict_value(rs, terms)
        jj = 1 if (np.isfinite(pv0[:2]).all() and pv0[1] > pv0[0] + 1e-9) else 0
        old_q[n] = q[b] - q[s + jj]
        old_d[n] = dcost[b] - dcost[s + jj]
        old_h[n] = hz[s + jj]
        try:
            NB.rescore_final(rs, tr, terms, pool)
        except Exception as _e:          # noqa: BLE001
            errs += 1
            if errs <= 3:
                print('  !! 决策%d 抛异常：%r' % (i, _e))
            continue
        if sorted(r['tile'] for r in rs) != sorted(tiles0):
            bad += 1
        if rs[0] is not tr[0]:
            bad += 1
        j = s + tiles0.index(rs[0]['tile'])
        if j != s:
            nflip += 1
        ql[n] = q[b] - q[j]
        dl[n] = dcost[b] - dcost[j]
        hl[n] = hz[j]

    if errs:
        print('!! %d 个决策抛异常 ⇒ 不要上线' % errs)
        return 3
    orc = np.array([hz[s + int(np.argmax(q[s:e]))] for _i, s, e, _r in blocks])
    print('  不变量：异常 %d；换手率 %.1f%%（%d/%d）'
          % (bad, 100 * nflip / len(blocks), nflip, len(blocks)))
    print('  新策略：Q损失 %.4f   放铳损失 %.4f   放铳率 %.5f（Mortal 上限 %.5f）'
          % (ql.mean(), dl.mean(), hl.mean(), orc.mean()))
    print('  旧策略：Q损失 %.4f   放铳损失 %.4f   放铳率 %.5f'
          % (old_q.mean(), old_d.mean(), old_h.mean()))

    def pt(v):
        sd = v.std(ddof=1)
        if sd < 1e-12:
            return float('nan')
        return float(math.erfc(abs(v.mean() / (sd / math.sqrt(len(v))))
                               / math.sqrt(2.0)))

    dq, dh, dd = ql - old_q, hl - old_h, dl - old_d
    print('  Δ相对旧策略：ΔQ %+0.4f（p=%.3f）  Δ放铳 %+0.4f（p=%.3f）  '
          'Δ放铳率 %+0.5f（p=%.3f）'
          % (dq.mean(), pt(dq), dd.mean(), pt(dd), dh.mean(), pt(dh)))
    if args.ref:
        print('\n  离线 ens_b 参照：%s' % args.ref)
    if bad:
        print('\n!! 不变量被破坏 ⇒ 不要上线')
        return 3
    print('\n✓ 运行时复验通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
