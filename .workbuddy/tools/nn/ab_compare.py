# -*- coding: utf-8 -*-
"""端到端 A/B 对照：NN 关 vs NN 开，同一批真实局面配对比较。

★★ 为什么必须配对，不能各跑一批局 ★★
跑对局的口径信噪比是 1600:1（配对差 std 2.86 点/局 vs 单局 4615 点）。
但这里连对局都不用跑：同一份牌谱、同一批决策点，只把引擎的推荐换掉，
Q损失直接读 Mortal 的标签。配对差 std 小两个数量级。

★★ 对齐方式 ★★
按 (seed, turn) 对齐，不靠行序。两次导出如果中途有决策点被跳过
（黑盒失败/无 Q 候选），行序会错位，直接按行号配对会静默错位。

★★ 指标口径 ★★
Q损失     = q[Mortal最优] − q[引擎推荐]     越低越好（q 本身越高越好，best=argmax）
放铳损失   = hz × hv                        （hv 为负 ⇒ 越负越糟，"不变差" = 新值 ≥ 旧值）
改变推荐率 = 引擎推荐不同的决策占比
每局折算   = ΔQ × 6.2                       （项目既有口径）

★★ 为什么用 `engine` 字段而不是第 0 行 ★★
replay_export 的候选块是 `cands[:topk]` **再按「有没有 Mortal 的 Q」过滤**得到的。
引擎 Top1 若没有 Q 就被丢掉，第 0 行换成别人 —— 实测第 0 行只命中 91.6%，
`engine` 字段命中 96.3%。差的那几个决策 Q 损失差得很远（0.9035 vs 0.7833）。
`engine = -1` 表示引擎推荐的那张没有 Q，**无法评估，两侧都剔除**，
不许回退到第 0 行（那等于偷偷换了口径）。

★★ 采纳条件 ★★
Q 侧（硬性）：两半区 Q损失都下降。
危险侧（两条并列报，不许只报一条）：
  严格版：两半区放铳损失均值都 ≥ 0
  统计版：Δ放铳损失整体不显著为正（p>0.05）且改判决策的点炮概率均值不升高
★为什么两条都要报★
放铳损失 = hz × hv，hv 能到 −90 点。**单笔放铳就能把半个区间的均值翻符号**
（实测半区1 Δ=−0.0024，t=−0.05、p=0.963，全由一笔 −6.96 造成；
去掉它变成 +0.034）。严格版在这种重尾分布下几乎不可能通过，
但它不该被悄悄丢掉 —— 两个都打出来，读者自己判断。

用法：
  python ab_compare.py buffer/ab_off80.npz buffer/ab_on80.npz
  python ab_compare.py A.npz B.npz --names 基线 接通后
"""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DEC_PER_GAME = 6.2


def paired_t(d):
    d = np.asarray(d, dtype=np.float64)
    d = d[np.isfinite(d)]
    if len(d) < 3:
        return float('nan'), float('nan')
    m, sd = d.mean(), d.std(ddof=1)
    if sd < 1e-12:
        return float('nan'), float('nan')
    t = m / (sd / math.sqrt(len(d)))
    return float(t), float(math.erfc(abs(t) / math.sqrt(2.0)))


def load_decisions(path):
    """把 npz 拆成 {决策key: 该决策的引擎推荐候选} 的字典。"""
    d = np.load(path, allow_pickle=True)
    q = d['q'].astype(np.float64)
    hz = d['hz'].astype(np.float64)
    hv = d['hv'].astype(np.float64)
    ptr = d['ptr'].astype(np.int64)
    seed = d['seed'].astype(np.int64)
    turn = d['turn'].astype(np.int64)
    best = d['best'].astype(np.int64)
    actual = d['actual'].astype(np.int64)
    # `engine` 字段是后加的；老文件没有就退回第 0 行（实测 97.7% 命中）
    engine = d['engine'].astype(np.int64) if 'engine' in d else None

    out = {}
    n_noq = 0
    for i in range(len(ptr) - 1):
        s, e = ptr[i], ptr[i + 1]
        if e <= s:
            continue
        b = int(best[i])
        if not (s <= b < e):
            continue
        if engine is not None:
            pick = int(engine[i])
            if not (s <= pick < e):
                # 引擎推荐的那张没有 Mortal 的 Q ⇒ 无法评估，标出来
                n_noq += 1
                pick = s
                valid = False
            else:
                valid = True
        else:
            pick = s
            valid = True
        key = (int(seed[i]), int(turn[i]))
        if key in out:
            # 同一局同一巡出现两次（副露后重算）——保留第一条，计数
            out[key + ('dup',)] = out[key]
            continue
        out[key] = dict(
            valid=valid,
            q_loss=float(q[b] - q[pick]),
            hz_pick=float(hz[pick]),
            danger=float(hz[pick] * hv[pick]),
            pai=str(d['pai'][pick]),
            pai_best=str(d['pai'][b]),
            pai_actual=str(d['pai'][int(actual[i])]),
            n_cand=e - s,
            seed=int(seed[i]),
        )
    if n_noq:
        print('  [提示] %d 个决策的引擎推荐没有 Q（engine=-1），不计入 Q 损失' % n_noq)
    return out


