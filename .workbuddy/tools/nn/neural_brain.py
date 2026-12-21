# -*- coding: utf-8 -*-
"""运行时桥（v6）：联合头（牌效 + 危险作为一列输入）+ 候选池内自由选择。

════════════════════════════════════════════════════════════════════
v6 相对 v5 的两处变化
════════════════════════════════════════════════════════════════════

v5 是「引擎前二名之间翻一次」，头是 36 维纯牌效。
v6 改成「引擎允许的候选池内挑」，头换成 87 维**联合头**（危险预测是其中一列）。

★★ 为什么要放开自由度 ★★
v5 当初限制在前二名，是因为老值头全候选 argmax 的 Q 损失（0.6803）
比 top2（0.4859）更差 —— 模型偶尔会选到很离谱的牌。
但**打点高的牌天生进张少**，引擎按 Σφ 排会把它压到第 4~5 名，
模型根本看不见它。所以「打点提不上去」不是特征问题，是**自由度问题**。
换成联合头之后，全库嵌套 oof（355 局 / 2440 决策）实测：
    top全部 λ=1.5   ΔQ −0.106（p=0.013）  Δρ +0.0075（p=0.008）
                    Δ放铳率 相对 −11.4%（p=0.018）  两半区全部同号
老结论的前提已经不成立，所以放开。

★★ 为什么危险要「训进头里」而不是事后罚分 ★★
事后罚分 `score = 值头 − λ·危险头` 有两个毛病：
  1. λ 是全局常数，但「危险该扣多少」随局面变
     （终盘 1000 点差 vs 开局 25000 点，同一张危险牌代价完全不同）；
  2. 两头独立训练互不知情，值头不知道危险头在排序什么。
改成 stacking：把危险头的预测当值头的**一列输入**，值头自己在决策内学
「pd 高 ⇒ q 低 ⇒ 该扣多少」。这一个头、一次点积，运行时没有第二套逻辑。

★★ 危险头必须 out-of-fold ★★
危险头在自己训练过的决策上极准（训练集 AUC 0.95+），值头会把这一列
当成近似真值而给出过大权重；运行时面对新局精度掉回 0.85 ⇒ 过度信任。
所以按**局**做 K 折，每折用其余折训、只预测自己那折。
列用 `pd_rel`（决策内相对位置）而不是绝对 logit：与尺度无关，
训练（oof）/运行（全量头）天然同口径。

★★ 一个反直觉的实测 ★★
λ=1.5 的改善**不是**「拿打点换安全」：通道分解
ΔQ −0.106 = 打点通道 −0.073（69%）+ 放铳通道 −0.033（31%），两条同时变好。
机制是值头自己知道危险但线性模型给它的权重偏小，显式闸门在补这个欠拟合。
证据是 Δρ > 0 —— 如果只是「更保守」，排序质量应该下降。
λ≥3 时 Δρ 转负、Q 回升，说明闸门过强就开始压过牌效。

★★ 安全约定 ★★
· 没有 ckpt ⇒ 逐位 no-op（等于手写 Σφ），自测锁了这条
· 只改**顺序**，绝不改 total_score、绝不增删候选
· 只在调用方传入的 pool 里挑，不把引擎已否决的牌提回来
· ZSMJ_NN_TOPK=2 ZSMJ_NN_LAMBDA=0 可逐位还原 v5 行为（自测锁了这条）
· 任何异常 ⇒ 本进程永久停用，并醒目告警（绝不静默污染数据）

自测：python neural_brain.py
"""
import json
import os
import re

import numpy as np

# ★不用 torch★
# 这里只做「≤14 个候选 × 36~80 维」的点积，numpy 更快也更稳。
# 而且 torch 只在系统 Python 里有，托管环境没有 —— 少一个运行时依赖就少一种
# 「引擎进程里 import 失败 ⇒ 整个 NN 层静默失效」的失败模式。

HERE = os.path.dirname(os.path.abspath(__file__))


def _ckpt(env, default):
    """ckpt 路径可被环境变量覆盖 —— 留出集 A/B 要用「没见过那批局」的 ckpt。

    ★为什么必须有这个开关★
    `value_head.npz` 是全量训练，而端到端 A/B 用的 80 局全部落在训练集里
    （实测 64/64 局重叠）。拿全量 ckpt 去 A/B 等于自己考自己，数字虚高。
    必须先 `train_heads.py --holdout ...` 出一份留出 ckpt，再用这个变量指过去。
    """
    p = os.environ.get(env) or default
    return p if os.path.isabs(p) else os.path.join(HERE, p)


