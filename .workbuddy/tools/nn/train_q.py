# -*- coding: utf-8 -*-
"""用 Mortal Q 值训练「前两名决断器」——本项目唯一有外部判据的训练通道。

════════════════════════════════════════════════════════════════════
一、为什么必须走这条路（前面两种都失败了）
════════════════════════════════════════════════════════════════════

自博弈 899 局试过两种目标，都不行：
  · REINFORCE（奖励 = 本局点数增减）：R 的 std 4293、R=0 占 25.7%、
    单局 60 个决策共享一个终局信号 ⇒ 三轮评估 t = −0.04 / −0.75 / −0.48。
  · 模仿自身算法（BC）：按局分组 CV 复现率 60.0%，与手写 Σφ 的 60.1%
    持平 ⇒ 学不动；而且就算学会也没价值（上限就是自己）。

真实牌谱 + Mortal Q 值提供的才是**外部标准**（实测 165 局 / 962 决策）：
  Σφ 命中 Mortal 最优              50.7%
  Σφ 中位 Q 损失                   0.0000   ← 一半以上的决策它就是最优
  Σφ Q 损失 > 0.5 的决策占比        17.8%
  真实玩家 中位 Q 损失              0.0018   ← Σφ 已与真人持平
  Mortal 最优在 Σφ 排序中的位置：
      第 1 位  50.8%      第 2 位  22.2%   ← 前两名合计 73.1%
      第 3 位   8.9%      第 4 位   5.6%   第 5 位 3.0%  第 6+ 位 9.4%

⇒ **NN 不该重排，只该学会「在 Σφ 头两名之间选对」。**
   若能做到，命中率从 50.8% → 73.1%，这是明确、可验证的增量。

════════════════════════════════════════════════════════════════════
二、模型：62 维差分上的线性判别（不是 MLP）
════════════════════════════════════════════════════════════════════

对 = (Σφ 第 1 名, Σφ 第 2 名)，特征 = 两者特征的**差分**：
    37 维 φ 差 + 6 维 aux 差 + 19 维组内相对差 = 62 维
标签 = 第 1 名是否真的更好（Mortal Q 更高）。

实测对比（962 对，按局分组 5 折 CV）：
    线性差分特征        AUC 0.744  ACC 69.9%   ← 采用
    基线（全选第1名）   AUC 0.500  ACC 66.7%
    深 MLP 打分再相减   AUC ~0.50             ← 完全学不到
原因：两个候选的绝对 φ 量级相差很大（几十），差值里的有效信号
被各自的主项淹没；且 962 个样本远不够训 MLP。

★ 决策规则（关键：只在有把握时才偏离）★
    默认 pick = Σφ 第 1 名
    若 p(第2名更好) > 采纳阈值   ⇒ 改为第 2 名
实测阈值扫描（翻转次数 / Q 损失均值 / 改善 / t）：
    th=0.5  270次  0.385  +0.0392  t=+1.47
    th=0.6  125次  0.353  +0.0715  t=+3.57
    th=0.7   82次  0.355  +0.0695  t=+3.87   ← 最佳
    th=0.8   43次  0.376  +0.0486  t=+3.25
⇒ 默认 0.70。翻转率约 8.5%，不显著改变整体风格，只在"看清了"时纠错。

════════════════════════════════════════════════════════════════════
三、评估口径（比训练本身更重要）
════════════════════════════════════════════════════════════════════

不看"复现真实玩家出牌的比例"——真实玩家只有 30.7% 命中 Mortal 最优，
照抄他们就是照抄错误。看的是：

    Q_regret = Q[我们选的] − Q[Mortal 最优]      （越接近 0 越好）

对比：Mortal(0) / 真实玩家 / Σφ / Σφ+NN。只有 NN 的 regret 显著小于 Σφ
（且 |t| ≥ 2）才算真的变强。

用法：
  python train_q.py --eval-only                     # 只看基线
  python train_q.py --cv 5                          # 分组 CV + 全量训练
  python train_q.py --cv 5 --thresh 0.7 --save       # 保存上线 ckpt
"""
import argparse
import os
import sys
import time