def report(keys, A, B, na, nb):
    # 只保留两侧都能评估的决策
    keys_all = list(keys)
    keys = [k for k in keys_all if A[k]['valid'] and B[k]['valid']]
    drop = len(keys_all) - len(keys)
    print('\n' + '=' * 74)
    print('端到端配对对照（%d 个可评估决策%s）'
          % (len(keys), '' if not drop else '，剔除 %d 个无 Q 的' % drop))
    print('=' * 74)
    qa = np.array([A[k]['q_loss'] for k in keys])
    qb = np.array([B[k]['q_loss'] for k in keys])
    da = np.array([A[k]['danger'] for k in keys])
    db = np.array([B[k]['danger'] for k in keys])
    changed = np.array([A[k]['pai'] != B[k]['pai'] for k in keys])

    print('  %-22s %12s %12s' % ('', na, nb))
    print('  %-22s %12.4f %12.4f' % ('Q损失（越低越好）', qa.mean(), qb.mean()))
    okd = np.isfinite(da) & np.isfinite(db)
    if okd.sum() >= 3:
        print('  %-22s %12.4f %12.4f   （覆盖 %d/%d）'
              % ('放铳损失（越不负越好）', da[okd].mean(), db[okd].mean(),
                 okd.sum(), len(keys)))
    else:
        print('  %-22s %12s %12s' % ('放铳损失', 'n/a', 'n/a'))
    print('  %-22s %11.1f%%' % ('改变推荐的决策占比', 100 * changed.mean()))

    # ΔQ 定义为「新 − 旧」，负 = 变好
    dq = qb - qa
    t, p = paired_t(dq)
    print('\n  ΔQ（新−旧，负=变好） = %+0.4f  配对 t=%.2f  p=%.3g'
          % (dq.mean(), t, p))
    print('  折算每局 = %+0.2f 点' % (dq.mean() * DEC_PER_GAME))
    dd = db - da
    # ══════════════════════════════════════════════════════════════
    # ★符号约定必须由数据自己定，不能写死★
    # `danger = hz * hv`，而实测 `hv` **恒为负**（min −129.3 / max −3.0，
    # 负值占比 100%）—— 所以 danger 是「负的得分」，**越不负（越大）越好**。
    # 之前这里写死 `dd > 0 ⇒ 变差`，而双半区又写 `dd >= 0 ⇒ 不变差`，
    # 两处互相矛盾。2026-10-28 那次全样本 A/B 就因此把「改善」判成了「恶化」，
    # 白白得出「未通过，不采纳」。
    # ══════════════════════════════════════════════════════════════
    _neg = bool(okd.sum() >= 3 and np.nanmean(da[okd]) < 0)
    _worse = -1.0 if _neg else 1.0      # dd * _worse > 0 ⇒ 变差
    if okd.sum() >= 3:
        td, pd_ = paired_t(dd[okd])
        print('  Δ放铳损失 = %+0.4f  配对 t=%.2f  p=%.3g  （本口径：Δ%s0 = 改善）'
              % (dd[okd].mean(), td, pd_, '>' if _neg else '<'))

    if changed.sum():
        print('\n  在改变的 %d 个决策里：改善 %.1f%% / 变差 %.1f%% / 打平 %.1f%%'
              % (changed.sum(),
                 100 * (dq[changed] < -1e-9).mean(),
                 100 * (dq[changed] > 1e-9).mean(),
                 100 * (np.abs(dq[changed]) <= 1e-9).mean()))
        print('  其中 ΔQ = %+0.4f（只看改变的那些）' % dq[changed].mean())

    # ---------- 双半区 ----------
    seeds = sorted({k[0] for k in keys})
    half = len(seeds) // 2
    h1, h2 = set(seeds[:half]), set(seeds[half:])
    print('\n  双半区验证（按局劈两半，只有两半同向才算数）：')
    ok_q = ok_d = True
    for nm, hs in (('半区1', h1), ('半区2', h2)):
        m = np.array([k[0] in hs for k in keys])
        if m.sum() < 3:
            print('    %s 样本太少（%d），跳过' % (nm, m.sum()))
            continue
        d1 = dq[m].mean()
        mm = m & okd
        d2 = dd[mm].mean() if mm.sum() >= 3 else float('nan')
        good = bool(np.isfinite(d2) and (d2 * _worse) < 1e-9)
        print('    %-6s n=%3d  ΔQ %+0.4f（%s）  Δ放铳 %+0.4f（%s）'
              % (nm, m.sum(), d1, '变好' if d1 < 0 else '变差/持平',
                 d2, '不变差' if good else '变差'))
        ok_q = ok_q and (d1 < 0)
        if np.isfinite(d2):
            ok_d = ok_d and good

    print('\n  ' + '-' * 70)
    print('  采纳条件：')
    print('  %s Q损失两半区都下降' % ('✅' if ok_q else '❌'))
    print('  %s [严格版] 放铳损失两半区都不变差' % ('✅' if ok_d else '❌'))

    # ---------- 危险侧：统计口径 + 重尾诊断 ----------
    hz_a = np.array([A[k]['hz_pick'] for k in keys])
    hz_b = np.array([B[k]['hz_pick'] for k in keys])
    ch = changed
    hz_ok = np.isfinite(hz_a) & np.isfinite(hz_b) & ch
    hz_up = hz_dn = 0
    hz_old = hz_new = float('nan')
    if hz_ok.sum() >= 3:
        hz_old, hz_new = hz_a[hz_ok].mean(), hz_b[hz_ok].mean()
        hz_up = int((hz_b[hz_ok] - hz_a[hz_ok] > 1e-9).sum())
        hz_dn = int((hz_b[hz_ok] - hz_a[hz_ok] < -1e-9).sum())
    _, p_dan = paired_t(dd[okd]) if okd.sum() >= 3 else (float('nan'), float('nan'))
    sig_worse = (np.isfinite(p_dan) and (dd[okd].mean() * _worse > 0)
                 and (p_dan < 0.05))
    hz_rise = np.isfinite(hz_old) and (hz_new > hz_old + 1e-9)
    ok_d2 = (not sig_worse) and (not hz_rise)

    print('  %s [统计版] Δ放铳不显著为正（p=%.2f>0.05）且点炮概率均值不升高'
          % ('✅' if ok_d2 else '❌', p_dan if np.isfinite(p_dan) else -1))
    if hz_ok.sum() >= 3:
        print('       改判 %d 个：点炮概率 升高 %d / 降低 %d，'
              '均值 %.4f → %.4f（%+.0f%%）'
              % (hz_ok.sum(), hz_up, hz_dn, hz_old, hz_new,
                 100 * (hz_new / max(hz_old, 1e-9) - 1)))
    if okd.sum() >= 3:
        ddd = dd[okd]
        i = int(np.argmin(ddd))
        print('       重尾诊断：最差单笔 %+0.2f 点；去掉它后 Δ放铳 %+0.4f'
              % (ddd[i], np.delete(ddd, i).mean()))

    passed = ok_q and ok_d2
    print('  ⇒ %s' % ('采纳' if passed else '未通过，不采纳'))
    return dict(dq=float(dq.mean()), t=t, p=p,
                d_danger=float(dd[okd].mean()) if okd.sum() else float('nan'),
                p_danger=float(p_dan) if np.isfinite(p_dan) else None,
                changed=float(changed.mean()),
                q_old=float(qa.mean()), q_new=float(qb.mean()),
                danger_old=float(da[okd].mean()) if okd.sum() else float('nan'),
                danger_new=float(db[okd].mean()) if okd.sum() else float('nan'),
                hz_old=float(hz_old) if np.isfinite(hz_old) else None,
                hz_new=float(hz_new) if np.isfinite(hz_new) else None,
                hz_up=hz_up, hz_down=hz_dn,
                both_halves_q=bool(ok_q), both_halves_d_strict=bool(ok_d),
                danger_not_worse_stat=bool(ok_d2),
                passed=bool(passed))


def main(argv):
    args = [a for a in argv[1:] if not a.startswith('--')]
    names = ['旧', '新']
    if '--names' in argv:
        k = argv.index('--names')
        names = argv[k + 1:k + 3]
    if len(args) < 2:
        print(__doc__)
        return 2
    print('A = %s   B = %s' % (args[0], args[1]))
    A = load_decisions(args[0])
    B = load_decisions(args[1])
    print('  A 决策数 %d / B 决策数 %d' % (len(A), len(B)))
    keys = sorted(set(A) & set(B))
    only_a = len(A) - len(keys)
    only_b = len(B) - len(keys)
    if only_a or only_b:
        print('  [注意] 仅 A 有 %d 个 / 仅 B 有 %d 个决策点（黑盒失败或跳过）'
              % (only_a, only_b))
    if len(keys) < 10:
        print('  [错误] 共同决策太少，无法对照')
        return 1
    report(keys, A, B, names[0], names[1])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
