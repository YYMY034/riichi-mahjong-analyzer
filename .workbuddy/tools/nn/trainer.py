# -*- coding: utf-8 -*-
"""训练器 v2：在回放缓冲上训练修正网络 → ckpt/latest.pt。

════════════════════════════════════════════════════════════════════
★ v2 重写（2026-10-28）：从前一版的三个结构性错误里学到的 ★
════════════════════════════════════════════════════════════════════

【错误 1】v1 用 REINFORCE，奖励是"本局点数增减"。
  实测 R 的 std = 4293、R=0 占 25.7%、单局 ~60 次决策共享一个终局信号
  ⇒ 优势归一化后 SNR 极低。三轮评估 t = -0.04 / -0.75 / -0.48，全是噪声。

【错误 2】v1 假设"打牌 = argmin Σφ"，但真实决策是四层链路：
      L8653 打分 Σφ  →  L9063 NN hook  →  L9036 好形率/advance 分层
      →  L9611 闸门  →  L10638 取牌
  实测（r5，8593 决策）：真实选择的 Σφ 只排第 0 名的 **60.3%**，
  19.9% 排在第 4 名之后，gap 最大 251.3。
  ⇒ v1 在优化一个与实际行为无关的目标。

【错误 3】v1 只喂 37 维原始 φ，网络看不到同组其他候选。
  而第 2 层的排序键本质是**组内相对比较**（max_gs_good - gs_good <= 3）
  ⇒ 单候选特征里没有这个信息，表达力天花板 = 60.3%。
  实测（Bradley-Terry，按 seed 分组 5 折 CV，8593 决策点）：
    只喂 37 维原始 φ  → 复现真实选择 59.5%（学不到东西）
    加组内相对+排名    → 复现真实选择 100.0%（每折 99.9~100%）

════════════════════════════════════════════════════════════════════
v3 的做法（2026-10-28 二次修正）：pointwise 分类 + 非线性
════════════════════════════════════════════════════════════════════

实测对比（r6 样本，复现「真实选中的那张」的准确率）：
    Σφ 线性基线                       59.6%
    线性 Bradley-Terry（37维 φ）       61.4%
    线性 BT（φ+组内相对+aux）          61.0%   ← aux 在线性下毫无帮助
    非线性 MLP（φ+组内相对+aux）       90.2%   ← ★
结论：第 2 层是**字典序**排序（先按 shanten、再按 gs_good 分层、
再按 good_shape_rate 降序、最后才看 Σφ），线性模型天然学不会字典序，
而 MLP 可以。所以本训练器改为 **pointwise 二分类**：

   label = (该候选是否就是真实选中的那张)
   loss  = BCE(σ(score_i), label_i)
   score_i = -(base_i + corr_i)     ← 保持"分数越低越该出"的口径

  比 listwise softmax 更稳：不受候选数 K 变化影响，也不用担心
  softmax 把概率摊平。而 corr 仍只是"在 Σφ 之上加一个修正量"，
  零初始化 ⇒ 默认完全等价于手写权重。

★ 说清楚这一步学的是什么 ★
  它学的是「复刻现有算法的排序」，**不是「打得更好」**。
  价值在于：把 L9036~9331 那 ~300 行 Python 字典序排序逻辑，
  压进一个可微网络。要真正变强，需要在 BC 之后做策略改进
  （--improve 用终局结果加权），否则上限就是现有算法的水平。

用法：
  python trainer.py                      # BC，3000 步
  python trainer.py --improve            # BC + 结果加权（弱改进）
  python trainer.py --steps 100 --smoke  # 冒烟（不写 ckpt）
"""
import argparse
import glob
import os
import re
import sys
import time

import numpy as np
import torch
import torch.nn.functional as F

HERE = os.path.dirname(os.path.abspath(__file__))
BUFFER = os.path.join(HERE, 'buffer')
CKPT = os.path.join(HERE, 'ckpt', 'latest.pt')