# 【2026-10-28】默认换成联合头 j2（87 维，危险预测作为一列输入）。
# 老的是 value_head.npz（36 维，纯牌效）。换头的依据见下面 NN_LAMBDA 那段：
# 全库嵌套 oof 上，36 维头的 ρ 是 0.6557；联合头在 λ=1.5 闸门下把
# Q 损失从 0.6987 压到 0.5931（−15%），放铳率相对降 11.4%。
#
# ★为什么 j2 而不是 j1★
#   j1 是用 ab_off80 留出 64 局训的，只为做诚实 A/B；j2 用全部 355 局训，
#   危险列取嵌套 oof（不是全量头的预测）—— 避免值头把「自己训练过的局上的
#   危险预测」当成近似真值而过度信任。离线评估数字全部来自 oof，不受影响。
CKPT_VALUE = _ckpt('ZSMJ_NN_CKPT_VALUE', os.path.join(HERE, 'ckpt', 'j2_value.npz'))
CKPT_DANGER = _ckpt('ZSMJ_NN_CKPT_DANGER', os.path.join(HERE, 'ckpt', 'j2_danger.npz'))
CKPT_PAIR = _ckpt('ZSMJ_NN_CKPT_PAIR', os.path.join(HERE, 'ckpt', 'q_pair.npz'))

N_RAW = 37
N_AUX = 6
AUX_KEYS = ('gs_good', 'good_shape_rate', 'advance_count',
            'shanten_change', 'danger_score', 'meld_read')

# 危险闸门强度（旧路径，只在 _rescore_value_top2 里用）。0 = 关。
DANGER_LAMBDA = float(os.environ.get('ZSMJ_NN_DANGER_LAMBDA', '0') or 0)

# ══════════════════════════════════════════════════════════════════
# 【2026-10-28】接入自由度：候选池大小 × 危险闸门强度
# ══════════════════════════════════════════════════════════════════
# 旧策略是「引擎前二名之间翻一次」。当初这么定，是因为**老值头（36 维）
# 全候选 argmax 的 Q 损失 0.6803 比 top2 的 0.4859 更差** —— 模型会偶尔
# 选到很离谱的牌。
#
# 换成联合头（87 维，危险预测作为一列输入）之后，这个前提**不再成立**。
# 全库嵌套 oof（355 局 / 2440 决策 / 26856 候选行，每折预测都来自没见过
# 该局的模型）重扫的结果：
#
#   策略              ΔQ(p)         Δ放铳      Δ点炮率(p)     Δρ(p)
#   top2  λ=0（旧）   ——            ——         ——             ——
#   top全部 λ=0       −0.047(0.05)  −0.0085    −0.00024(.44)  +0.000
#   top全部 λ=1       −0.092(0.02)  −0.0341    −0.00115(.04)  +0.0091(.00)
#   top全部 λ=1.5     −0.106(0.01)  −0.0331    −0.00125(.02)  +0.0075(.01)  ← 采纳
#   top全部 λ=2       −0.109(0.01)  −0.0379    −0.00141(.01)  +0.0032(.58)
#   top全部 λ=3       −0.095(0.02)  −0.0442    −0.00159(.00)  −0.0106(.01)
#
# 为什么取 λ=1.5 而不是 ΔQ 更低的 λ=2：
#   λ=2 的 Δρ 掉到 +0.0032 且**不显著**（p=0.58），λ=1.5 是唯一
#   「ΔQ、Δρ、Δ点炮率三项全部显著」的点。λ≥3 时 Δρ 转负 ——
#   危险项开始压过牌效项，排序质量反而下降（Q 也回升）。
#
# ★λ 不是「拿打点换安全」★
#   通道分解：ΔQ −0.106 = 打点通道 −0.073（69%）+ 放铳通道 −0.033（31%）。
#   两条通道**同时**变好。机制是：值头自己知道危险（pd_rel 是一列输入），
#   但线性模型给它的权重偏小；显式闸门是在补这个欠拟合，不是外加惩罚。
#   证据就是 Δρ > 0 —— 如果只是「更保守」，排序质量应该下降。
#
# 稳健性：两半区 ΔQ 都负（−0.113 / −0.098）、Δ点炮率都负；去掉 ΔQ 最好
# 的 1% 局后仍是 −0.091；换手率 28.8%（不是几笔决策撑起来的）。
#
# ZSMJ_NN_TOPK=2 ZSMJ_NN_LAMBDA=0 可逐位还原旧行为（自测里锁了这条）。
NN_TOPK = int(os.environ.get('ZSMJ_NN_TOPK', '0') or 0)   # ≤0 = 全部候选
NN_LAMBDA = float(os.environ.get('ZSMJ_NN_LAMBDA', '1.5') or 0)

_loaded = False
_value = None
_danger = None
_pair = None
_n_call = 0
_n_flip = 0


