# -*- coding: utf-8 -*-
"""修好「盲视导出」之后，指标到底涨了多少？—— 同一批决策上的 A/B。

★★ 背景 ★★
real_v3.npz 是在**盲视状态**下导出的：replay_export 传的是 {0:..,1:..} 整数键，
而 bb_sim2._setup_seat 按方位名 'east'/'south'/... 取牌河与副露 ⇒ 全部取到空。
于是引擎在「看不见任何牌河、看不见任何副露、座位还写死 south」的状态下打分。
后果：route_kill / yaku_reach / early_danger / call_keep / meld_read 恒为 0，
defense 与 danger_score 也只剩残量。

real_v4.npz 修好了键类型 + 座位折算（(actor-dealer)%4）+ 副露张数，
5 个空壳全部复活，defense/danger_score/shuntsu_break 量级翻倍。

★★ 为什么必须对齐决策 ★★
两次导出的决策数不同（修正后黑盒失败变少，多出一些决策）。
直接各跑各的会把「数据变多」和「特征变强」混在一起。
所以按 (seed, turn) 取交集，只在**同一批决策**上比较。

★★ 指标 ★★
1. 单特征与 hz 的 Spearman —— 看新特征自己有没有信号
2. 危险头：决策内 ρ / 决策内 R² / AUC
3. 值头：决策内 ρ / R² / Q损失 / 与引擎同选率

用法：
  python compare_v3_v4.py
"""
import io
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from train_danger import (auc, auc_se, build_design, ridge_fit,  # noqa: E402
                          ridge_pred, spearman)

EPS = 1e-4
OUT = os.path.join(ROOT, 'logs', 'compare_v3_v4.json')


class DS(object):
    def __init__(self, path, tag):
        d = np.load(path, allow_pickle=True)
        self.tag = tag
        self.feats = d['feats'].astype(np.float64)
        self.aux = d['aux'].astype(np.float64)
        self.q = d['q'].astype(np.float64)
        self.hz = d['hz'].astype(np.float64)
        self.ptr = d['ptr'].astype(np.int64)
        self.seed = d['seed'].astype(np.int64)
        self.turn = d['turn'].astype(np.int64)
        self.best = d['best'].astype(np.int64)
        self.actual = d['actual'].astype(np.int64)
        self.terms = [str(t) for t in d['terms']]
        self.aux_keys = [str(t) for t in d['aux_keys']]
        self.n_dec = len(self.ptr) - 1
        self.key = {}
        self.start2dec = {}
        for i in range(self.n_dec):
            self.key[(int(self.seed[i]), int(self.turn[i]))] = i
            self.start2dec[int(self.ptr[i])] = i


def within_rho(pred, truth, slices):
    vals = []
    for s, e in slices:
        if e - s < 3:
            continue
        r = spearman(pred[s:e], truth[s:e])
        if r == r:
            vals.append(r)
    return float(np.mean(vals)) if vals else float('nan')


def within_r2(pred, truth, slices):
    ss = st = 0.0
    for s, e in slices:
        if e - s < 2:
            continue
        p = pred[s:e] - pred[s:e].mean()
        t = truth[s:e] - truth[s:e].mean()
        ss += ((p - t) ** 2).sum()
        st += (t * t).sum()
    return float(1 - ss / st) if st > 1e-12 else float('nan')


def evaluate(ds, train_keys, test_keys, l2=3.0):
    """在给定决策集合上训两个头并返回指标。"""
    def slices_for(keys):
        out = []
        for k in keys:
            i = ds.key[k]
            out.append((int(ds.ptr[i]), int(ds.ptr[i + 1])))
        return out

    tr_sl = slices_for(train_keys)
    te_sl = slices_for(test_keys)
    # ★te_sl 是「全局候选下标」，而 pred 是「测试集拼接坐标」★
    # 直接拿 te_sl 去切 pred 会切到错误的段（曾算出 R²=-4717）。
    # 这里同时维护一份拼接坐标下的切片表。
    te_sl_off, _off = [], 0
    for s, e in te_sl:
        te_sl_off.append((_off, _off + (e - s)))
        _off += e - s

    def idx(sl):
        return np.concatenate([np.arange(s, e) for s, e in sl]) if sl else np.array([], int)

    tr_i, te_i = idx(tr_sl), idx(te_sl)
    X = build_design(ds.feats, ds.aux)

    res = {}

    # ---------------- 单特征 Spearman（在测试集上，与 hz 比） ----------------
    ok_te = np.isfinite(ds.hz[te_i])
    hz_te = ds.hz[te_i][ok_te]
    singles = {}
    for nm, src in ([('phi.' + t, ds.feats[:, j]) for j, t in enumerate(ds.terms)]
                    + [('aux.' + t, ds.aux[:, j]) for j, t in enumerate(ds.aux_keys)]):
        v = src[te_i][ok_te]
        singles[nm] = spearman(v, hz_te)
    res['singles'] = singles

    # ---------------- 危险头 ----------------
    hzc = np.clip(ds.hz, EPS, 1 - EPS)
    yh = np.log(hzc / (1 - hzc))
    tr_d = tr_i[np.isfinite(ds.hz[tr_i])]
    m = ridge_fit(X[tr_d], yh[tr_d], l2=l2)
    pr = ridge_pred(m, X[te_i])
    res['danger'] = {
        'within_rho': within_rho(pr, ds.hz[te_i], te_sl_off),
        # ★R² 必须在**预测所在的空间**里算★
        # 头预测的是 logit(hz)，真值若直接给 hz(0~1) 去算 R²，
        # 尺度差几十倍 ⇒ 曾算出 R²=-1189 这种荒唐值。
        'within_r2': within_r2(pr, yh[te_i], te_sl_off),
        'global_rho': spearman(pr[ok_te], hz_te),
    }
    lab = ds.hz[te_i] > 0.02
    a, npos, nneg = auc(pr, lab)
    res['danger']['auc'] = a
    res['danger']['auc_se'] = auc_se(a, npos, nneg)

    # ---------------- 值头 ----------------
    mv = ridge_fit(X[tr_i], ds.q[tr_i], l2=l2)
    pv = ridge_pred(mv, X[te_i])
    res['value'] = {
        'within_rho': within_rho(pv, ds.q[te_i], te_sl_off),
        'within_r2': within_r2(pv, ds.q[te_i], te_sl_off),
    }
    # Q 损失（Mortal最优 − 所选）与同选率
    # ★te_i 是「各决策切片拼接」的数组，不能直接用 s 去索引它★
    te_off, _off = {}, 0
    for s, e in te_sl:
        te_off[s] = _off
        _off += e - s
    loss_eng, loss_mod, same, n = 0.0, 0.0, 0, 0
    for s, e in te_sl:
        if e - s < 2:
            continue
        di = ds.start2dec[s]
        b, ac = int(ds.best[di]), int(ds.actual[di])
        if not (s <= ac < e and s <= b < e):
            continue
        o = te_off[s]
        pk = s + int(np.argmax(pv[o:o + (e - s)]))
        loss_eng += ds.q[b] - ds.q[ac]
        loss_mod += ds.q[b] - ds.q[pk]
        same += int(pk == ac)
        n += 1
    res['value']['q_loss_engine'] = loss_eng / max(1, n)
    res['value']['q_loss_model'] = loss_mod / max(1, n)
    res['value']['same_pick'] = same / max(1, n)
    res['n_test_dec'] = len(te_sl)
    res['n_test_cand'] = int(len(te_i))
    res['n_train_dec'] = len(tr_sl)
    return res


