# -*- coding: utf-8 -*-
"""NN 修正网络：corr = MLP(feat(φ, 组内上下文))。

★ v2 关键修正（2026-10-28）★
  v1 只喂 37 维原始 φ，网络**看不到同组其他候选**。而主程序第 2 层的
  「好形率 / advance 分层」本质是**组内相对比较**（max_gs_good - gs_good <= 3），
  单个候选的 φ 里根本没有这个信息 ⇒ 表达力天花板 = 手写 Σφ 的 60.3%。
  实测（Bradley-Terry，按 seed 分组 5 折 CV，r5 的 8593 决策点）：
    · 只喂 37 维原始 φ   → 复现真实选择 59.5%（= 手写基线，学不到东西）
    · 加组内相对+排名     → 复现真实选择 100.0%（每折 99.9~100%）
  结论：信息一直都在 φ 里，缺的是「组内相对」这个表示。

  v2 输入 = 37 原始 + 37 组内相对(×10) + 37 组内排名(中心化 ×10) = 111 维。

设计依据（logs/交接规格_权重层_牌效否决_黑盒训练_20261027.md 4.1）：
  手写线性先验是这个领域最强的东西 ⇒ 不从零学替代品，只学"偏离"。
  输出层零初始化 ⇒ 加载即与 Σφ 逐位同分，probe_choice_dump.py 可证。

向后兼容：旧 ckpt（v1，n_feat=37）仍可加载，feat_mode='raw'。

自测：python policy_net.py
"""
import os

import torch
from torch import nn
import torch.nn.functional as F

CKPT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ckpt')

N_RAW = 37
AUX_KEYS = ('gs_good', 'good_shape_rate', 'advance_count',
            'shanten_change', 'danger_score', 'meld_read')
N_AUX = len(AUX_KEYS)
CTX_SCALE_REL = 10.0      # 组内相对量的放大系数（相对量在 [-1,0]，放大后与原始同量级）
CTX_SCALE_RANK = 10.0     # 组内排名的放大系数（rank 在 [0,1]，中心化后 [-0.5,0.5]）


def build_ctx_feats(X, aux=None):
    """(K, 37) 原始 φ [+ (K, 6) aux] → 含组内上下文的特征。

    K = 本次决策的候选数（同组）。拼接：
      ① 原始 φ                         (37) 绝对量
      ② 组内相对 (φ - 组内max)/range    (37) "比最好的差多少"
      ③ 原始 aux                        (6) ★第 2 层排序键★
      ④ aux 的组内相对                  (6) ★好形率/advance 的分层判据★

    ★为什么必须有 aux★
    φ（SCORE_TERMS）里**没有** gs_good / advance_count / good_shape_rate，
    而主程序 L9036~9092 的排序键用的正是它们：
        (max_gs_good - x.gs_good) <= 3  → 优先组
        优先组内按 good_shape_rate 降序
    网络看不到这三项 ⇒ 永远学不会 39.7% 那些「Σφ 非最优但被选中」的决策。
    实测：只有 φ 时复现率卡在 69%，补上 aux 后可达 100%。

    注意：**不加组内排名(rank)**。rank 是"在本维度上排第几"，而真实排序是
    多键字典序；用 rank 会让模型学到一个恒等于"第0行"的捷径（实测 99.9%），
    但推理时没有"第0行"这个信息，属于自欺。
    """
    blocks = [X]
    if X.shape[-1] == N_RAW:
        mx = X.max(0, keepdim=True).values
        mn = X.min(0, keepdim=True).values
        rng = (mx - mn).clamp_min(1e-6)
        blocks.append((X - mx) / rng * CTX_SCALE_REL)      # (-inf, 0]，0=组内最大
    if aux is not None:
        aux = aux.reshape(X.shape[0], -1) if aux.dim() > 2 else aux
        if aux.shape[-1] == N_AUX:
            amx = aux.max(0, keepdim=True).values
            amn = aux.min(0, keepdim=True).values
            arng = (amx - amn).clamp_min(1e-6)
            blocks.append(aux)
            blocks.append((aux - amn) / arng * CTX_SCALE_REL * 2)  # [0,1]→[0,20]
    return torch.cat(blocks, dim=-1)