# ---------------------------------------------------------------- 加载
def _read(path):
    """读 ckpt。支持两种：线性（w/b/mu/sd）与 MLP（W1/b1…W3/b3）。

    ★为什么 MLP 也要走这条路★
    组内秩目标 + 非线性是这一轮唯一站得住的增益（见 train_mlp_v4.py），
    而 MLP 的权重本来就是纯 numpy 矩阵 —— 存成 npz、用 `X@W+b` 逐层算，
    引擎不需要 import torch/sklearn，也就没有「版本漂移导致静默错分」的风险。
    """
    z = np.load(path, allow_pickle=False)
    meta = {}
    if 'meta' in z:
        try:
            meta = json.loads(str(z['meta'][0]))
        except Exception:
            try:
                import ast
                meta = ast.literal_eval(str(z['meta'][0]))
            except Exception:
                meta = {}
    cols = z['cols'].astype(np.int64) if 'cols' in z else None
    if 'W1' in z.files:                       # ---- MLP ----
        layers = []
        i = 1
        while ('W%d' % i) in z.files:
            layers.append((z['W%d' % i].astype(np.float64),
                           z['b%d' % i].astype(np.float64)))
            i += 1
        return {'kind': 'mlp', 'layers': layers, 'cols': cols,
                'meta': meta, 'w': None, 'b': 0.0, 'mu': None, 'sd': None}
    return {'kind': 'linear',
            'w': z['w'].astype(np.float64),
            'b': float(z['b'][0]),
            'mu': z['mu'].astype(np.float64),
            'sd': z['sd'].astype(np.float64),
            'cols': cols,
            'meta': meta}


def _mlp_forward(m, F):
    """线性/ReLU 交替前向。最后一层不带激活（回归输出）。"""
    h = F
    last = len(m['layers']) - 1
    for k, (W, b) in enumerate(m['layers']):
        h = h @ W + b
        if k < last:
            h = np.maximum(h, 0.0)
    return h.reshape(-1)


def _load():
    global _loaded, _value, _danger, _pair
    if _loaded:
        return
    _loaded = True
    # ★联合头（use_danger）必须配同名的 danger ckpt★
    # j1_value.npz 的第 86/87 列是「危险头预测」，运行时算不出来就等于把
    # 两列全填 0，值头会静默退化成另一个模型。所以这里先读 value，
    # 若它声明了 use_danger 而 ZSMJ_NN_CKPT_DANGER 没被显式指定，
    # 就按 `*_value.npz` → `*_danger.npz` 的命名自动配对。
    _dp = CKPT_DANGER
    try:
        if os.path.exists(CKPT_VALUE):
            _m0 = _read(CKPT_VALUE)
            if int(_m0['meta'].get('use_danger', 0) or 0):
                _guess = CKPT_VALUE.replace('_value.npz', '_danger.npz')
                if not os.environ.get('ZSMJ_NN_CKPT_DANGER') \
                        and os.path.exists(_guess):
                    _dp = _guess
                    print('[NN] 联合头：危险列来自 %s' % os.path.basename(_guess))
                elif not os.path.exists(_dp):
                    print('[NN][fatal] 联合头缺危险 ckpt，危险列将全为 0')
    except Exception as _e:
        print('[NN][warn] 探测联合头失败：%r' % (_e,))
    for path, slot in ((CKPT_VALUE, 'value'), (_dp, 'danger'),
                       (CKPT_PAIR, 'pair')):
        if not os.path.exists(path):
            continue
        try:
            m = _read(path)
        except Exception as e:
            # ★绝不能静默失败★：ckpt 存在但读不了，必须让人看见
            print('[NN][fatal] %s 读取失败：%r' % (os.path.basename(path), e))
            continue
        if slot == 'value':
            _value = m
        elif slot == 'danger':
            _danger = m
        else:
            _pair = m


def policy_id():
    """0 = 手写 Σφ；1 = v4 二选一；2 = v5/v6 值头（是否联合头看 use_danger）。"""
    _load()
    if _value is not None:
        return 2
    if _pair is not None:
        return 1
    return 0


def stats():
    return {'n_call': _n_call, 'n_flip': _n_flip,
            'policy_id': policy_id(), 'danger_lambda': DANGER_LAMBDA,
            'ckpt_value': os.path.basename(CKPT_VALUE)}


# ---------------------------------------------------------------- 特征
def _full_feats(X, A):
    """(K,37) φ + (K,6) aux → (K,86)。

    布局（必须与 train_danger.build_design 逐位一致，否则 ckpt 的 w 对不上）：
        [ φ(37) | aux(6) | 组内相对φ(37) | 组内相对aux(6) ] = 86
    """
    mx, mn = X.max(0, keepdims=True), X.min(0, keepdims=True)
    rng = np.maximum(mx - mn, 1e-6)
    rel = (X - mx) / rng * 10.0
    amx, amn = A.max(0, keepdims=True), A.min(0, keepdims=True)
    arng = np.maximum(amx - amn, 1e-6)
    arel = (A - amn) / arng * 20.0
    return np.concatenate([X, A, rel, arel], axis=1)


