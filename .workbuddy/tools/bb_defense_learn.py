# -*- coding: utf-8 -*-
"""防守头（defense head）—— 用真值标签学"他是不是在等这张"。

为什么要单独学一个头，而不是继续调 `_danger_against`：
  `bb_defense_auc.py` 已经量出来，那套 15k 行的启发式危险度在**决策集**
  （我手里能打的 14 张）上的 AUC ≈ 0.65，和"公开张数"这一个特征打平。
  继续在 37 个手写阈值上拧，拧不出新信息 —— 缺的不是参数，是**从数据里
  拟合出来的判别方向**。

数据从哪来（这是整套系统里唯一有真值的地方）：
  模拟器知道每家的真手牌 ⇒ "这张牌是不是他正在等的"是**确定标签**，
  不需要任何猜测。实战里没有这个标签，所以这个头只能在模拟器里训。

防泄漏三条红线：
  ① 特征只用**决策时公开可见**的量（牌本身 / 已见 / 现物 / 筋 / 牌河结构
     / 巡目 / 副露 / 立直），绝不碰对手手牌、也不碰 `sh`（他几向听）；
  ② 按**局**切分（同 seed 的所有决策只落在同一侧）—— 同一局的牌墙、
     同一批对手习惯高度相关，按行随机切会把测试集信息漏进训练集；
  ③ 只在决策集（我手里能打的牌）上评估，因为打不出去的牌没有决策意义。

用法：
  <python> bb_defense_learn.py --rows _def_rows.json
"""
import argparse
import json
import sys

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler

sys.stdout.reconfigure(encoding='utf-8')

TILE_F = 12
CTX_F = 10


def build(rows, scope='hand', with_danger=False):
    """把行摊成 (X, y, groups, rowid, danger)。

    ★`groups` 与 `rowid` 是两个不同的分组★
      · groups（按局 seed）用于 **交叉验证切分** —— 同一局的牌墙、同一批
        对手习惯高度相关，必须整局落在一侧；
      · rowid（按"决策点×对手"）用于 **Top-k 召回** —— 排序只在同一手牌
        内部比才有意义。第一版拿 groups 去算 top-k，等于把一局几十个
        决策的 34 张牌混成一堆排序，Top1 召回直接掉到 1.3%，纯属口径错。

    `with_danger=True` 时把**手写危险度**当成第 0 个特征 ⇒ 模型只需要学
    "在规则之上该修多少"（残差学习）。规则本身不含标签信息（它只看公开
    信息），所以这不是泄漏；而小样本下"学修正"比"从零学"稳得多。
    """
    X, y, g, rid, dg = [], [], [], [], []
    for ri, r in enumerate(rows):
        for i in range(34):
            if scope == 'hand' and not r['hand'][i]:
                continue
            f = list(r['feat'][i])
            # 用 row['seen'] 覆盖 feat 的"已见"两格：早期采集的文件里这两格
            # 因为键类型搞错恒为 0（见 bb_defense_auc._pub_feat 的注释）。
            # row['seen'] 一直是按牌对象查的，是正确的。
            f[5] = float(r['seen'][i])
            f[6] = 1.0 if r['seen'][i] >= 3 else 0.0
            f += [r['turn'] / 18.0, r['live'] / 70.0,
                  r['opp_melds'] / 4.0, r['opp_riichi'],
                  r['opp_ndisc'] / 18.0, r['opp_tsumogiri'] / 18.0]
            f += [x / 6.0 for x in r['opp_suit']]
            if with_danger:
                f = [r['d'][i] / 10.0] + f
            X.append(f)
            y.append(r['lab'][i])
            g.append(r['seed'])
            rid.append(ri)
            dg.append(r['d'][i])
    return (np.asarray(X, dtype=np.float64), np.asarray(y, dtype=np.int32),
            np.asarray(g), np.asarray(rid), np.asarray(dg, dtype=np.float64))


def topk_recall_flat(scores, y, rid, k):
    """并列感知 Top-k 召回：按**决策点**分组，不按局。"""
    num = 0.0
    den = 0
    for gid in np.unique(rid):
        m = rid == gid
        sc, lab = scores[m], y[m]
        npos = int(lab.sum())
        if npos == 0:
            continue
        den += npos
        levels = {}
        for s, l in zip(sc, lab):
            levels.setdefault(float(s), []).append(int(l))
        hit, used = 0.0, 0
        for s in sorted(levels, reverse=True):
            arr = levels[s]
            take = min(len(arr), k - used)
            if take <= 0:
                break
            got = sum(arr)
            hit += got if take == len(arr) else got * take / float(len(arr))
            used += take
            if used >= k:
                break
        num += hit
    return num / den if den else None