import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
REAL = os.path.join(HERE, 'buffer', 'real_v1.npz')
OUT = os.path.join(HERE, 'ckpt', 'q_pair.npz')     # 线性模型，用 npz 存


def load_real(path):
    z = np.load(path, allow_pickle=False)
    Fm, Am, ptr, Qa = z['feats'], z['aux'], z['ptr'], z['q']
    seed = z['seed'] if 'seed' in z else np.zeros(len(ptr) - 1, np.int32)
    Xs, As, Qs, Gs = [], [], [], []
    for i in range(len(ptr) - 1):
        st, en = int(ptr[i]), int(ptr[i + 1])
        if en - st < 2:
            continue
        Xs.append(Fm[st:en])
        As.append(Am[st:en])
        Qs.append(Qa[st:en])
        Gs.append(int(seed[i]))
    return Xs, As, Qs, np.asarray(Gs), z


def build_pairs(Xs, As, Qs):
    """每决策取 Σφ 前两名，构造差分特征。"""
    D, ii, jj, y, gap, dec = [], [], [], [], [], []
    for n, (x, a, q) in enumerate(zip(Xs, As, Qs)):
        base = x.sum(1)
        o = np.argsort(base)
        i1, i2 = int(o[0]), int(o[1])
        # 差分：φ 差 + aux 差 + 组内相对差
        mx = x.max(0)
        mn = x.min(0)
        rng = np.maximum(mx - mn, 1e-6)
        rel = (x - mx) / rng * 10.0
        amx = a.max(0)
        amn = a.min(0)
        arng = np.maximum(amx - amn, 1e-6)
        arel = (a - amn) / arng * 20.0
        full = np.concatenate([x, a, rel, arel], 1)
        D.append(full[i1] - full[i2])
        ii.append(i1)
        jj.append(i2)
        y.append(1.0 if q[i1] >= q[i2] else 0.0)
        gap.append(abs(float(q[i1]) - float(q[i2])))
        dec.append(n)
    return (np.asarray(D, np.float32), np.asarray(ii), np.asarray(jj),
            np.asarray(y, np.float32), np.asarray(gap, np.float32),
            np.asarray(dec))


class LinearPair:
    """逻辑回归（torch 实现，便于与项目其它部分统一）。"""

    def __init__(self, n_feat):
        self.w = torch.zeros(n_feat)
        self.b = torch.zeros(1)
        self.mu = torch.zeros(n_feat)
        self.sd = torch.ones(n_feat)

    def fit(self, D, y, steps=2000, lr=0.05, l2=1e-3, seed=0):
        torch.manual_seed(seed)
        Dt = torch.from_numpy(D)
        yt = torch.from_numpy(y)
        self.mu = Dt.mean(0)
        sd = Dt.std(0)
        sd[sd < 1e-6] = 1.0
        self.sd = sd
        Z = (Dt - self.mu) / self.sd
        self.w = torch.zeros(D.shape[1], requires_grad=True)
        self.b = torch.zeros(1, requires_grad=True)
        opt = torch.optim.LBFGS([self.w, self.b], max_iter=steps,
                                line_search_fn='strong_wolfe')

        def closure():
            opt.zero_grad()
            lg = Z @ self.w + self.b
            loss = torch.nn.functional.binary_cross_entropy_with_logits(lg, yt)
            loss = loss + l2 * self.w.pow(2).sum()
            loss.backward()
            return loss
        opt.step(closure)
        self.w = self.w.detach()
        self.b = self.b.detach()
        return self

    def prob(self, D):
        Z = (torch.from_numpy(D) - self.mu) / self.sd
        return torch.sigmoid(Z @ self.w + self.b).numpy()

    def save(self, path, meta=None):
        import json as _json
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # ★meta 必须存成合法 JSON 字符串★
        # 之前存 str(dict) 得到的是 Python repr（单引号），json.loads 会失败，
        # 而读取端的异常被吞掉 ⇒ ckpt 静默不生效。这是个很难发现的坑。
        np.savez(path, w=self.w.numpy(), b=self.b.numpy(),
                 mu=self.mu.numpy(), sd=self.sd.numpy(),
                 meta=np.asarray([_json.dumps(meta or {})]))
        return path


