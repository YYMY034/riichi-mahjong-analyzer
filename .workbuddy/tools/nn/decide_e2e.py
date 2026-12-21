# -*- coding: utf-8 -*-
"""端到端：这个头训出来，真去选牌，能不能赢过引擎现在的选择？

★★ 为什么前两个实验还不够 ★★
learning_curve.py 说「加数据无用」，feature_vs_data.py 说「加交互无用」。
两条都是否定，用户会问：那到底什么有用？

ρ 是「排序相关」，不是「打牌收益」。ρ=0.668 也可能意味着
「排序看着不错，但最该选的那一张永远选错」。所以必须换成牌桌口径：

    Q损失 = q[Mortal最优] − q[所选牌]

对照基准（全部在同一测试集上算）：
    引擎实际选择        已知 ≈0.47（引擎已经吃掉大部分错误）
    裸 Σφ argmax        已知 ≈6.25（旧基线，损失是引擎的 13 倍）
    学习值头 argmax     ← 要证明自己

★踩过的坑（写下来防止再犯）★
npz 里的 best / actual 是**全局**候选下标，不是决策内下标。
当成决策内下标去 clip，会让所有候选都塌到同一个位置，
于是「引擎 Q损失 = 0.000」这种荒唐结果就出来了。

用法：
  python decide_e2e.py
"""
import io
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from train_danger import build_design, ridge_fit, ridge_pred  # noqa: E402

EPS = 1e-4
OUT = os.path.join(ROOT, 'logs', 'decide_e2e.json')