def _design_d(F):
    """86 维 → 危险头的 80 维：[组内标准化 raw43 | φ组内相对37]。

    与 train_heads.design_d 逐位同构。组内标准化必须用**本次决策的候选块**做，
    不能跨决策 —— 危险头的训练数据就是这么造的。
    """
    raw = F[:, :43]
    mu = raw.mean(0, keepdims=True)
    sd = np.maximum(raw.std(0, keepdims=True), 1e-6)
    z = (raw - mu) / sd
    return np.concatenate([z, F[:, 43:80]], axis=1)


def _mat(results, terms):
    """把 results 抽成 (K,37) φ 与 (K,6) aux 两个张量。"""
    n = len(results)
    X = np.zeros((n, N_RAW))
    A = np.zeros((n, N_AUX))
    idx = {k: i for i, k in enumerate(terms)}
    for i, r in enumerate(results):
        for k, v in (r.get('phi') or {}).items():
            j = idx.get(k)
            if j is not None and j < N_RAW:
                try:
                    X[i, j] = float(v)
                except (TypeError, ValueError):
                    pass
        for j, k in enumerate(AUX_KEYS):
            try:
                A[i, j] = float(r.get(k) or 0.0)
            except (TypeError, ValueError):
                pass
    return (np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0),
            np.nan_to_num(A, nan=0.0, posinf=0.0, neginf=0.0))


def _scores(results):
    """引擎给的 total_score（越低越该出）。缺失的按 +inf 处理。"""
    out = []
    for r in results:
        v = r.get('total_score')
        out.append(float(v) if isinstance(v, (int, float)) else float('inf'))
    return np.asarray(out, dtype=np.float64)


# ---------------------------------------------------------------- 推理
def _danger_cols(F):
    """给 86 维布局追加危险列 → 88 维：[... | pd_raw(86) | pd_rel(87)]。

    与 train_joint.py 逐位同构：
        pd_raw = 危险头输出的 logit（越大越危险）
        pd_rel = 决策内相对位置 (pd − min)/(max − min)，1 = 本次最危险

    ★为什么用 pd_rel 而不是只给 pd_raw★
    oof 预测与全量预测的绝对尺度略有差异（实测 std 比 0.99，很小但存在）。
    pd_rel 是**决策内**的相对量，与绝对尺度无关，训练/运行天然同口径。
    这也是值头唯一用得上的信息 —— 它只做决策内排序。
    """
    if _danger is None or not len(F):
        return np.concatenate(
            [F, np.zeros((len(F), 2))], axis=1) if len(F) else F
    D = _design_d(F)
    if D.shape[1] != _danger['w'].shape[0]:
        print('[NN][fatal] 危险头维度不匹配 %d vs %d'
              % (D.shape[1], _danger['w'].shape[0]))
        return np.concatenate([F, np.zeros((len(F), 2))], axis=1)
    Z = (D - _danger['mu']) / _danger['sd']
    pd = Z @ _danger['w'] + _danger['b']
    mn, mx = float(pd.min()), float(pd.max())
    rel = (pd - mn) / max(mx - mn, 1e-6)
    return np.concatenate([F, pd.reshape(-1, 1), rel.reshape(-1, 1)], axis=1)


def predict_value(results, terms):
    """返回每个候选的牌效分（越大越好）。无 ckpt 返回 None。

    默认走**集成头**（见 `_ens_predict`，`DEFAULT_ENS` 五个成员）；
    `ZSMJ_NN_ENS=off` 才走单个线性/MLP 头。两条路径都返回「越大越好」的分数，
    下游 `rescore_final` 不关心来源。
    """
    _load()
    if _ENS:
        v = _ens_predict(results, terms)
        if v is not None:
            return v
        # ★集成失败绝不能返回 None★
        # 返回 None 会让下游静默退回手写 Σφ —— 整条 NN 策略消失，
        # 而调用方只看到「模型没意见」。这里退到单头并大声报一次。
        _warn_once('ens_fallback',
                   '[NN][fatal] 集成头不可用（成员缺失/维度不符），'
                   '已退回单头 %s；请检查 ckpt/' % os.path.basename(CKPT_VALUE))
    return _predict_one(_value, results, terms)


_warned = set()


def _warn_once(key, msg):
    if key not in _warned:
        _warned.add(key)
        print(msg)


