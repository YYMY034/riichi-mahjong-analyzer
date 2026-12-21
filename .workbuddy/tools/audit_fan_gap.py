# -*- coding: utf-8 -*-
"""audit_fan_gap.py —— 「有更高番的选择却没选」到底是谁的锅（v2，全量 phi 版）

v1 的错误（必须记下来，否则还会犯）
----------------------------------
v1 拿 `offline_discard_probe.TERM_KEYS` 做逐项归因。但 **TERM_KEYS 只有 20 项，
而 phi 有 38 项**，`score` 是 38 项加权和 —— 实测某候选 `score=-99.6` 而
20 项里非 EV 部分加总只有 `21.0`。于是：
  · 「Who 在帮 Top1」的冠军是 `ev_ev` / `ev_lose`（**根本不进总分的旁路字段**）
  · `big_yaku` 不在 TERM_KEYS ⇒ Δb 恒 None ⇒ 判"100% 调权重无效"（假结论）
⇒ **归因必须建立在完整打分面上。** v2 改读 `my_phi`（PROBE_PHI=1 才有）。

本脚本要回答的四件事
--------------------
  1. 构造性验证：更高番候选的 `shanten_change` 是不是恒 0
     （主程序 L8377 对 `shanten_change>0` 强制 `han_est=0`）
  2. ★Δs 的符号★ —— `Δs = score(高番候选) − score(Top1)`
       Δs > 0  ⇒ 高番候选**分数就是差**，是权重问题（可归因到项）
       Δs <= 0 ⇒ 高番候选**分数更好却没当 Top1** ⇒ **被下游层重排掉了**
                  （与 r57.61b 守门漏同一结构问题；调任何权重都救不了）
  3. Δs > 0 的部分：逐项 Δphi 冠军（完整 38 项）
  4. 调 `w_big_yaku` 需要放大几倍才翻（k = 1 + Δs/(−Δb)）
"""
import io
import json
import os
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def f(x):
    try:
        return float(x)
    except Exception:
        return None


def pct(vals, p):
    if not vals:
        return 0.0
    v = sorted(vals)
    return v[min(int(len(v) * p / 100.0), len(v) - 1)]