def regret_of_pick(Q, pick):
    return float(Q.max() - Q[pick])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default=REAL)
    ap.add_argument('--cv', type=int, default=5)
    ap.add_argument('--thresh', type=float, default=0.70,
                    help='偏离所需置信度：p(第1名对) < 1−th 才改选第2名。'
                         'th=0.7 ⇒ p<0.3，约 8~10%% 的决策会偏离')
    ap.add_argument('--l2', type=float, default=1e-3)
    ap.add_argument('--save', action='store_true')
    ap.add_argument('--eval-only', action='store_true')
    ap.add_argument('--scan', action='store_true', help='扫描采纳阈值')
    args = ap.parse_args()

    if not os.path.exists(args.data):
        print('!! 数据不存在：%s\n   先跑 replay_export.py' % args.data)
        return 1
    Xs, As, Qs, G, raw = load_real(args.data)
    print('真实牌谱：%d 决策点 / %d 候选 / %d 局'
          % (len(Xs), sum(len(x) for x in Xs), len(set(G.tolist()))))

    # ── 基线 ────────────────────────────────────────────────
    reg_base, hit_base = [], 0
    for x, q in zip(Xs, Qs):
        p = int(np.argmin(x.sum(1)))
        reg_base.append(regret_of_pick(q, p))
        hit_base += (p == int(np.argmax(q)))
    reg_base = np.asarray(reg_base)
    print('\n=== 基线 ===')
    print('  Σφ 手写权重      Q损失 中位 %.4f 均值 %.3f  命中Mortal最优 %.1f%%'
          % (np.median(reg_base), reg_base.mean(), hit_base / len(Xs) * 100))
    if 'actual' in raw:
        ptr, act = raw['ptr'], raw['actual']
        rs = []
        for i in range(min(len(Xs), len(act))):
            a = int(act[i]) - int(ptr[i])
            if 0 <= a < len(Qs[i]):
                rs.append(regret_of_pick(Qs[i], a))
        if rs:
            print('  真实玩家(牌谱)   Q损失 中位 %.4f 均值 %.3f'
                  % (np.median(rs), np.mean(rs)))
    if args.eval_only:
        return 0

    # ── 构造前两名对 ─────────────────────────────────────────
    D, ii, jj, y, gap, dec = build_pairs(Xs, As, Qs)
    print('\n前两名对：%d（正例 %.1f%% = 第1名本来就对）'
          % (len(y), y.mean() * 100))
    print('  学习目标：把 %.1f%% 的错判改对，理论上限 73.1%% 命中' % ((1 - y.mean()) * 100))

    # ── 按局分组 CV ─────────────────────────────────────────
    games = sorted(set(G.tolist()))
    rng = np.random.default_rng(7)
    perm = rng.permutation(len(games))
    gfold = {games[k]: int(perm[k] % args.cv) for k in range(len(games))}
    pair_game = G[dec]
    fold = np.array([gfold[g] for g in pair_game.tolist()])

    print('\n=== 分组交叉验证（同局不跨折，%d 折） ===' % args.cv)
    p_oof = np.zeros(len(y))
    for k in range(args.cv):
        tr, te = fold != k, fold == k
        if not te.any() or tr.sum() < 50:
            continue
        mdl = LinearPair(D.shape[1]).fit(D[tr], y[tr], l2=args.l2)
        p_oof[te] = mdl.prob(D[te])
        print('  fold %d: train %d / test %d' % (k, tr.sum(), te.sum()))

    from sklearn.metrics import roc_auc_score
    try:
        auc = roc_auc_score(y, p_oof)
    except Exception:
        auc = float('nan')
    print('\n  OOF：AUC %.3f  ACC %.1f%%  （基线全选第1名 %.1f%%）'
          % (auc, ((p_oof > 0.5) == y).mean() * 100, y.mean() * 100))

    # ── 转成 Q 损失 ─────────────────────────────────────────
    # ★索引对齐★：p_oof 是按「配对」编号（只有前两名的那批），
    # 而这里遍历的是「决策」，两者不能用同一个 n。必须用 dec[] 映射。
    p_by_dec = np.full(len(Xs), -1.0, np.float32)
    for k, n in enumerate(dec):
        p_by_dec[n] = p_oof[k]

    def evaluate(th):
        """th = 偏离所需的置信度：认为第 1 名错、第 2 名对，需 p(第1名对) < 1−th。

        p 是「第 1 名确实更好」的概率（均值 0.67 ≈ 正例率 0.667）。
        所以"网络认为第 2 名更好"的判据是 p 足够小（< 1−th），
        不是 p 足够大 —— 这点搞反会让翻转率飙到 70% 以上、结果全面变差。
        """
        regs, nflip = [], 0
        for n, (x, q) in enumerate(zip(Xs, Qs)):
            base = x.sum(1)
            o = np.argsort(base)
            pick = int(o[0])
            pv = p_by_dec[n]
            if pv >= 0 and pv < (1.0 - th):
                pick = int(o[1])
                nflip += 1
            regs.append(regret_of_pick(q, pick))
        return np.asarray(regs), nflip

    print('\n=== OOF Q 损失（采纳阈值扫描） ===')
    rows = []
    for th in ([0.5, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9] if args.scan
               else [args.thresh]):
        regs, nflip = evaluate(th)
        d = reg_base - regs
        sd = d.std(ddof=1) if len(d) > 1 else 1e-9
        t = d.mean() / (sd / np.sqrt(len(d))) if sd > 1e-9 else 0.0
        rows.append((th, nflip, regs.mean(), d.mean(), t))
        print('  th=%.2f  翻转 %3d 次(%4.1f%%)  均值 %.3f(基线 %.3f)  '
              '改善 %+.4f  t=%+.2f  %s'
              % (th, nflip, nflip / len(Xs) * 100, regs.mean(),
                 reg_base.mean(), d.mean(), t,
                 '显著' if abs(t) >= 2.0 else '不显著'))

    best = max(rows, key=lambda r: (r[3], r[4]))
    print('\n  最佳阈值 th=%.2f（改善 %+.4f, t=%+.2f）' % (best[0], best[3], best[4]))
    if best[3] <= 0 or best[4] < 2.0:
        print('\n!! 没有显著改善 ⇒ 这个模型不该上线')
        print('   可能原因：① 数据只有 %d 决策，样本太少；'
              '② 前两名之间的差异确实接近随机。' % len(Xs))
        print('   下一步：用 replay_export.py 扩到更多局（当前 165/440 可用）。')
        return 2

    print('\n✓ 显著改善：Q 损失 %.3f → %.3f（−%.1f%%），翻转率 %.1f%%'
          % (reg_base.mean(), best[2],
             (reg_base.mean() - best[2]) / reg_base.mean() * 100,
             best[1] / len(Xs) * 100))

    if args.save:
        mdl = LinearPair(D.shape[1]).fit(D, y, l2=args.l2)
        p = mdl.save(OUT, {'thresh': best[0], 'auc': auc,
                           'acc': float(((p_oof > 0.5) == y).mean()),
                           'n_pairs': int(len(y)), 'n_dec': len(Xs),
                           'q_regret_base': float(reg_base.mean()),
                           'q_regret_nn': float(best[2]),
                           'n_flip': int(best[1]),
                           't': float(best[4]),
                           'ts': time.strftime('%Y-%m-%d %H:%M:%S')})
        print('→ %s' % p)
    else:
        print('（未保存；加 --save 写入 ckpt/q_pair.npz）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