def main():
    d = np.load(os.path.join(HERE, 'buffer', 'real_v3.npz'), allow_pickle=True)
    feats = d['feats'].astype(np.float64)
    aux = d['aux'].astype(np.float64)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    turn = d['turn'].astype(np.int64)
    best = d['best'].astype(np.int64)      # 全局下标
    actual = d['actual'].astype(np.int64)  # 全局下标
    n_dec = len(ptr) - 1

    ok_hz = np.isfinite(hz)
    hzc = np.clip(hz, EPS, 1 - EPS)
    y_hz = np.log(hzc / (1 - hzc))

    seeds = np.unique(seed)
    rng = np.random.default_rng(20261028)
    rng.shuffle(seeds)
    n_test = max(8, int(round(len(seeds) * 0.2)))
    pool = set(seeds[n_test:].tolist())
    test = set(seeds[:n_test].tolist())
    dec_tr = np.isin(seed, list(pool))
    dec_te = np.isin(seed, list(test))

    def to_cand(dm):
        out = np.zeros(len(feats), dtype=bool)
        for i in np.where(dm)[0]:
            out[ptr[i]:ptr[i + 1]] = True
        return out

    X = build_design(feats, aux)
    c_tr = to_cand(dec_tr)
    c_te = to_cand(dec_te)
    print('训练 %d 决策 / 测试 %d 决策（%d 局）'
          % (dec_tr.sum(), dec_te.sum(), n_test))

    m_val = ridge_fit(X[c_tr], q[c_tr], l2=3.0)
    tr_d = c_tr & ok_hz
    m_dan = ridge_fit(X[tr_d], y_hz[tr_d], l2=3.0)

    phi = feats.sum(axis=1)     # 裸 Σφ：引擎原始打分

    rows = []
    for i in np.where(dec_te)[0]:
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2:
            continue
        qq = q[s:e]
        pq = ridge_pred(m_val, X[s:e])
        pd = ridge_pred(m_dan, X[s:e])
        b, a = int(best[i]), int(actual[i])
        if not (s <= a < e and s <= b < e):
            continue
        pick_model = s + int(np.argmax(pq))
        pick_phi = s + int(np.argmax(phi[s:e]))
        rows.append(dict(
            dec=int(i), turn=int(turn[i]), n=e - s,
            spread=float(qq.max() - qq.min()),
            q_best=float(q[b]), q_actual=float(q[a]),
            q_model=float(q[pick_model]), q_phi=float(q[pick_phi]),
            same_as_engine=bool(pick_model == a),
            pq=pq, pd=pd, qq=qq, s=s, e=e, a=a,
        ))

    def arr(k):
        return np.array([r[k] for r in rows], dtype=np.float64)

    qb, qa, qm, qp = arr('q_best'), arr('q_actual'), arr('q_model'), arr('q_phi')
    print('\n' + '=' * 68)
    print('Q 损失（Mortal最优分 − 所选牌分；越低越好）  测试 %d 决策' % len(rows))
    print('=' * 68)
    print('  %-26s %10s %10s' % ('选牌方式', '平均Q损失', '相对引擎'))
    base = (qb - qa).mean()
    for name, v in (('引擎实际选择', qa), ('裸 Σφ argmax（旧基线）', qp),
                    ('学习值头 argmax', qm)):
        print('  %-26s %10.3f %+10.3f'
              % (name, (qb - v).mean(), (qb - v).mean() - base))

    # ---------- 安全闸门：值头 − λ·危险度 ----------
    print('\n  安全闸门扫描（score = 值头 − λ·危险度）：')
    lam_best, best_loss = 0.0, (qb - qm).mean()
    for lam in (0.5, 1.0, 2.0, 4.0):
        picks = []
        for r in rows:
            sc = r['pq'] - lam * r['pd']
            picks.append(r['qq'][int(np.argmax(sc))])
        loss = (qb - np.array(picks)).mean()
        flag = ''
        if loss < best_loss - 1e-6:
            best_loss, lam_best = loss, lam
            flag = '  ← 更好'
        print('    λ=%-5.1f  Q损失 %7.3f  （相对引擎 %+.3f）%s'
              % (lam, loss, loss - base, flag))

    d_model = qa - qm
    print('\n  模型 vs 引擎逐局：Δq = %+0.3f' % d_model.mean())
    win = (d_model > 1e-9).mean()
    lose = (d_model < -1e-9).mean()
    same = arr('same_as_engine').mean()
    print('  模型更好 %.1f%% / 打平 %.1f%% / 更差 %.1f%%'
          % (100 * win, 100 * (1 - win - lose), 100 * lose))
    print('  模型选中和引擎同一张牌的比例 %.1f%%' % (100 * same))
    m = ~arr('same_as_engine').astype(bool)
    if m.sum() > 0:
        print('  在「选了不同牌」的 %d 个决策里，Δq = %+0.3f'
              % (m.sum(), d_model[m].mean()))

    # ---------- 剩余损失集中在哪 ----------
    print('\n' + '=' * 68)
    print('模型在哪里输给引擎（按巡目 / 决策空间大小分桶）')
    print('=' * 68)
    tv, sp = arr('turn'), arr('spread')
    med = np.median(sp)
    buckets = [
        ('巡目 1-6（开局）', tv <= 6),
        ('巡目 7-11（中盘）', (tv >= 7) & (tv <= 11)),
        ('巡目 12+（终局）', tv >= 12),
        ('候选分差小（无所谓）', sp <= med),
        ('候选分差大（关键牌）', sp > med),
    ]
    print('  %-22s %6s %10s %10s' % ('子集', 'n', 'Δq均值', '输给引擎%'))
    out_b = {}
    for name, msk in buckets:
        if msk.sum() < 5:
            continue
        dm = d_model[msk]
        print('  %-22s %6d %+10.3f %9.1f%%'
              % (name, msk.sum(), dm.mean(), 100 * (dm < -1e-9).mean()))
        out_b[name] = {'n': int(msk.sum()), 'dq': float(dm.mean()),
                       'lose_rate': float((dm < -1e-9).mean())}

    res = {
        'n_test_dec': len(rows),
        'q_loss': {'engine_actual': float(base),
                   'raw_phi': float((qb - qp).mean()),
                   'value_head': float((qb - qm).mean()),
                   'value_head_gated': float(best_loss),
                   'best_lambda': float(lam_best)},
        'model_vs_engine': {'mean_dq': float(d_model.mean()),
                            'win_rate': float(win), 'lose_rate': float(lose),
                            'same_pick_rate': float(same)},
        'buckets': out_b,
    }
    json.dump(res, io.open(OUT, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)


if __name__ == '__main__':
    sys.exit(main())
