# -*- coding: utf-8 -*-
"""两个硬问题的直接测量。

问题一：MC 对立直者的危险度是否**饱和**？
   dbg_bayes_scale.py 实测 MC ≥9 占 36%、P75/P90 都是 10/10。
   若属实 ⇒ MC 在立直场景"34 张里有三分之一都是满分"，没有分辨率，
   而 `_mc_bias` × `min(0.32,·)` × 33 这个映射是饱和元凶。

问题二：立直**刚发生那一巡**，主线程读到的是不是**过期 MC 表**？
   代码事实（本人已通读）：
     `_mc_state_key()` **包含** riichi 元组 ⇒ 立直会让 key 立刻失效；
     `_mc_get_tables()` 主线程分支：`if cache and cache.get('tables'): return cache`
       ⇒ 返回的是**旧 key 的缓存**；
     `_mc_ron_probability()` **完全不校验 key**，只读 `cache['tables'][pos]`，
       而表里的 `t_rate` / `is_riichi` 是**上一次计算时**的值。
   若成立 ⇒ 立直宣言后那一巡，读牌仍按"他没立直"估危险度
   （t_rate 由 1.0 掉到 0.02+0.045·n ≈ 0.3~0.5）⇒ **系统性低估**，
   而这恰恰是最该准的一巡。这属于"用户说的 MC 不足"，值得实锤。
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


def collect_warn_riichi():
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
                    out.append((snap, rd.pos_of(wa), o.get('level'), o.get('tile')))
    return out


def pct(xs, q):
    if not xs:
        return 0.0
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def main():
    ev = collect_warn_riichi()
    print('立直快照×家 = %d' % len(ev))
    if not ev:
        return

    # ================= 问题一：MC 饱和 =================
    print('\n' + '=' * 66)
    print('[Q1] MC 危险度是否饱和（立直者，34 张全过一遍）')
    all_mc = []
    t_rates = []
    per_snap_max10 = []
    sample = ev[:60]
    for snap, wpos, _lv, _t in sample:
        try:
            g = H.build_engine(snap)
            g._mc_get_tables(force=True)
            tab = (g._mc_cache or {}).get('tables') or {}
            t0 = tab.get(wpos) or {}
            if t0.get('t_rate') is not None:
                t_rates.append(t0['t_rate'])
            my_pos = g.turn_manager.get_my_position()
            prof = g._read_opponent_profile(wpos)
            kc = g._get_known_used_counter(my_pos)
            vals = [g._danger_against(t, prof, kc) for t in H._all_kinds(g)]
            all_mc.extend(vals)
            per_snap_max10.append(sum(1 for v in vals if v == 10))
        except Exception:
            pass
    if all_mc:
        print('   n=%d 张   均值 %.2f  中位 %d' %
              (len(all_mc), sum(all_mc) / len(all_mc), int(pct(all_mc, .5))))
        print('   分布: ', end='')
        for v in range(11):
            c = sum(1 for x in all_mc if x == v)
            if c:
                print('%d:%.1f%% ' % (v, 100.0 * c / len(all_mc)), end='')
        print()
        print('   ==10 分占 %.1f%%   >=9 占 %.1f%%'
              % (100.0 * all_mc.count(10) / len(all_mc),
                 100.0 * sum(1 for x in all_mc if x >= 9) / len(all_mc)))
        print('   每个快照内 10 分的张数: 均值 %.1f / 34 张'
              % (sum(per_snap_max10) / len(per_snap_max10)))
    if t_rates:
        print('   立直者 t_rate: %s（应恒为 1.0）'
              % ('全部 1.0' if all(abs(t - 1.0) < 1e-9 for t in t_rates)
                 else '异常 %s' % sorted(set(round(t, 3) for t in t_rates))[:6]))

    # ================= 问题二：立直那一巡的过期缓存 =================
    print('\n' + '=' * 66)
    print('[Q2] 立直后若读到"过期 MC 表"（t_rate 仍是立直前的值），危险度差多少')
    print('     构造：先按"该家未立直"算表并缓存 → 再恢复立直标记但不重算')
    print('     （这正是主线程 _mc_get_tables 的返回旧缓存 + _mc_ron_probability')
    print('      不校验 key 的真实效果）')
    diffs = []
    ratios = []
    n_ok = 0
    for snap, wpos, _lv, _t in sample:
        try:
            # A：新鲜表（立直态，t_rate=1.0）
            gA = H.build_engine(snap)
            gA._mc_get_tables(force=True)
            my_pos = gA.turn_manager.get_my_position()
            profA = gA._read_opponent_profile(wpos)
            kcA = gA._get_known_used_counter(my_pos)
            fresh = {t: gA._danger_against(t, profA, kcA)
                     for t in H._all_kinds(gA)}
            # B：伪造"过期表"—— 把表里的 t_rate 换成非立直口径
            gB = H.build_engine(snap)
            gB._mc_get_tables(force=True)
            tab = (gB._mc_cache or {}).get('tables') or {}
            t0 = dict(tab.get(wpos) or {})
            if not t0:
                continue
            nd = profA.get('n_discard', 0) or 0
            t0['t_rate'] = min(0.75, 0.02 + 0.045 * nd)   # 立直前口径
            t0['is_riichi'] = False
            gB._mc_cache['tables'][wpos] = t0
            profB = gB._read_opponent_profile(wpos)
            kcB = gB._get_known_used_counter(my_pos)
            stale = {t: gB._danger_against(t, profB, kcB)
                     for t in H._all_kinds(gB)}
            for t in fresh:
                k = (t.suit, t.value if t.value else 5)
                d = fresh[t] - stale[t]
                diffs.append(d)
            mf = sum(fresh.values()) / float(len(fresh))
            ms = sum(stale.values()) / float(len(stale))
            if ms > 0:
                ratios.append(mf / ms)
            n_ok += 1
        except Exception:
            pass
    if diffs:
        print('   快照 %d 个，%d 张牌' % (n_ok, len(diffs)))
        print('   危险度差(新鲜-过期): 均值 %+.2f  中位 %+.0f  P90 %+.0f  最大 %+d'
              % (sum(diffs) / len(diffs), pct(diffs, .5), pct(diffs, .9),
                 max(diffs)))
        print('   整体均值比(新鲜/过期): 中位 %.2f×  ⇒ %s'
              % (pct(ratios, .5),
                 '过期表低估 %.0f%%' % (100 * (1 - 1 / pct(ratios, .5)))
                 if ratios and pct(ratios, .5) > 1 else '无显著差异'))
        under = sum(1 for d in diffs if d > 0)
        print('   变低的牌占 %.1f%%（这些就是被过期表洗白的高危张）'
              % (100.0 * under / len(diffs)))

    # ================= 参照：贝叶斯在这批快照上的表现 =================
    print('\n' + '=' * 66)
    print('[参照] 同批快照：贝叶斯 vs MC 的 34 点危险度分布')
    bvals = []
    for snap, wpos, _lv, _t in sample:
        try:
            g = H.build_engine(snap)
            my_pos = g.turn_manager.get_my_position()
            prof = g._read_opponent_profile(wpos)
            post = B3.bayes_v3(g, prof, my_pos)
            for k in ALL:
                t = MahjongTile(k[0], k[1])
                bvals.append(max(0, min(10, int(round(
                    min(0.32, post.get(k, 0.0) * 1.8 * GUI._mc_bias(t)) * 33.0)))))
        except Exception:
            pass
    if bvals:
        print('   贝叶斯(×1.8 对齐) 均值 %.2f  中位 %d  ≥9 占 %.1f%%  ==10 占 %.1f%%'
              % (sum(bvals) / len(bvals), int(pct(bvals, .5)),
                 100.0 * sum(1 for x in bvals if x >= 9) / len(bvals),
                 100.0 * bvals.count(10) / len(bvals)))


if __name__ == '__main__':
    main()