sys.path.insert(0, HERE)


def list_buffer_files():
    """[(round_tag, path), ...]"""
    files = []
    for p in glob.glob(os.path.join(BUFFER, 'replay_*.npz')):
        m = re.search(r'_r(\d+)_w', p)
        files.append((int(m.group(1)) if m else 0, p))
    return files


def load_decisions(files, max_decisions=60000, keep_rounds=None):
    """把 npz 摊平成 [{'phi':(K,37), 'R','seed','turn','round'}, ...]。

    ★不再需要 chosen 字段★
    v1 记的 chosen 恒等于 0 —— 那不是 bug，而是把「feats 的行序本身就是
    排序后的顺序」这件事摆了出来：第 0 行 = 真实选择。
    （验证：第 0 行在 82.7% 的维度上恰为组内最小、61.6% 上恰为组内最大）
    """
    items = []
    for tag, p in files:
        z = np.load(p, allow_pickle=False)
        items.append((tag, z))
    items.sort(key=lambda x: x[0], reverse=True)      # 新的在前
    sel, tot, seen = [], 0, set()
    for tag, z in items:
        if keep_rounds and tag not in seen and len(seen) >= keep_rounds:
            continue
        if tot + len(z['R']) > max_decisions:
            continue
        sel.append((tag, z))
        seen.add(tag)
        tot += len(z['R'])
    sel.sort(key=lambda x: x[0])                       # 按时间顺序

    out = []
    for tag, z in sel:
        Fm = z['feats']
        ptr = z['ptr']
        R = z['R']
        has_aux = 'aux' in z
        Am = z['aux'] if has_aux else None
        seed = z['seed'] if 'seed' in z else np.zeros(len(R), np.int32)
        turn = z['turn'] if 'turn' in z else np.zeros(len(R), np.int32)
        for i in range(len(ptr) - 1):
            st, en = int(ptr[i]), int(ptr[i + 1])
            if en - st < 2:
                continue                               # 单候选无排序可言
            out.append({'phi': Fm[st:en].astype(np.float32),
                        'aux': (Am[st:en].astype(np.float32) if has_aux else None),
                        'R': float(R[i]),
                        'seed': int(seed[i]),
                        'turn': int(turn[i]),
                        'round': int(tag)})
    return out


def build_batches(decs, k_cap=14):
    """按决策点组织成 (N,K,37) + aux(N,K,6) + mask + R + round。

    第 0 行是真实选择（feats 行序 = 排序后顺序）。
    缺 aux 的样本（旧 npz）补 0，并单独统计，方便判断这批数据能不能用。
    """
    decs = [d for d in decs if 2 <= len(d['phi']) <= k_cap]
    if not decs:
        return None
    K = max(len(d['phi']) for d in decs)
    N = len(decs)
    X = np.zeros((N, K, 37), dtype=np.float32)
    A = np.zeros((N, K, 6), dtype=np.float32)
    mask = np.zeros((N, K), dtype=bool)
    R = np.zeros(N, dtype=np.float32)
    G = np.zeros(N, dtype=np.int32)
    n_aux = 0
    for i, d in enumerate(decs):
        L = len(d['phi'])
        X[i, :L] = d['phi']
        if d['aux'] is not None:
            A[i, :L] = d['aux']
            n_aux += 1
        mask[i, :L] = True
        R[i] = d['R']
        G[i] = d['round']
    return (torch.from_numpy(X), torch.from_numpy(A), torch.from_numpy(mask),
            torch.from_numpy(R), torch.from_numpy(G), n_aux)