def main():
    p3 = os.path.join(HERE, 'buffer', 'real_v3.npz')
    p4 = os.path.join(HERE, 'buffer', 'real_v4.npz')
    if not os.path.exists(p4):
        print('还没有 real_v4.npz —— 先跑 replay_export.py --keys name')
        return 1
    A, B = DS(p3, 'v3 盲视'), DS(p4, 'v4 修正')
    print('v3: %d 决策 / %d 候选' % (A.n_dec, len(A.feats)))
    print('v4: %d 决策 / %d 候选' % (B.n_dec, len(B.feats)))

    common = sorted(set(A.key) & set(B.key))
    print('对齐后共同决策 %d 个' % len(common))

    # 按局划分（与 learning_curve 同一个 rng，保证可复现）
    seeds = sorted(set(k[0] for k in common))
    rng = np.random.default_rng(20261028)
    arr = np.array(seeds)
    rng.shuffle(arr)
    n_test = max(8, int(round(len(arr) * 0.2)))
    test_seeds = set(arr[:n_test].tolist())
    tr_k = [k for k in common if k[0] not in test_seeds]
    te_k = [k for k in common if k[0] in test_seeds]
    print('训练 %d 决策 / 测试 %d 决策（%d 局）'
          % (len(tr_k), len(te_k), n_test))

    ra = evaluate(A, tr_k, te_k)
    rb = evaluate(B, tr_k, te_k)

    # ---------------- 打印 ----------------
    print('\n' + '=' * 72)
    print('① 单特征与放铳概率的 Spearman（测试集，负 = 高则更安全）')
    print('=' * 72)
    keys = ['aux.meld_read', 'aux.danger_score', 'phi.defense', 'phi.early_danger',
            'phi.route_kill', 'phi.yaku_reach', 'phi.call_keep', 'phi.read_guard',
            'phi.wait_hit', 'phi.dead_shape', 'phi.craft', 'phi.shuntsu_break']
    print('  %-20s %10s %10s %10s' % ('特征', 'v3 盲视', 'v4 修正', '改善'))
    for k in keys:
        a = ra['singles'].get(k, float('nan'))
        b = rb['singles'].get(k, float('nan'))
        d = abs(b) - abs(a) if (a == a and b == b) else float('nan')
        print('  %-20s %+10.4f %+10.4f %+10.4f' % (k, a, b, d))

    print('\n' + '=' * 72)
    print('② 危险头（不放铳率）')
    print('=' * 72)
    print('  %-22s %12s %12s' % ('指标', 'v3 盲视', 'v4 修正'))
    for k, lab in (('within_rho', '决策内 ρ'), ('within_r2', '决策内 R²'),
                   ('global_rho', '整体 ρ'), ('auc', 'AUC')):
        print('  %-22s %12.4f %12.4f' % (lab, ra['danger'][k], rb['danger'][k]))

    print('\n' + '=' * 72)
    print('③ 值头（牌效）')
    print('=' * 72)
    print('  %-22s %12s %12s' % ('指标', 'v3 盲视', 'v4 修正'))
    for k, lab in (('within_rho', '决策内 ρ'), ('within_r2', '决策内 R²'),
                   ('q_loss_engine', 'Q损失(引擎)'), ('q_loss_model', 'Q损失(模型)'),
                   ('same_pick', '与引擎同选率')):
        print('  %-22s %12.4f %12.4f' % (lab, ra['value'][k], rb['value'][k]))

    json.dump({'n_common': len(common), 'n_test_dec': ra['n_test_dec'],
               'v3': ra, 'v4': rb},
              io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