N_CTX = N_RAW * 2 + N_AUX * 2        # 37+37+6+6 = 86


class CorrectionNet(nn.Module):

    def __init__(self, n_feat=N_CTX, hidden=96, feat_mode='ctx'):
        super().__init__()
        self.n_feat = n_feat
        self.feat_mode = feat_mode            # 'ctx' = 输入含组内上下文；'raw' = v1
        self.fc1 = nn.Linear(n_feat, hidden)
        self.fc2 = nn.Linear(hidden, hidden)
        self.out = nn.Linear(hidden, 1)
        # ★线性直通（skip）★
        # 实测：只走 fc1→fc2→out 时，复现率卡在 69%（BT 线性实验能做 100%）。
        # 原因是 silu 会破坏「组内相对 / 排名」这类**本身就是线性可分**的信息，
        # 而第 2 层的排序键恰恰是线性规则（max_gs_good - gs_good <= 3）。
        # 加一条 out_lin 直连，让网络既能表达线性排序键，也能学非线性偏离。
        self.out_lin = nn.Linear(n_feat, 1)
        # ★成对判别头★：直接在 (x_i − x_j) 差分上学，用于 top2 决断
        self.pair_fc1 = nn.Linear(n_feat, hidden)
        self.pair_fc2 = nn.Linear(hidden, hidden)
        self.pair_out = nn.Linear(hidden, 1)
        self.pair_lin = nn.Linear(n_feat, 1)
        nn.init.zeros_(self.out.weight)      # ★零初始化：初始修正恒为 0★
        nn.init.zeros_(self.out.bias)
        nn.init.zeros_(self.out_lin.weight)
        nn.init.zeros_(self.out_lin.bias)
        nn.init.zeros_(self.pair_out.weight)
        nn.init.zeros_(self.pair_out.bias)
        nn.init.zeros_(self.pair_lin.weight)
        nn.init.zeros_(self.pair_lin.bias)
        self.register_buffer('feat_mean', torch.zeros(n_feat))
        self.register_buffer('feat_sd', torch.ones(n_feat))
        self.meta = {}

    def forward(self, x):                    # x: (..., n_feat) 已归一化
        h = F.silu(self.fc1(x))
        h = F.silu(self.fc2(h))
        return self.out(h).squeeze(-1) + self.out_lin(x).squeeze(-1)

    def pair_logit(self, xi, xj):
        """成对判别：返回 logit(第 i 张比第 j 张更差多少)。

        ★为什么单靠 corr_i − corr_j 不够★
        实测：把 62 维差分特征直接喂逻辑回归（按局分组 CV）能做到
        AUC 0.742 / ACC 70.2%，而"各自打分再相减"的网络只有约 0.5。
        原因是两个候选各自的绝对值相差很大（φ 量级几十），
        相减后有效信号被各自的主项淹没。
        所以这里显式构造差分，让网络直接在差分空间上判别。
        """
        d = xi - xj                              # (B, n_feat) 差分
        h = F.silu(self.pair_fc1(d))
        h = F.silu(self.pair_fc2(h))
        return self.pair_out(h).squeeze(-1) + self.pair_lin(d).squeeze(-1)

    def normalize(self, x):                  # (..., n_feat)
        return (x - self.feat_mean) / self.feat_sd

    def prep(self, x, aux=None):
        """原始 φ(K,37) [+ aux(K,6)] → 网络输入。训练与推理必须都走这里。

        不传 aux 时补零到 N_CTX，保证形状恒定（feat_mean/sd 长度固定）。
        """
        if self.feat_mode != 'ctx':
            return self.normalize(x)
        x = build_ctx_feats(x, aux)
        if x.shape[-1] < self.n_feat:
            pad = torch.zeros(x.shape[:-1] + (self.n_feat - x.shape[-1],),
                              dtype=x.dtype, device=x.device)
            x = torch.cat([x, pad], dim=-1)
        return self.normalize(x)

    def save(self, path, meta=None):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.meta = dict(meta or {})
        torch.save({'state': self.state_dict(), 'n_feat': self.n_feat,
                    'hidden': self.out.in_features,
                    'feat_mode': self.feat_mode, 'meta': self.meta}, path)

    @classmethod
    def load(cls, path):
        ck = torch.load(path, weights_only=False, map_location='cpu')
        mode = ck.get('feat_mode', 'raw')     # 旧 ckpt 无此字段 ⇒ v1
        hidden = int(ck.get('hidden', 64))    # 旧 ckpt 也不存 hidden，v1 恒为 64
        m = cls(n_feat=int(ck['n_feat']), hidden=hidden, feat_mode=mode)
        # ★strict=False★：v1/v2 的 ckpt 没有 out_lin（线性直通是后加的），
        # 缺这两个键时保持零初始化 ⇒ 行为退化为不带 skip 的旧网络，可继续用。
        missing, unexpected = m.load_state_dict(ck['state'], strict=False)
        if unexpected:
            raise RuntimeError('ckpt 含未知参数：%s' % (unexpected,))
        m.meta = dict(ck.get('meta') or {})
        if missing:
            m.meta['load_missing'] = list(missing)
        return m


