# -*- coding: utf-8 -*-
"""刻度对齐：求出贝叶斯→MC 危险度刻度所需的换算系数（有数学依据，不是拟合）。

为什么必须有这一步：
  两个引擎输出的**不是同一个量**。
    MC 的 p_ron[k] = P(k ∈ 待牌集合) —— 一手牌有两面时两个 k 各记一次
                     ⇒ Σ_k p_ron = E[|W|] ≈ 2.6（平均待牌种数）
    贝叶斯 post[k]  = 归一化到 Σ=1 的"单一待牌分布"
                     ⇒ post[k] = P(k∈W) / E[|W|]
  所以   P(k∈W) = post[k] × E[|W|]
  换算系数 = E[|W|]，且它**可以从两边各测一次互相验证**：
    · 上界测法：Σ_k p_ron（直接读 MC 的表）
    · 独立测法：让 mean(bayes_danger) == mean(MC_danger) 反解
  两个测法若接近 ⇒ 说明"只差一个常数倍"，可以安全对齐；
  若不接近 ⇒ 说明差的不只是刻度，**不能**用乘法硬掰。

本脚本还测：对齐后极端档（≥9）的触发率是否与 MC 同量级 ——
这是 r56.71 的阈值，如果贝叶斯几乎不产 9 分，那条规则就变成死代码。
"""

import collections
import glob
import os
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

import replay_danger_calibration as H  # noqa: E402
import proto_bayes_v3 as B3  # noqa: E402

MOD, GUI, MahjongTile = H.MOD, H.GUI, H.MahjongTile
ALL = B3.ALL


def collect_riichi():
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, 'logs', 'replay_202610*.json'))):
        try:
            rounds = H.parse_rounds(f, want=('warn',))
        except Exception:
            continue
        for rd in rounds:
            for o in rd.obs:
                if o.get('kind') != 'warn':
                    continue
                snap = o['snap']
                for wa in (snap.get('riichi') or set()):
                    out.append((snap, rd.pos_of(wa)))
    return out


def danger_of(p_kind, kind):
    t = MahjongTile(kind[0], kind[1])
    return max(0, min(10, int(round(min(0.32, p_kind * GUI._mc_bias(t)) * 33.0))))


def pct(xs, q):
    if not xs:
        return 0.0
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def main():
    snaps = collect_riichi()
    print('立直快照×家 = %d' % len(snaps))
    if not snaps:
        return

    # ---------- 测法一：MC 的 Σ p_ron = E[|W|] ----------
    sums_mc = []
    post_all = []       # 每个快照的 {kind: post}
    sample = snaps[:150]
    for snap, wpos in sample:
        try:
            g = H.build_engine(snap)
            g._mc_get_tables(force=True)
            tab = (g._mc_cache or {}).get('tables') or {}
            pron = (tab.get(wpos) or {}).get('p_ron') or {}
            if pron:
                sums_mc.append(sum(pron.values()))
        except Exception:
            pass
    e_w_mc = sum(sums_mc) / len(sums_mc) if sums_mc else 0.0
    print('\n[测法一] MC 表 Σ_k p_ron = %.3f  (n=%d)  ← 平均待牌种数 E[|W|]'
          % (e_w_mc, len(sums_mc)))

    # ---------- 收集 post ----------
    for snap, wpos in sample:
        try:
            g = H.build_engine(snap)
            my_pos = g.turn_manager.get_my_position()
            prof = g._read_opponent_profile(wpos)
            post_all.append(B3.bayes_v3(g, prof, my_pos))
        except Exception:
            pass
    print('贝叶斯 post 收集 %d 份' % len(post_all))

    # ---------- 测法二：反解使均值相等 ----------
    base_mean = 0.0
    n = 0
    for post in post_all:
        for k in ALL:
            base_mean += danger_of(post.get(k, 0.0), k)
            n += 1
    base_mean /= max(1, n)

    best = None
    print('\n[测法二] 扫描换算系数 s，使 mean(danger) == mean(MC danger)')
    mc_mean = 4.39        # dbg_bayes_checks.py 实测（同批 181 快照 × 34 种）
    for i in range(1, 61):
        s = 0.5 + i * 0.05
        tot = 0
        cnt = 0
        for post in post_all:
            for k in ALL:
                tot += danger_of(post.get(k, 0.0) * s, k)
                cnt += 1
        m = tot / max(1, cnt)
        if best is None or abs(m - mc_mean) < best[1]:
            best = (s, abs(m - mc_mean), m)
    print('   最优 s=%.2f  (mean=%.2f, 与 MC 均值 4.39 差 %.2f)'
          % (best[0], best[2], best[1]))
    print('   测法一给的 E[|W|]=%.2f  ⇒ 两法差 %.0f%%'
          % (e_w_mc, 100 * abs(best[0] - e_w_mc) / max(1e-9, e_w_mc)))

    # ---------- 对齐后的分布 / 极端档触发率 ----------
    print('\n[对齐后分布] s=%.2f' % best[0])
    for s in (1.0, round(e_w_mc, 2), best[0]):
        vals = []
        for post in post_all:
            for k in ALL:
                vals.append(danger_of(post.get(k, 0.0) * s, k))
        ge9 = sum(1 for v in vals if v >= 9)
        print('   s=%4.2f  均值 %4.2f  中位 %2d  P75/P90 %2d/%2d  ≥9 占 %5.2f%%  最大 %d'
              % (s, sum(vals) / len(vals), int(pct(vals, 0.5)),
                 int(pct(vals, 0.75)), int(pct(vals, 0.90)),
                 100.0 * ge9 / len(vals), max(vals)))

    # MC / 旧启发 的同口径对照
    print('\n[对照] 同批快照')
    for name, use_mc in (('MC', True), ('旧启发', False)):
        vals = []
        for snap, wpos in sample:
            try:
                g = H.build_engine(snap)
                if use_mc:
                    g._mc_get_tables(force=True)
                my_pos = g.turn_manager.get_my_position()
                prof = g._read_opponent_profile(wpos)
                kc = g._get_known_used_counter(my_pos)
                for t in H._all_kinds(g):
                    vals.append(g._danger_against(t, prof, kc, use_mc=use_mc))
            except Exception:
                pass
        if vals:
            ge9 = sum(1 for v in vals if v >= 9)
            print('   %-6s  均值 %4.2f  中位 %2d  P75/P90 %2d/%2d  ≥9 占 %5.2f%%  最大 %d'
                  % (name, sum(vals) / len(vals), int(pct(vals, 0.5)),
                     int(pct(vals, 0.75)), int(pct(vals, 0.90)),
                     100.0 * ge9 / len(vals), max(vals)))


if __name__ == '__main__':
    main()