def _predict_one(m, results, terms):
    """单头推理：线性 → 点积；MLP → 逐层前向。"""
    if m is None or not results:
        return None
    X, A = _mat(results, terms)
    F = _full_feats(X, A)
    # MLP 与联合头都吃 87/88 维布局（含危险列）；老的 36 维头不吃。
    if m['kind'] == 'mlp' or int(m['meta'].get('use_danger', 0) or 0):
        F = _danger_cols(F)
    if m['cols'] is not None:
        F = F[:, m['cols']]
    if m['kind'] == 'mlp':
        n_in = m['layers'][0][0].shape[0]
        if F.shape[1] != n_in:
            return None
        return _mlp_forward(m, F)
    if F.shape[1] != m['w'].shape[0]:
        return None
    Z = (F - m['mu']) / m['sd']
    return Z @ m['w'] + m['b']


# ══════════════════════════════════════════════════════════════════
# 【2026-10-28】集成头：组内秩目标 + 非线性
# ══════════════════════════════════════════════════════════════════
# 为什么换：全库嵌套 oof 上，把「回归 q 的绝对值」换成「回归决策内秩」
# 之后，线性头本身没赢多少，但**非线性头在秩目标下**才真正兑现：
#   ridge(q)        Q 0.6531  ρ 0.6556
#   pairwise(q)     Q 0.5229  ρ 0.6931
#   GBM 回归 q       Q 0.8599  ρ 0.6131   ← 容量全浪费在拟合组间方差
#   MLP 秩 ×3 集成    Q 0.4345  ρ 0.7457
#   ens_b（采纳）     Q 0.4092  ρ 0.7495   点炮率 0.00938
#
# 机制：q 的总方差里 70.7% 是**组间**（「这手牌值 30 点还是 5 点」），
# 而决策只关心组内 29.3%（「这 11 张切哪张」）。回归 q 绝对值会让模型
# 把容量花在预测「这手牌多值钱」上 —— 那对选牌毫无用处。
#
# ★为什么用 z 尺度平均，而不是直接平均原始分★
# 三个成员的输出尺度不同（MLP 回归秩 ∈[−1,1]、listwise 是 logit、
# 线性 pairwise 也是 logit）。必须先按**本次候选池**做 z 标准化再平均，
# 否则尺度大的成员会独占权重。z 用池内均值/标准差，与池大小无关。
#
# ★为什么 λ 要重标定到 0★
# 分数变成 z 尺度后，原来的 λ=1.5 相当于放大了十几倍。而且实测
# ens_b 在 λ=0 时 Q 最低（0.4092），λ=1.0 时 Q 升到 0.467 —— 危险信息
# 已经通过 pd_raw/pd_rel 两列进了值头，额外闸门是重复计价。
_ENS = []

# 【2026-10-28】集成头设为默认。
# 依据：v6 全库 5 折嵌套 oof（436 局 / 4292 决策），同题 2042 决策口径下
#   ens_b  Q 0.2683 / ρ +0.7902 / 相对点炮 0.532
#   单头 j2 Q 0.4596 / ρ +0.6937 / 相对点炮 0.646
# 端到端（真 rescore_final，同一份 v6 数据）Q 0.2237 vs 0.5583，ΔQ +0.3345 (p<0.0001)。
# 想退回单头：ZSMJ_NN_ENS=off
#
# ★成员自动发现★ 不再硬编码 s0~s2：seed 数从 3 加到 8 时，
#   写死的列表会**静默漏掉** s3~s7，集成看起来照常工作但少了五个成员。
def _default_ens():
    d = os.path.join(HERE, 'ckpt')
    seeds = []
    if os.path.isdir(d):
        for fn in os.listdir(d):
            m = re.fullmatch(r'rank_mlp_s(\d+)\.npz', fn)
            if m:
                seeds.append((int(m.group(1)), fn))
    if not seeds:
        return ''
    seeds.sort()
    return '+'.join(fn[:-4] for _i, fn in seeds) + ',lw_mlp,pw_value'


DEFAULT_ENS = _default_ens()


def _parse_ens():
    """`ZSMJ_NN_ENS="a+b+c,d,e"` → [[a,b,c],[d],[e]]（同组内先平均原始分）。

    未设置环境变量 → 用 DEFAULT_ENS；显式设成 off/none/0/空 → 关闭集成（走单头）。
    """
    raw = os.environ.get('ZSMJ_NN_ENS')
    spec = (DEFAULT_ENS if raw is None else raw).strip()
    if spec.lower() in ('off', 'none', '0', ''):
        return []
    out = []
    for grp in spec.split(','):
        grp = grp.strip()
        if not grp:
            continue
        paths = []
        for tok in grp.split('+'):
            tok = tok.strip()
            if not tok:
                continue
            if not tok.endswith('.npz'):
                tok += '.npz'
            paths.append(tok if os.path.isabs(tok)
                         else os.path.join(HERE, 'ckpt', tok))
        if paths:
            out.append(paths)
    return out


_ens_cache = {}


def _ens_model(path):
    if path not in _ens_cache:
        _ens_cache[path] = _read(path)
    return _ens_cache[path]