def terms_of(rec, pai, mp):
    """返回该候选的**完整**打分面（dict），并把隐藏的 EV 通道补进去。

    ★为什么必须补★ 主程序 L9401 之后：

        total_score = Σ φ_k · SCORE_W[k]
        ...
        if self._EV_TERM_WEIGHT > 0.0:
            total_score -= _ev_term        # ← 第 39 项，**不在 phi 里**

    `_EV_TERM_WEIGHT = 1.0`（r57.12b，2026-10-26 已开闸），
    `_ev_term = _EV_TERM_WEIGHT * (_EV_CEIL·tanh(ev/_EV_CEIL)) / _EV_SCALE`
    ⇒ 幅值恒 ≤ 1000/50 = **±20 分**。

    不补这一项，Σφ 与 total_score 差最多 40 分，而 Δs 的中位数只有 2.7 分
    ⇒ 逐项归因会被完全淹没（v1 就是因此把"元凶"指到了根本不进分的 ev_ev）。
    实测：offset 恰好落在 [-20, +20]，且 offset/ev_ev ≈ 1/50 = 1/_EV_SCALE
    ⇒ **offset 就是 EV 项，不是别的东西。**
    """
    phi = dict(mp.get(pai) or {})
    s = f((rec.get('my_terms') or {}).get(pai, [None])[0])
    if not phi:
        return None
    tot = sum(v for v in phi.values() if isinstance(v, (int, float)))
    # 语义推导（★符号别搞反，首版就这样错过★）：
    #   s = Σφ − ev_term  ⇒  ev_term = Σφ − s
    #   而排序用的是 s ⇒ 这一项在"打分面"里的值必须是 −ev_term = s − Σφ。
    #   （打分面 = 一组加起来等于 s 的项；不是"还原成 +ev_term"。）
    phi['_ev_channel'] = (s - tot) if s is not None else 0.0
    return phi


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        ROOT, '.workbuddy', 'tmp', 'fan_phi.json')
    data = json.load(io.open(path, encoding='utf-8'))

    npts = 0
    n_gap = 0
    han_gap_sum = 0.0
    sh_of_high = Counter()
    sh_of_top1 = Counter()
    sum_ok = 0
    sum_bad = 0

    d_pos = []        # Δs > 0：权重问题
    d_neg = []        # Δs <= 0：下游层问题
    han_neg = 0.0     # 下游层那批带走的番数
    han_pos = 0.0

    culprit = Counter()
    culprit_sum = defaultdict(float)
    k_need = []
    ev_share = []
    dn_sig = Counter()
    dn_pos = []
    dn_final = []
    stage_moved = Counter()
    no_big_delta = 0
    han_diff_c = Counter()

    for name, recs in data.items():
        if not recs or recs[0].get('_error'):
            continue
        for rec in recs:
            if rec.get('empty'):
                continue
            npts += 1
            mh = rec.get('my_han') or {}
            mp = rec.get('my_phi') or {}
            if not mh or not mp:
                continue
            top1 = rec.get('my_top1')
            if top1 not in mh or top1 not in mp:
                continue

            # --- 口径自查：Σphi + EV 通道 == score ---
            for pai in mp:
                th = terms_of(rec, pai, mp)
                s = f((rec.get('my_terms') or {}).get(pai, [None])[0])
                if not th or s is None:
                    continue
                if abs(sum(v for v in th.values()
                           if isinstance(v, (int, float))) - s) < 0.05:
                    sum_ok += 1
                else:
                    sum_bad += 1

            t1h = f(mh[top1])
            cands = [(p, f(h)) for p, h in mh.items() if f(h) is not None]
            if not cands or t1h is None:
                continue
            best_h = max(h for _, h in cands)
            if best_h <= t1h + 1e-9:
                continue
            n_gap += 1
            gap = best_h - t1h
            han_gap_sum += gap
            han_diff_c[round(gap, 1)] += 1

            highs = [p for p, h in cands if abs(h - best_h) < 1e-9]
            highs.sort(key=lambda p: f((rec.get('my_terms') or {}).get(p, [1e9])[0])
                       or 1e9)
            hp = highs[0]

            sh_of_high[int(f(mp[hp].get('shanten_change')) or 0)] += 1
            sh_of_top1[int(f(mp[top1].get('shanten_change')) or 0)] += 1

            s_h = f((rec.get('my_terms') or {}).get(hp, [None])[0])
            s_t = f((rec.get('my_terms') or {}).get(top1, [None])[0])
            if s_h is None or s_t is None:
                continue
            ds = s_h - s_t
            if ds > 1e-9:
                d_pos.append(ds)
                han_pos += gap
                # 逐项 Δphi（正 = 高番候选在该项上更差 = 帮了 Top1）
                th = terms_of(rec, hp, mp)
                tt = terms_of(rec, top1, mp)
                if th and tt:
                    worst, worst_v = None, 0.0
                    for key in th:
                        a = f(th.get(key))
                        b = f(tt.get(key))
                        if a is None or b is None:
                            continue
                        d = a - b
                        culprit_sum[key] += d
                        if d > worst_v:
                            worst, worst_v = key, d
                    if worst:
                        culprit[worst] += 1
                # 调 w_big_yaku 需要几倍
                db = f((th or {}).get('big_yaku'))
                dt = f((tt or {}).get('big_yaku'))
                if db is None or dt is None or abs(db - dt) < 1e-9:
                    no_big_delta += 1
                elif db - dt < 0:
                    k_need.append(1.0 + ds / (-(db - dt)))
                # ★隐藏项占比★：这点的分差里有多大来自 EV 通道
                if th and tt:
                    _evd = f(th.get('_ev_channel')) - f(tt.get('_ev_channel'))
                    ev_share.append(abs(_evd) / max(abs(ds), 1e-9))
            else:
                d_neg.append(ds)
                han_neg += gap
                # ★这 236 点是"分数更好却没当 Top1"。先分清它们是不是
                #   理直气壮的守门（危险/无役/振听），不是就真是无端压下去。★
                _tl = (rec.get('my_terms') or {}).get(top1) or []
                _hl = (rec.get('my_terms') or {}).get(hp) or []
                def _g(lst, i):
                    return f(lst[i]) if len(lst) > i else None
                _dh = _g(_hl, 4) or 0.0      # danger_score
                _dt = _g(_tl, 4) or 0.0
                _nyh = _g(_hl, 10) or 0.0    # noyaku_guard
                _rkh = _g(_hl, 11) or 0.0    # route_kill_guard
                if _dh >= 8 and _dh > _dt:
                    dn_sig['危险度>=8（守门沉底，合理）'] += 1
                elif _nyh or _rkh:
                    dn_sig['无役/役路守门（合理）'] += 1
                elif _dh > _dt:
                    dn_sig['危险度更高但未到线'] += 1
                else:
                    dn_sig['★无任何守门理由★'] += 1
                    # 它在最终队列里被挪了多远？位置差 = 1 说明只是"换了个
                    # 名次"，跳到队尾说明是**否决级沉底**（分区/黑名单）。
                    try:
                        final = list(rec.get('my_rank') or [])
                        sc = sorted(rec.get('my_scores') or [],
                                    key=lambda x: (x[1] is None, x[1]))
                        sorder = [x[0] for x in sc]
                        if hp in final and hp in sorder:
                            pf = final.index(hp) + 1
                            ps = sorder.index(hp) + 1
                            dn_pos.append(pf - ps)
                            dn_final.append((pf, len(final)))
                    except Exception:
                        pass
                # ★点名是哪一层★（PROBE_TRACE=1 才有 toptrace）
                # 口径纠正（踩过一次）：`_trace_mark` 只在 Top1 **变了**才追加，
                # 所以 tr 是"Top1 变更史"。问"hp 什么时候被换掉"是错的 ——
                # 实测 hp 在这 236 点里**从未当过 Top1**（总有第三张分数更低）。
                # 正确的问题是：**最终这张是在哪个阶段被确立为 Top1 的**。
                # tr[-1] = (最后那个阶段的阶段名, 最终 Top1)，即答案。
                _tr = rec.get('toptrace') or []
                if _tr:
                    stage_moved[str(_tr[-1][0])] += 1

    n_attr = len(d_pos)
    print('=' * 78)
    print('打点缺口归因 v2（全量 phi）—— %s' % os.path.basename(path))
    print('=' * 78)
    print('有效决策点 %d；存在更高番选择 %d 点（%.2f%%），番差合计 %.0f 番'
          % (npts, n_gap, 100.0 * n_gap / max(npts, 1), han_gap_sum))
    print('口径自查 Σphi+EV通道==score：一致 %d / 不一致 %d'
          % (sum_ok, sum_bad))
    print('-' * 78)
    print('★1. 构造性验证：更高番候选的 shanten_change★')
    print('   高番候选 : %s' % dict(sorted(sh_of_high.items())))
    print('   Top1     : %s' % dict(sorted(sh_of_top1.items())))
    _nz = sum(v for k, v in sh_of_high.items() if k != 0)
    print('   非 0 的 %d 点 %s'
          % (_nz, '← 存在 -1（打后向听**变好**，不是退向听）' if _nz
             else '⇒ shanten_weight 在这批点上没参与比较'))
    print('   ⇒ shanten_change>0 的高番候选：**%d 个**（L8377 强制 han_est=0）'
          % sum(v for k, v in sh_of_high.items() if k > 0))
    print('-' * 78)
    print('★★2. Δs 符号拆分（这是本轮最重要的一张表）★★')
    print('   Δs > 0  高番候选分数更差 ⇒ 权重问题 : %5d 点  %5.1f%%  带走 %4.0f 番'
          % (n_attr, 100.0 * n_attr / max(n_gap, 1), han_pos))
    print('   Δs <=0  高番候选分数更好却没选 ⇒ ★被下游层重排★ : %5d 点  %5.1f%%  带走 %4.0f 番'
          % (len(d_neg), 100.0 * len(d_neg) / max(n_gap, 1), han_neg))
    if d_neg:
        print('   下游层那批的 Δs 分布：中位 %.1f / p10 %.1f / 最好 %.1f'
              % (pct(d_neg, 50), pct(d_neg, 10), min(d_neg)))
    print('   —— 其中「分数更好却没选」的 236 点，被压下去的理由：')
    for k, v in dn_sig.most_common():
        print('      %-26s %5d 点  %5.1f%%'
              % (k, v, 100.0 * v / max(len(d_neg), 1)))
    if dn_pos:
        _to_end = sum(1 for p, n in dn_final if p >= n - 1)
        print('   「无理由」那批被挪的位次（最终名次 − 按分数应得名次）：')
        print('      中位 %+.0f / p75 %+.0f / p90 %+.0f / max %+.0f'
              % (pct(dn_pos, 50), pct(dn_pos, 75), pct(dn_pos, 90), max(dn_pos)))
        print('      直接被沉到队尾（末位或倒数第二）：%d / %d = %.0f%%'
              % (_to_end, len(dn_final), 100.0 * _to_end / len(dn_final)))
    if stage_moved:
        print('   ★点名：最终 Top1 是在哪个阶段确立的★（分母 = 上面全部 %d 点）'
              % len(d_neg))
        for k, v in stage_moved.most_common(12):
            print('      %-24s %5d 点  %5.1f%%'
                  % (str(k)[:24], v, 100.0 * v / max(sum(stage_moved.values()), 1)))
    print('-' * 78)
    print('★3b. 隐藏项 EV 通道在这批点的分差里占多大★')
    if ev_share:
        print('   |Δev| / |Δs| 中位 %.2f / p75 %.2f / p90 %.2f；>1（独占）的 %d 点 %.1f%%'
              % (pct(ev_share, 50), pct(ev_share, 75), pct(ev_share, 90),
                 sum(1 for x in ev_share if x > 1.0),
                 100.0 * sum(1 for x in ev_share if x > 1.0) / len(ev_share)))
    print('-' * 78)
    print('★3. Δs>0 那批：谁在帮 Top1（完整 phi 逐项差冠军）★')
    for k, v in culprit.most_common(12):
        print('   %-16s %5d 点  %5.1f%%   该项平均差 %+.2f 分'
              % (k, v, 100.0 * v / max(n_attr, 1),
                 culprit_sum[k] / max(v, 1)))
    print('-' * 78)
    print('★4. 调 w_big_yaku 能救多少（k = 1 + Δs/(−Δb)，仅 Δs>0 那批）★')
    print('   打点项上两者一样（Δb=0）：%d 点  %5.1f%%'
          % (no_big_delta, 100.0 * no_big_delta / max(n_attr, 1)))
    if k_need:
        print('   k 中位 %.2f / p25 %.2f / p75 %.2f / p90 %.2f / max %.1f'
              % (pct(k_need, 50), pct(k_need, 25), pct(k_need, 75),
                 pct(k_need, 90), max(k_need)))
        for lo, hi, lab in ((0, 2, 'k<2（小幅）'), (2, 4, '2<=k<4'),
                            (4, 8, '4<=k<8'), (8, 16, '8<=k<16'),
                            (16, 1e18, 'k>=16（等于重写排序）')):
            c = sum(1 for k in k_need if lo <= k < hi)
            print('     %-20s %5d 点  %5.1f%%' % (lab, c, 100.0 * c / len(k_need)))
    print('-' * 78)
    print('★5. 番差分布★')
    for k in sorted(han_diff_c)[:10]:
        print('   +%.1f 番 : %5d 点' % (k, han_diff_c[k]))
    print('=' * 78)


if __name__ == '__main__':
    main()