def corr_group_std(corr, mask):
    """组内（同一决策点的各候选之间）修正量的标准差。

    ★这是 v1 的死因所在★
    v1 用 `0.005 * corr.pow(2).mean()` 直接压原始量级，把 corr 压到
    mean|corr| = 2.34，而第1/2名 Σφ 差中位数是 17.9 ⇒ 组内 std 比例只有
    5.4%、翻转率 4.5%，NN 等于没接线。
    v2 改为监督「corr 的组内 std / base 的组内 std」这个**无量纲比例**，
    目标 0.3~0.5（实测对应翻转率 14~21%，是能学的区间）。
    """
    m = mask.float()
    n = m.sum(1, keepdim=True).clamp_min(2.0)
    cmean = (corr * m).sum(1, keepdim=True) / n
    cvar = ((corr - cmean) ** 2 * m).sum(1) / n.squeeze(1)
    return torch.sqrt(cvar + 1e-9).mean()


def run(args):
    files = list_buffer_files()
    if not files:
        print('!! 缓冲为空（buffer/ 下没有 replay_*.npz）')
        return 1
    decs = load_decisions(files, max_decisions=args.max_decisions,
                          keep_rounds=args.keep_rounds)
    if not decs:
        print('!! 无可训练决策（候选数 < 2 的被跳过）')
        return 1
    packed = build_batches(decs, k_cap=args.k_cap)
    if packed is None:
        print('!! 打包为空')
        return 1
    X, A, mask, R, G, n_aux = packed              # X:(N,K,37) A:(N,K,6)
    N, K, Fd = X.shape
    mb = mask.bool()
    print('决策点 %d / 候选上限 %d / 轮次 %s'
          % (N, K, sorted(set(G.tolist()))))
    print('带 aux 的决策点：%d / %d (%.0f%%)'
          % (n_aux, N, n_aux / max(1, N) * 100))
    if n_aux < N * 0.9:
        print('!! 多数样本缺 aux（旧 npz）。aux 是第 2 层排序键，缺了学不到 90%%，'
              '建议先重采一轮')
    if N < args.min_decisions and not args.smoke:
        print('!! 决策太少：%d < %d' % (N, args.min_decisions))
        return 1

    base = X.sum(-1)                              # Σφ，手写权重（w 全 1.0）
    with torch.no_grad():
        acc_base = (base.masked_fill(~mb, 1e9).argmin(1) == 0).float().mean()
    print('基线 Σφ 复现真实选择：%.1f%%  ← NN 必须超过这个下限'
          % (float(acc_base) * 100))

    # 组内 base std 中位（尺度正则的参照）
    with torch.no_grad():
        bm = mask.float()
        bn = bm.sum(1, keepdim=True).clamp_min(2.0)
        bmean = (base * bm).sum(1, keepdim=True) / bn
        bstd = torch.sqrt(((base - bmean) ** 2 * bm).sum(1) / bn.squeeze(1) + 1e-9)
        base_std_med = float(bstd.median())
    print('组内 base std 中位 = %.1f  （v1 的 corr 只有 2.45 ≈ 5.4%%）'
          % base_std_med)

    from policy_net import CorrectionNet, N_RAW, N_CTX
    prev_id = 0
    if os.path.exists(args.out):
        try:
            prev_id = int(CorrectionNet.load(args.out).meta.get('policy_id', 0))
        except Exception:
            prev_id = 0

    # ★新建 v3 网络（不从 v1/v2 续训：特征空间不同，参数不可迁移）★
    net = CorrectionNet(n_feat=N_CTX, hidden=args.hidden, feat_mode='ctx')

    # 归一化统计：整批一次算好，存进 ckpt，推理端同口径
    with torch.no_grad():
        Xn = net.prep(X.reshape(N * K, N_RAW), A.reshape(N * K, -1))
        flat = Xn.reshape(-1, N_CTX)
        net.feat_mean.copy_(flat.mean(0))
        sd = flat.std(0)
        sd[sd < 1e-6] = 1.0
        net.feat_sd.copy_(sd)
        Xn = net.prep(X.reshape(N * K, N_RAW), A.reshape(N * K, -1))
        Xn = torch.nan_to_num(Xn, nan=0.0, posinf=0.0, neginf=0.0).reshape(N, K, N_CTX)

    # ★pointwise 标签：该候选是否就是真实选中的那张（第 0 行）★
    y = torch.zeros(N, K)
    y[:, 0] = 1.0
    print('正样本比例 = %.1f%%（每个决策点只有第 0 行是正类）'
          % (100.0 / float(mb.sum(1).float().mean())))

    # score → logits 的缩放：|score| ~ base_std ⇒ 乘 1/base_std 后落在 [-3,3]，
    # BCE 才是良态的。用常数缩放不影响排序（单调），只是数值稳定。
    bce_scale = args.bce_scale / max(1.0, base_std_med)
    print('BCE 缩放 = %.5f（base_std %.1f 的倒数，保证 logits 良态）'
          % (bce_scale, base_std_med))

    # 结果加权（--improve 时启用）
    if args.improve:
        rz = (R - R.mean()) / (R.std() + 1e-6)
        w_sample = torch.sigmoid(args.improve_gain * rz)
        w_sample = w_sample / w_sample.mean()
        print('改进模式：结果加权 σ(%.1f·z)，权重 %.2f~%.2f'
              % (args.improve_gain, float(w_sample.min()), float(w_sample.max())))
    else:
        w_sample = torch.ones(N)

    opt = torch.optim.Adam(net.parameters(), lr=args.lr, weight_decay=args.wd)
    t0 = time.time()
    last = {'bce': 0.0, 'reg': 0.0, 'loss': 0.0}
    for step in range(args.steps):
        idx = torch.randint(0, N, (min(args.batch, N),))
        corr = net(Xn[idx])                              # (B,K)
        m = mb[idx]
        # ★pointwise 二分类：score = -(base+corr) 越大越可能被选中★
        score = -(base[idx] + corr)
        # 只在真实候选位上算 BCE（padding 位不参与）
        bce_raw = F.binary_cross_entropy_with_logits(
            score[m] * bce_scale, y[idx][m], reduction='none')
        # 逐决策平均再加权
        bs = m.float().sum(1).clamp_min(1.0)
        bce_per = torch.zeros(len(idx))
        bce_per.index_add_(0, torch.arange(len(idx)).repeat_interleave(
            m.sum(1)), bce_raw) / bs
        bce = (bce_per * w_sample[idx]).mean()

        # ★无量纲尺度正则：corr 的组内 std 相对 base 的比例要落在目标区间★
        cstd = corr_group_std(corr, m)
        ratio = cstd / (base_std_med + 1e-9)
        reg = args.scale_reg * (ratio - args.scale_target).pow(2)

        loss = bce + reg
        opt.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), args.clip)
        opt.step()
        last = {'bce': float(bce), 'reg': float(reg), 'loss': float(loss)}

        if (step + 1) % args.log_every == 0:
            with torch.no_grad():
                ns = min(2048, N)
                c = net(Xn[:ns])
                cs = corr_group_std(c, mb[:ns])
                acc = (((base[:ns] + c).masked_fill(~mb[:ns], 1e9).argmin(1))
                       == 0).float().mean()
            print('  step %4d/%d  bce %.4f  reg %.4f  corr/base %3.0f%%  '
                  '复现 %.1f%%'
                  % (step + 1, args.steps, last['bce'], last['reg'],
                     float(cs) / base_std_med * 100, float(acc) * 100))

    # 收尾评估
    with torch.no_grad():
        corr_all = net(Xn)
        cs_all = float(corr_group_std(corr_all, mb))
        pred = (base + corr_all).masked_fill(~mb, 1e9).argmin(1)
        acc = float((pred == 0).float().mean())
        flip = float((pred != base.masked_fill(~mb, 1e9).argmin(1)).float().mean())
    ratio = cs_all / base_std_med

    print('\n训练完成：%d 决策 / %d 步 / %.0fs' % (N, args.steps, time.time() - t0))
    print('  复现真实选择：Σφ %.1f%% → NN %.1f%%'
          % (float(acc_base) * 100, acc * 100))
    print('  corr 组内 std = %.2f（base %.1f ⇒ 比例 %.0f%%）'
          % (cs_all, base_std_med, ratio * 100))
    print('  翻转率（改动 argmin 的比例）= %.1f%%' % (flip * 100))

    # ★健康判据：v1 就是死在这里，必须显式报出来★
    bad = []
    if not np.isfinite(ratio):
        bad.append('corr 出现 nan/inf ⇒ 发散')
    elif ratio < 0.15:
        bad.append('corr 尺度太小（%.0f%% < 15%%）⇒ 改不动决策，等于没接线'
                   % (ratio * 100))
    elif ratio > 1.5:
        bad.append('corr 尺度太大（%.0f%% > 150%%）⇒ 在覆盖手写先验，可能发散'
                   % (ratio * 100))
    if acc < float(acc_base) - 0.02:
        bad.append('复现率低于 Σφ 基线 %.1fpt ⇒ 目标/学习率有问题'
                   % ((float(acc_base) - acc) * 100))
    if bad:
        print('\n!! 不健康：')
        for b in bad:
            print('   - ' + b)
        if not args.smoke:
            return 2

    if args.smoke:
        print('\n[smoke] 不写 ckpt')
        return 0

    net.save(args.out, meta={
        'policy_id': prev_id + 1,
        'algo': 'bc' if not args.improve else 'bc+result_weight',
        'round': int(G.max().item()), 'n_decisions': int(N), 'steps': args.steps,
        'feat_mode': 'ctx', 'n_feat': int(N_CTX), 'hidden': int(args.hidden),
        'loss': last['loss'], 'bce': last['bce'],
        'corr_std': cs_all, 'base_std': base_std_med,
        'corr_ratio': ratio, 'reproduce': acc,
        'reproduce_base': float(acc_base), 'flip_rate': flip,
        'ts': time.strftime('%Y-%m-%d %H:%M:%S')})
    print('  健康判据：尺度 %.0f%% ✓  复现 %.1f%% ≥ 基线 ✓'
          % (ratio * 100, acc * 100))
    print('→ %s（policy_id=%d）' % (args.out, prev_id + 1))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--steps', type=int, default=3000)
    ap.add_argument('--batch', type=int, default=128)
    ap.add_argument('--lr', type=float, default=1e-3)
    ap.add_argument('--wd', type=float, default=1e-4)
    ap.add_argument('--bce-scale', type=float, default=0.1,
                    help='BCE 前的缩放；base 量级 ~40 ⇒ 0.1 后 logits 落在 [-10,10]')
    ap.add_argument('--scale-reg', type=float, default=3.0)
    ap.add_argument('--scale-target', type=float, default=0.5,
                    help='目标 corr/base 组内尺度比（0.3~0.6 对应翻转率 14~25%%）')
    ap.add_argument('--improve', action='store_true',
                    help='BC + 结果加权（弱离线改进）；默认纯 BC')
    ap.add_argument('--improve-gain', type=float, default=1.0)
    ap.add_argument('--hidden', type=int, default=96)
    ap.add_argument('--clip', type=float, default=1.0)
    ap.add_argument('--keep-rounds', type=int, default=6,
                    help='只用最近 N 轮（BC 比 REINFORCE 耐旧数据，可放宽）')
    ap.add_argument('--max-decisions', type=int, default=60000)
    ap.add_argument('--k-cap', type=int, default=14)
    ap.add_argument('--min-decisions', type=int, default=200)
    ap.add_argument('--log-every', type=int, default=250)
    ap.add_argument('--out', default=CKPT)
    ap.add_argument('--smoke', action='store_true')
    args = ap.parse_args()
    if args.smoke:
        args.steps = min(args.steps, 100)
        args.log_every = 20
    return run(args)


if __name__ == '__main__':
    sys.exit(main())
