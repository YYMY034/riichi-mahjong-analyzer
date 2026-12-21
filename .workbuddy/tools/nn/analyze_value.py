# -*- coding: utf-8 -*-
"""打点诊断：剩下的 Q 损失，是「打点做小了」还是「放铳放多了」？

★★ 为什么这个问题能被精确回答 ★★
Mortal 的 review 里每个候选有两个字段：
    pt_exp_after               打完这张之后的期望得点（不含这张牌立刻放铳的风险）
    total_houjuu_hai_prob_now  这张牌这一巡的点炮概率
实测恒等式（58667 个候选，逐条验证）：

    q = pt_exp_after + hz × hv        （hv 为负）

所以 Q 损失可以**精确**拆成两条通道：

    ΔQ = q[最优] − q[所选]
       = (pt_after[最优] − pt_after[所选])        ← 打点通道
       + (hz·hv[最优] − hz·hv[所选])              ← 放铳通道

两者相加恒等于 ΔQ，没有残差。于是「该怎么优化」不再靠猜：
哪条通道占比大，就往哪儿使劲。

★★ 三个诊断 ★★
1. 通道分解：引擎 / NN开 各自的剩余损失，多少在打点、多少在放铳
2. 打点通道按「手牌潜力」分桶：是「该做大时做小了」还是「普通牌打错了」
3. 特征级偏差：模型的选牌 vs Mortal 的选牌，在 big_yaku / float_value /
   yaku_impact / ukeire 这些维度上系统性偏高还是偏低
   —— 这一条直接回答「模型是不是在拿打点换速度」

用法：
  python analyze_value.py buffer/ab_off80.npz buffer/ab_on80_ho.npz
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def load(f):
    d = np.load(f, allow_pickle=True)
    return dict(
        feats=d['feats'].astype(np.float64),
        aux=d['aux'].astype(np.float64),
        q=d['q'].astype(np.float64),
        hz=d['hz'].astype(np.float64),
        hv=d['hv'].astype(np.float64),
        ptr=d['ptr'].astype(np.int64),
        best=d['best'].astype(np.int64),
        engine=d['engine'].astype(np.int64),
        seed=d['seed'].astype(np.int64),
        turn=d['turn'].astype(np.int64),
        terms=[str(t) for t in d['terms']],
        aux_keys=[str(t) for t in d['aux_keys']],
    )


def decisions(d):
    """逐决策取出 (最优候选, 引擎候选)，附带两条通道的分量。"""
    q, hz, hv = d['q'], d['hz'], d['hv']
    ptr, best, eng = d['ptr'], d['best'], d['engine']
    # 放铳扣减项（负数，越负越糟）
    dcost = hz * hv
    out = []
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        if e - s < 2:
            continue
        b, p = int(best[i]), int(eng[i])
        if not (s <= b < e) or not (s <= p < e):
            continue
        if not (np.isfinite(dcost[b]) and np.isfinite(dcost[p])):
            continue
        out.append(dict(
            i=i, s=s, e=e, b=b, p=p,
            seed=int(d['seed'][i]), turn=int(d['turn'][i]),
            dq=float(q[b] - q[p]),
            dv=float((q[b] - dcost[b]) - (q[p] - dcost[p])),   # 打点通道
            dd=float(dcost[b] - dcost[p]),                     # 放铳通道
        ))
    return out


def report(name, recs, d):
    dq = np.array([r['dq'] for r in recs])
    dv = np.array([r['dv'] for r in recs])
    dd = np.array([r['dd'] for r in recs])
    print('\n' + '=' * 74)
    print('%s：剩余 Q 损失 %.4f 的通道分解（%d 个决策）' % (name, dq.mean(), len(recs)))
    print('=' * 74)
    print('  打点通道（期望得点差）  %+0.4f  占 %5.1f%%'
          % (dv.mean(), 100 * dv.mean() / max(dq.mean(), 1e-9)))
    print('  放铳通道（点炮成本差）  %+0.4f  占 %5.1f%%'
          % (dd.mean(), 100 * dd.mean() / max(dq.mean(), 1e-9)))
    print('  合计                    %+0.4f  （恒等，无残差）' % (dv + dd).mean())
    print('  校验 |ΔQ−(ΔV+ΔD)| 最大  %.2e' % np.abs(dq - dv - dd).max())
    return dv, dd


def by_potential(recs, d, terms):
    """打点通道按「这手牌值不值得做大」分桶。

    用最优候选（Mortal 选的）的 float_value 当潜力代理：
    它是引擎里唯一直接描述「和了能拿多少点」的项。
    """
    fv = terms.index('float_value') if 'float_value' in terms else None
    if fv is None:
        return
    F = d['feats']
    vals = np.array([F[r['b'], fv] for r in recs])
    dv = np.array([r['dv'] for r in recs])
    dd = np.array([r['dd'] for r in recs])
    turn = np.array([r['turn'] for r in recs])
    qs = np.percentile(vals, [33, 67])
    print('\n' + '=' * 74)
    print('打点通道 × 手牌潜力（float_value 三分位；括号内为决策数）')
    print('=' * 74)
    print('  %-22s %9s %9s %9s' % ('子集', '打点通道', '放铳通道', '合计'))
    buckets = [
        ('低潜力（小牌）', vals <= qs[0]),
        ('中潜力', (vals > qs[0]) & (vals <= qs[1])),
        ('高潜力（该做大）', vals > qs[1]),
        ('巡目 1-6', turn <= 6),
        ('巡目 7-11', (turn >= 7) & (turn <= 11)),
        ('巡目 12+', turn >= 12),
    ]
    for nm, m in buckets:
        if m.sum() < 10:
            continue
        print('  %-22s %+9.4f %+9.4f %+9.4f   (%d)'
              % (nm, dv[m].mean(), dd[m].mean(), (dv + dd)[m].mean(), m.sum()))


def feature_bias(recs, d):
    """模型的选牌 vs Mortal 的选牌，逐特征差。

    正数 = 模型选的这张在**这个特征上更高**。
    「拿打点换速度」会表现为：big_yaku/float_value 负、ukeire 正。
    """
    F = d['feats']
    terms = d['terms']
    print('\n' + '=' * 74)
    print('模型选牌 − Mortal 选牌：逐特征平均差（正=模型选的这张该特征更高）')
    print('=' * 74)
    diff = np.array([F[r['p'], :] - F[r['b'], :] for r in recs])
    # 只挑「和打点 / 和速度 / 和防守」相关的项
    keep = ['big_yaku', 'float_value', 'type_value', 'dora_value', 'yaku_impact',
            'kana', 'ukeire_rate', 'ukeire_abs', 'shanten', 'block_eff',
            'defense', 'read_guard', 'wait_hit', 'compound', 'five_block']
    rows = []
    for nm in keep:
        if nm not in terms:
            continue
        j = terms.index(nm)
        m = diff[:, j]
        sd = m.std(ddof=1) / np.sqrt(len(m))
        rows.append((nm, m.mean(), sd))
    for nm, mu, se in sorted(rows, key=lambda x: -abs(x[1])):
        star = '  ★' if abs(mu) > 2 * se and abs(mu) > 1e-6 else ''
        print('  %-14s %+8.3f  ±%.3f%s' % (nm, mu, se, star))
    print('\n  ★ = 显著（|均值| > 2 倍标准误）')


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    files = argv[1:]
    D = [(os.path.basename(f), load(f)) for f in files]

    base = None
    for nm, d in D:
        recs = decisions(d)
        dv, dd = report(nm, recs, d)
        if base is None:
            base = recs
    # 只对最后一份（NN 开）做细粒度诊断
    nm, d = D[-1]
    recs = decisions(d)
    by_potential(recs, d, d['terms'])
    feature_bias(recs, d)

    # ---------- 结论：优化该往哪走 ----------
    dv = np.array([r['dv'] for r in recs])
    dd = np.array([r['dd'] for r in recs])
    tot = dv.mean() + dd.mean()
    print('\n' + '=' * 74)
    print('结论')
    print('=' * 74)
    print('  打点通道占剩余损失的 %.0f%%，放铳通道占 %.0f%%'
          % (100 * dv.mean() / tot, 100 * dd.mean() / tot))
    if dv.mean() > dd.mean():
        print('  ⇒ 主要矛盾在**打点**：模型选牌的打点期望低于 Mortal。')
        print('     优化方向：手牌价值判断（做大/立直/默听/鸣牌取舍），不是防守。')
    else:
        print('  ⇒ 主要矛盾在**放铳**：模型的选牌点炮成本高于 Mortal。')
        print('     优化方向：危险度，不是打点。')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