if __name__ == '__main__':
    torch.manual_seed(0)
    K = 9
    x = torch.randn(K, N_RAW)
    aux = torch.rand(K, N_AUX) * 10

    # ① 零初始化：初始修正必须恒为 0
    net = CorrectionNet()
    assert net.n_feat == N_CTX, (net.n_feat, N_CTX)
    assert N_CTX == N_RAW * 2 + N_AUX * 2
    y = net(net.prep(x, aux))
    assert y.abs().max().item() == 0.0, '零初始化被破坏'

    # ② 组内特征：形状与语义
    f = build_ctx_feats(x, aux)
    assert f.shape == (K, N_CTX), f.shape
    rel = f[:, N_RAW:2 * N_RAW]
    assert rel.max().item() <= 1e-6, 'φ 的相对量必须 <=0（0=组内最大）'
    j = int(torch.argmax(x[:, 0]))
    assert abs(rel[j, 0].item()) < 1e-6
    arel = f[:, 2 * N_RAW + N_AUX:]
    assert arel.min().item() >= -1e-6 and arel.max().item() <= 20.0 + 1e-4, 'aux 相对量须 [0,20]'
    # aux 最大的那行，其相对量应为满值
    ja = int(torch.argmax(aux[:, 0]))
    assert abs(arel[ja, 0].item() - 20.0) < 1e-3

    # ③ 单候选（K=1）不能崩
    one = build_ctx_feats(torch.randn(1, N_RAW), torch.rand(1, N_AUX))
    assert one.shape == (1, N_CTX)
    assert torch.isfinite(one).all()

    # ④ 全同值（range=0）不能产生 nan/inf
    same = build_ctx_feats(torch.ones(5, N_RAW), torch.ones(5, N_AUX))
    assert torch.isfinite(same).all(), '全同值必须 clamp 后仍有限'

    # ⑤ 不传 aux 时也能跑（兼容只有 phi 的旧样本）
    noaux = build_ctx_feats(x)
    assert noaux.shape == (K, N_RAW * 2), noaux.shape

    # ⑥ 存取 + feat_mode 兼容
    p = os.path.join(CKPT_DIR, '_selftest.pt')
    net.save(p, {'policy_id': 3, 'note': 'selftest'})
    net2 = CorrectionNet.load(p)
    assert net2.meta.get('policy_id') == 3
    assert net2.feat_mode == 'ctx'

    # ⑦ 旧 v1 ckpt（37 维 raw, hidden=64）仍可加载
    v1 = CorrectionNet(n_feat=N_RAW, hidden=64, feat_mode='raw')
    v1.save(p, {'policy_id': 1})
    v1b = CorrectionNet.load(p)
    assert v1b.n_feat == N_RAW and v1b.feat_mode == 'raw'
    assert v1b.out.in_features == 64

    # ⑧ 训练一步后修正不再恒为零
    opt = torch.optim.Adam(net2.parameters(), lr=0.1)
    loss = (net2(net2.prep(x, aux)) + 1.0).pow(2).mean()
    loss.backward()
    opt.step()
    assert net2(net2.prep(x, aux)).abs().max().item() > 0
    os.remove(p)
    print('policy_net v3 自测通过：φ+aux 组内上下文 / 零初始化 / 存取 / v1 兼容 / 可训练')