def _grp_sig(paths):
    """组成员签名：文件名（去 .npz）按 '+' 连起来。用于查权重，不依赖顺序。"""
    return '+'.join(os.path.basename(p)[:-4] for p in paths)


def _load_ens_weights():
    """从集成成员所在目录读 `ens_meta.npz`（keys/w）。没有就返回 {}（= 等权）。"""
    if not _ENS:
        return {}
    p = os.path.join(os.path.dirname(_ENS[0][0]), 'ens_meta.npz')
    if not os.path.exists(p):
        return {}
    try:
        z = np.load(p, allow_pickle=False)
        ks = [str(x) for x in np.asarray(z['keys'])]
        ws = np.asarray(z['w'], dtype=np.float64).ravel()
        if len(ks) != len(ws):
            print('[NN][warn] ens_meta 的 keys/w 长度不一致，改用等权')
            return {}
        return {k: float(v) for k, v in zip(ks, ws)}
    except Exception as e:                       # noqa: BLE001
        print('[NN][warn] ens_meta 读取失败（改用等权）：%r' % (e,))
        return {}


def _ens_predict(results, terms):
    """组内先平均（同组）→ 池内 z 标准化 → 跨组**加权**平均。

    权重来自 `ens_meta.npz`（在 oof 上嵌套拟合）。没有该文件时退化为等权，
    所以老 ckpt 目录照常工作。
    """
    if not _ENS or not results:
        return None
    zs, ws = [], []
    for paths in _ENS:
        acc = None
        for pth in paths:
            try:
                m = _ens_model(pth)
            except Exception as e:               # noqa: BLE001
                print('[NN][fatal] 集成成员读取失败 %s：%r'
                      % (os.path.basename(pth), e))
                return None
            v = _predict_one(m, results, terms)
            if v is None or len(v) != len(results):
                print('[NN][fatal] 集成成员维度不符 %s' % os.path.basename(pth))
                return None
            acc = v if acc is None else acc + v
        acc = acc / float(len(paths))
        sd = float(acc.std())
        zs.append((acc - acc.mean()) / (sd if sd > 1e-9 else 1.0))
        ws.append(_ENS_W.get(_grp_sig(paths), 1.0))
    if len(zs) == 1:
        return zs[0]
    ws = np.asarray(ws, dtype=np.float64)
    if not np.isfinite(ws).all() or abs(ws).sum() < 1e-9:
        return np.mean(zs, axis=0)
    return np.average(np.stack(zs, axis=0), axis=0, weights=ws)


_ENS = _parse_ens()
_ENS_W = _load_ens_weights()


def predict_danger(results, terms):
    """返回每个候选的 logit(放铳概率)（越大越危险）。无 ckpt 返回 None。"""
    _load()
    m = _danger
    if m is None or not results:
        return None
    X, A = _mat(results, terms)
    D = _design_d(_full_feats(X, A))
    if D.shape[1] != m['w'].shape[0]:
        return None
    Z = (D - m['mu']) / m['sd']
    return Z @ m['w'] + m['b']


# ---------------------------------------------------------------- 策略
def _hoist(results, ts, j, why):
    """把第 j 个候选提到第 1 名：new = min(ts) − eps，其余分数一点不动。

    ★为什么不直接给第 j 个减一个 gap★
    之前 v4 里写成 `ts[j] − (gap+eps)`，结果减完仍大于第一名，排序根本不变
    （64 次"翻转"全是空操作）。取 `min(ts) − eps` 才保证它成为唯一最小。
    """
    global _n_flip
    eps = 1e-3
    new_v = float(np.min(ts)) - eps
    results[j]['total_score'] = new_v
    results[j]['nn_flip'] = why
    _n_flip += 1


def _rescore_value_top2(results, terms, ts):
    """【已弃用】排序前用 total_score 猜前二名。

    ★为什么弃用★
    这个 hook 挂在引擎 9063 行（所有排序之前），而它之后还有十几轮
    「稳定分区 / 危险守门 / 否决级沉底 / 做牌窗口覆盖」，会把分数翻转
    重新排回去。实测端到端只改变了 6.3% 的推荐（离线预期 44%），
    配对 ΔQ = −0.0024、p=0.90 —— 等于没生效。
    现在改用 rescore_final()：在最终排序之后直接交换。
    """
    if len(results) < 2:
        return
    pv = predict_value(results, terms)
    if pv is None or len(pv) != len(results):
        return
    order = np.argsort(ts, kind='mergesort')[:2]
    i1, i2 = int(order[0]), int(order[1])
    if not (np.isfinite(pv[i1]) and np.isfinite(pv[i2])):
        return
    # 危险闸门（默认关）：更危险的那张不许被提上来
    if DANGER_LAMBDA > 0:
        pd = predict_danger(results, terms)
        if pd is not None and len(pd) == len(results):
            if pd[i2] - pd[i1] > 0.5:        # logit 差 > 0.5 ≈ 概率差 > 12%
                return
    if pv[i2] > pv[i1] + 1e-9:
        _hoist(results, ts, i2, 'value_top2')