def learning_curve(rows, scope, C, fracs=(0.25, 0.5, 0.75, 1.0), reps=3):
    """学习曲线：只用前 x% 的**局**训练，在固定测试局上测。

    要回答的问题是"**再加数据还有用吗**"：
      · AUC 随数据量还在明显上升 ⇒ 瓶颈是数据，加局数就能继续涨；
      · 已经走平 ⇒ 瓶颈是特征/模型结构，加数据白花钱。
    这个判断直接决定后面是"再跑 200 局"还是"改特征"。
    """
    X, y, g, rid, dg = build(rows, scope)
    seeds = np.unique(g)
    rng = np.random.RandomState(0)
    rng.shuffle(seeds)
    n_te = max(3, len(seeds) // 4)
    te_seeds = set(seeds[:n_te].tolist())
    tr_seeds_all = [s for s in seeds[n_te:]]
    out = []
    for f in fracs:
        n_tr = max(2, int(len(tr_seeds_all) * f))
        aucs, a0 = [], []
        for rep in range(reps):
            pick = rng.choice(tr_seeds_all, size=n_tr, replace=False)
            tr = np.isin(g, pick)
            te = np.isin(g, list(te_seeds))
            if tr.sum() < 50 or te.sum() < 50:
                continue
            sc = StandardScaler().fit(X[tr])
            m = LogisticRegression(C=C, max_iter=2000)
            m.fit(sc.transform(X[tr]), y[tr])
            p = m.predict_proba(sc.transform(X[te]))[:, 1]
            aucs.append(roc_auc_score(y[te], p))
            a0.append(roc_auc_score(y[te], dg[te]))
        if aucs:
            out.append((f, n_tr, float(np.mean(aucs)), float(np.mean(a0))))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rows', default='_def_rows.json')
    ap.add_argument('--C', type=float, default=0.5)
    ap.add_argument('--folds', type=int, default=5)
    ap.add_argument('--curve', action='store_true',
                    help='跑学习曲线（判断瓶颈是数据还是特征）')
    ap.add_argument('--residual', action='store_true',
                    help='把危险度当第 0 个特征（学"在规则之上修多少"）')
    args = ap.parse_args()

    with open(args.rows, encoding='utf-8') as f:
        rows = json.load(f)
    rows = [r for r in rows if any(r['lab'])]
    print('载入 %d 组（有真待牌）' % len(rows))

    if args.curve:
        print('\n学习曲线（测试局固定 25%%，其余按比例抽训练局，重复 3 次）')
        for scope in ('hand', 'all34'):
            print('\n  口径 %s' % scope)
            print('  %8s %8s %10s %12s' % ('训练局占比', '训练局数',
                                           '防守头AUC', '危险度AUC'))
            for f, n, a, a0 in learning_curve(rows, scope, args.C):
                print('  %7.0f%% %8d %10.3f %12.3f'
                      % (f * 100, n, a, a0))
        return

    for scope in ('hand', 'all34'):
        X, y, g, rid, dg = build(rows, scope)
        if len(X) < 200:
            print('%s: 样本太少（%d）' % (scope, len(X)))
            continue
        base = y.mean()
        print('\n' + '=' * 70)
        print('口径 %s：%d 个(牌)样本，正类率 %.1f%%，%d 局'
              % (scope, len(X), base * 100, len(np.unique(g))))
        print('  [基线] 算法危险度      AUC %.3f  Top1 %.1f%%  Top3 %.1f%%'
              % (roc_auc_score(y, dg),
                 topk_recall_flat(dg, y, rid, 1) * 100,
                 topk_recall_flat(dg, y, rid, 3) * 100))
        print('  [基线] 随机            AUC 0.500')

        gkf = GroupKFold(n_splits=min(args.folds, len(np.unique(g))))
        aucs, auc_d, t1s, t3s = [], [], [], []
        oof = np.zeros(len(y))
        for tr, te in gkf.split(X, y, groups=g):
            sc = StandardScaler().fit(X[tr])
            m = LogisticRegression(C=args.C, max_iter=2000, class_weight=None)
            m.fit(sc.transform(X[tr]), y[tr])
            p = m.predict_proba(sc.transform(X[te]))[:, 1]
            oof[te] = p
            aucs.append(roc_auc_score(y[te], p))
            auc_d.append(roc_auc_score(y[te], dg[te]))
            t1s.append(topk_recall_flat(p, y[te], rid[te], 1))
            t3s.append(topk_recall_flat(p, y[te], rid[te], 3))

        print('  [学到] 防守头          AUC %.3f  （各折 %s）'
              % (np.mean(aucs), ' '.join('%.2f' % a for a in aucs)))
        print('         同折上算法危险度  AUC %.3f  ← 同一批测试局'
              % np.mean(auc_d))
        print('  Top1 召回 %.1f%%   Top3 召回 %.1f%%'
              % (np.mean([x for x in t1s if x is not None]) * 100,
                 np.mean([x for x in t3s if x is not None]) * 100))
        print('  全量 OOF：AUC %.3f  Top1 %.1f%%  Top3 %.1f%%'
              % (roc_auc_score(y, oof),
                 topk_recall_flat(oof, y, rid, 1) * 100,
                 topk_recall_flat(oof, y, rid, 3) * 100))

    # 全量训练一次，把系数打出来 —— 这是要接进主程序当第 38 项特征的
    X, y, g, rid, dg = build(rows, 'hand')
    sc = StandardScaler().fit(X)
    m = LogisticRegression(C=args.C, max_iter=2000).fit(sc.transform(X), y)
    names = (['is_man', 'is_pin', 'is_sou', 'is_honor', 'value', 'seen',
              'seen_ge3', 'his_genbutsu', 'my_genbutsu', 'suji',
              'his_same_suit', 'his_adjacent']
             + ['turn', 'live', 'his_melds', 'his_riichi', 'his_ndisc',
                'his_tsumogiri', 'his_suit_man', 'his_suit_pin',
                'his_suit_sou', 'his_suit_honor'])
    coef = m.coef_[0] / sc.scale_          # 换算回原始量纲
    order = np.argsort(-np.abs(coef))
    print('\n' + '=' * 70)
    print('学到的系数（原始量纲，正 = 越危险）：')
    for i in order:
        print('  %-16s %+7.4f' % (names[i] if i < len(names) else 'f%d' % i,
                                  coef[i]))
    print('=' * 70)


if __name__ == '__main__':
    main()