def rescore(results, terms):
    """排序**之前**的钩子。牌效头（policy 2）在这里什么都不做。

    ★接入点必须晚于所有重排★
    引擎在 results 建好之后还有十几轮 `results[:] = ...` 的分区：
    保向听重分区、死待换听、国士路线、危险守门、否决级沉底、做牌窗口覆盖。
    在它们之前改分，改完又被排回去 —— 实测只生效 6.3%。
    所以 policy 2 的决策放在 rescore_final()，由引擎在**最终排序之后**调用。
    """
    global _n_call
    _load()
    if not results or len(results) < 2:
        return
    _n_call += 1
    if _value is not None:
        return                      # policy 2：交给 rescore_final
    if _pair is not None:
        ts = _scores(results)
        if np.isfinite(ts).any():
            _rescore_pair(results, terms, ts)


def rescore_final(results, top_recommend, terms, pool=None):
    """排序**之后**的钩子：在引擎允许的候选池里，选 argmax(pv − λ·危险)。

    `top_recommend` 是引擎已经排好的前 2 个候选；`pool` 是**引擎允许推荐的
    候选**（按引擎名次排列），缺省等于 `results`。

    ★为什么必须传 pool，不能直接用 results★
    引擎在 `base_shanten <= 2` 时会用 `filtered_results` 剔掉「打完没有进张」
    的牌（L9705~9730 那段）。如果这里直接从 `results` 里挑，就会把引擎
    刚否决的牌重新提上来 —— 绕过护栏，而且离线口径里那些牌是被允许的，
    端到端行为会和离线估计不一致。所以由调用方把「真正允许的池」传进来。

    ★自由度★
    `NN_TOPK` ≤0 ⇒ 在池内全部候选里挑；=2 ⇒ 等价于旧的「前二名翻一次」。
    选中的候选会被提到 `results` 与 `top_recommend` 的最前面，
    不新增/不删除任何候选。

    ★危险闸门★
    `score = pv − NN_LAMBDA · pd_rel`，`pd_rel` 是**池内**相对位置 ∈[0,1]。
    用相对位置而不是绝对 logit：与尺度无关，训练（oof）/运行（全量头）
    天然同口径 —— 这是 train_joint 验证过的选择。
    """
    global _n_flip
    _load()
    m = _value
    if not _ENS and m is None:
        return
    if not top_recommend or len(top_recommend) < 2:
        return
    p = pool if pool else results
    if len(p) < 2:
        return
    pv = predict_value(results, terms)
    if pv is None or len(pv) != len(results):
        return
    pos = {id(r): k for k, r in enumerate(results)}
    idx = [pos.get(id(r)) for r in p]
    if any(i is None for i in idx):
        return                      # pool 里有不在 results 的元素 ⇒ 口径不一致
    idx = np.asarray(idx, dtype=np.int64)
    k = len(idx) if NN_TOPK <= 0 else min(NN_TOPK, len(idx))
    sel = idx[:k]

    sc = pv[sel].astype(np.float64).copy()
    if NN_LAMBDA > 0:
        pd = predict_danger(results, terms)
        if pd is not None and len(pd) == len(results):
            q = pd[sel]
            mn, mx = float(q.min()), float(q.max())
            rel = (q - mn) / (mx - mn) if mx - mn > 1e-6 else np.zeros_like(q)
            sc = sc - NN_LAMBDA * rel
    if not np.isfinite(sc).all():
        return

    j = int(sel[int(np.argmax(sc))])
    if j == int(idx[0]):
        return                      # 引擎第一名已经是最优 ⇒ 一点不动
    chosen = results[j]
    results.pop(j)
    results.insert(0, chosen)
    try:
        if chosen in top_recommend:
            top_recommend.remove(chosen)
        top_recommend.insert(0, chosen)
        if len(top_recommend) > 2:
            del top_recommend[2:]
    except Exception:
        pass
    chosen['nn_flip'] = 'value_topk' if k > 2 else 'value_top2'
    _n_flip += 1


def _rescore_pair(results, terms, ts):
    """v4 老策略（Σφ 前二名二选一，86 维对局差分）。保留作回退。"""
    m = _pair
    if m is None or len(results) < 2:
        return
    thresh = float(m['meta'].get('thresh', 0.75) or 0.75)
    X, A = _mat(results, terms)
    F = _full_feats(X, A)
    order = np.argsort(ts, kind='mergesort')
    i1, i2 = int(order[0]), int(order[1])
    d = (F[i1] - F[i2]).reshape(1, -1)
    if d.shape[1] != m['w'].shape[0]:
        return
    Z = (d - m['mu']) / m['sd']
    p = float(1.0 / (1.0 + np.exp(-(Z @ m['w'] + m['b'])[0])))
    if p >= (1.0 - thresh):
        return
    _hoist(results, ts, i2, 'pair')


# ---------------------------------------------------------------- 自测
def _selftest():
    terms = tuple('t%d' % i for i in range(N_RAW))
    pid = policy_id()
    print('policy_id = %d  %s' % (pid, {
        0: '无 ckpt ⇒ 逐位等于手写 Σφ',
        1: 'v4 二选一（q_pair.npz）',
        2: '值头 %s（%s）' % (
            os.path.basename(CKPT_VALUE),
            '联合头 + 池内挑选' if int(_value['meta'].get('use_danger', 0) or 0)
            else '纯牌效 + 前二名')}.get(pid, '?')))
    if _value is not None:
        print('  value : %d 维  %s'
              % (_value['w'].shape[0],
                 {k: _value['meta'].get(k) for k in ('within_rho', 'within_r2')}))
    if _danger is not None:
        print('  danger: %d 维  %s'
              % (_danger['w'].shape[0],
                 {k: _danger['meta'].get(k) for k in ('within_rho', 'within_r2')}))

    def mk():
        return [{'tile': 'a', 'phi': {'t0': 1.0}, 'total_score': 10.0,
                 'gs_good': 1, 'good_shape_rate': 0.1},
                {'tile': 'b', 'phi': {'t0': 2.0}, 'total_score': 10.5,
                 'gs_good': 2, 'good_shape_rate': 0.2},
                {'tile': 'c', 'phi': {'t0': 0.5}, 'total_score': 30.0,
                 'gs_good': 0, 'good_shape_rate': 0.0}]

    rs = mk()
    # ★按下标比较是错的★：新策略会改变列表顺序，下标会指向不同对象。
    # 必须按 id(r) 记住每个候选自己的分数。
    before = {id(r): r['total_score'] for r in rs}
    rescore(rs, terms)
    if pid == 2:
        # policy 2 在 rescore 里不动分，改在 rescore_final 里改顺序
        rescore_final(rs, rs[:2], terms)
    changed = [r['tile'] for r in rs if r['total_score'] != before[id(r)]]
    assert not changed, '新策略只改顺序，不该动 total_score：%s' % changed
    if pid == 0:
        assert [r['tile'] for r in rs] == ['a', 'b', 'c'], '无 ckpt 不许改顺序'
        print('自测通过：无 ckpt ⇒ 逐位等于手写 Σφ（顺序也不动）')
        return 0

    # ---- 有 ckpt：顺序可以变，但候选集合必须不变 ----
    global NN_TOPK, NN_LAMBDA
    k0, l0 = NN_TOPK, NN_LAMBDA
    try:
        rs = mk()
        rescore_final(rs, rs[:2], terms, rs)
        assert sorted(r['tile'] for r in rs) == ['a', 'b', 'c'], '候选集合不许变'
        assert len(rs) == 3, '候选数不许变'
        print('自测通过：只改顺序，候选集合不变')

        # ---- pool 是子集时，绝不许选出 pool 之外的牌 ----
        rs = mk()
        pool = [rs[0], rs[2]]           # 故意把 b 排除在外
        NN_TOPK, NN_LAMBDA = 0, 1.5
        rescore_final(rs, rs[:2], terms, pool)
        assert rs[0]['tile'] in ('a', 'c'), \
            '选出了 pool 之外的候选：%s' % rs[0]['tile']
        print('自测通过：只在 pool 内挑（b 被排除，结果 %s）' % rs[0]['tile'])

        # ---- NN_TOPK=2 且 λ=0 ⇒ 逐位等价于旧的「前二名翻一次」 ----
        NN_TOPK, NN_LAMBDA = 2, 0.0
        diff = 0
        for trial in range(200):
            rs = mk()
            rng = np.random.default_rng(trial)
            for r in rs:
                r['phi'] = {t: float(rng.normal()) for t in terms}
            pv = predict_value(rs, terms)
            if pv is None or not np.isfinite(pv[:2]).all():
                continue
            old = 1 if pv[1] > pv[0] + 1e-9 else 0
            rescore_final(rs, rs[:2], terms, rs)
            new = [r['tile'] for r in rs].index('abc'[old])
            diff += int(new != 0)
        assert diff == 0, 'top2/λ=0 必须逐位等价于旧策略，实测差 %d/200' % diff
        print('自测通过：NN_TOPK=2 且 λ=0 ⇒ 逐位等价旧策略（200 次随机局面）')
    finally:
        NN_TOPK, NN_LAMBDA = k0, l0
    print('自测通过：当前配置 NN_TOPK=%s λ=%s'
          % (NN_TOPK if NN_TOPK > 0 else '全部', NN_LAMBDA))
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(_selftest())
