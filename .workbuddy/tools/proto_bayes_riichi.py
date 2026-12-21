# -*- coding: utf-8 -*-
"""贝叶斯立直危险度 —— 离线原型 / 公式验证。

目的：为 r56.72 提供**可验证的数学**，再改源码。这个脚本只读回放日志，
不改任何生产文件。

要验证的三件事：
  B1 公式能不能跑（不抛异常、34 种牌都有值、概率归一）
  B2 准不准（立直家实际和的牌，在贝叶斯排序里排第几）
  B3 跟 MC 一致到什么程度（同快照上两套排序的 Spearman / Top 重合）

数学骨架（详见对用户的说明）：
  对每个立直者 p，我们要求 P(X 被 p 荣和 | 全部公开信息)。
  分解成两件独立的事：
      P(荣和 X) = P(听 X) × P(X 还没被他之外的人打完/没被吃碰走)
  立直 ⇒ 他已听牌 ⇒ 不需要估"听牌率 T"（这正是 MC 里 t_rate 那一项，
  也是离线还原器系统性偏低 34.5% 的来源之一）。
  P(听 X) 用**听牌形先验 × 似然**算：
      先验 P0(X)  ∝ 该牌作为*一类*待牌的"形状容量"
      似然 L(X)  = 他牌河对 X 的排除证据（现物=0；筋/壁 折减）
"""

import collections
import importlib.util
import io
import json
import math
import os
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

# --- 复用离线还原器的一切（不改它） ---
import replay_danger_calibration as H  # noqa: E402

MOD = H.MOD
GUI = H.GUI
MahjongTile = H.MahjongTile

SUITS = ('man', 'pin', 'sou')
HONORS = tuple(range(1, 8))


# ======================================================================
# 核心：贝叶斯听牌形概率
# ======================================================================
def _kinds():
    out = [(s, v) for s in SUITS for v in range(1, 10)]
    out += [('honor', v) for v in HONORS]
    return out


ALL = _kinds()


def remaining_counts(g, my_pos):
    """34 种牌各剩几张（牌山 + 别家暗手，不含我的暗手/副露）。

    注意：这是"**我之外**还能存在的张数"，正是贝叶斯的分母。
    我的暗手要从 4 里扣掉 —— 因为我要打的那张牌**在我手里**，
    它不可能同时在对手手里（这才是"打出去会不会被荣和"的正确口径）。
    """
    rem = {k: 4 for k in ALL}
    if getattr(g, 'is_sanma', False):
        for v in range(2, 9):
            rem[('man', v)] = 0
    seen = collections.Counter()
    for pos, ds in (g.public_discards or {}).items():
        for t in ds:
            seen[(t.suit, t.value if t.value else 5)] += 1
    for pos, ms in (g.player_melds or {}).items():
        for m in ms:
            for t in m.get('tiles', []):
                seen[(t.suit, t.value if t.value else 5)] += 1
    for t in (getattr(g, 'current_dora_indicators', None) or []):
        seen[(t.suit, t.value if t.value else 5)] += 1
    for t in (g.player_hands.get(my_pos, []) or []):
        seen[(t.suit, t.value if t.value else 5)] += 1
    for k, c in seen.items():
        if k in rem:
            rem[k] = max(0, rem[k] - c)
    return rem


def _honor_used(prof):
    """他牌河里出现过的字牌种类（用于字牌"只剩單騎/双碰"判断）。"""
    return {(t.suit, t.value) for t in prof.get('discards', [])}


def shape_prior(tile_kind, rem):
    """先验 P0：这张牌作为**待牌**的"形状容量"。

    日麻听牌只有 5 种形态，每种对"待牌 X"的张数贡献完全不同：
      两面  待 X 时，X 参与的顺子有**两种**接法（X-2,X-1,X / X-1,X,X+1）
             —— 且要求另一侧还有牌可接 ⇒ 容量 ∝ 剩余张数，权重最高
      嵌张  只有一种接法（X-1,X,X+1 且中间缺）  ⇒ 权重中
      边张  只有 123 / 789 两处 ⇒ 权重最低
      双碰  要求他**手里另有 2 张 X**（剩余 3 张里取 2）
      单骑  要求他手里另有 1 张 X 作雀头（剩余 3 张里取 1）
    所以：
      · 数牌中张（3~7）能当两面 ⇒ 容量最大
      · 1/9 只能边张或嵌张/双碰 ⇒ 容量小
      · 字牌只能双碰/单骑 ⇒ 容量 = C(rem-1, 1) 或 C(rem-1, 2)，很依赖剩余张数
    """
    s, v = tile_kind
    n = rem.get(tile_kind, 0)
    if n <= 0:
        return 0.0
    if s == 'honor':
        # 只能双碰(需另 2 张) / 单骑(需另 1 张)；两者都要他"持有"该牌
        # 容量 ∝ 剩余张数（近似线性：越多越容易被持有）
        return 0.55 * (n / 3.0)
    # 两面可能数：v 在 3~7 时通常两侧都能接 ⇒ 2；2/8 ⇒ 1；1/9 ⇒ 0
    if 3 <= v <= 7:
        ryanmen = 2.0
    elif v in (2, 8):
        ryanmen = 1.0
    else:
        ryanmen = 0.0
    # 嵌张/边张永远可能（只要同花色两侧有牌存在）
    kanchan = 1.0
    # 双碰/单骑要持有该牌：剩余越少越难
    toitsu = 0.45 * (n / 3.0)
    return (1.00 * ryanmen + 0.42 * kanchan + toitsu)


def suji_factor(tile_kind, prof):
    """似然 L1：他**自己牌河**给出的排除证据（筋 / 壁 / 现物）。

    这是整条链上唯一真正"贝叶斯"的地方：牌河是**观测**，听牌形是**隐变量**。
      · X 在他河里        ⇒ 他若听 X 早该荣和 ⇒ 振听 ⇒ P=0（硬约束）
      · 筋成立            ⇒ 两面听里"含 X 的那一面"被他自己排除 ⇒ 折减
                            注意：筋**不能**排除嵌张/双碰/单骑 ⇒ 只能折不能零
      · 相邻牌 4 张全见   ⇒ 做不出以它为端点的搭子（壁）
    """
    s, v = tile_kind
    disc = prof.get('discards', []) or []
    owned = {(t.suit, t.value if t.value else 5) for t in disc}
    if tile_kind in owned:
        return 0.0
    if s == 'honor':
        return 1.0
    own_vals = {t.value if t.value else 5 for t in disc if t.suit == s}

    # 标准筋：他打过 v-3 ⇒ v 的"低侧两面"被排除；打过 v+3 ⇒ 高侧被排除
    # （例：他打 4 ⇒ 1/7 筋；打 1 ⇒ 4 半筋）
    f = 1.0
    lo_suji = (v - 3) in own_vals and (v - 3) >= 1
    hi_suji = (v + 3) in own_vals and (v + 3) <= 9
    if lo_suji and hi_suji:
        f *= 0.30          # 双侧筋：两面完全排除，只剩嵌张/双碰/单骑
    elif lo_suji or hi_suji:
        f *= 0.55          # 单侧筋：一半的两面被打掉
    # 半筋（他打过 1 或 9 ⇒ 4/6 的边张侧被排除）—— 轻微折减
    if v == 4 and 1 in own_vals:
        f *= 0.90
    if v == 6 and 9 in own_vals:
        f *= 0.90
    return f


def wall_factor(tile_kind, rem):
    """似然 L2：壁（其余 3 张的位置决定了形状可不可能）。

    这里只做"剩余张数"的自然折减 —— 剩余越少，对手持有/等它的可能越低。
    严格的壁（相邻 4 张全见）由 suji_factor 之外的 rem 直接体现：
    若 v-1 或 v+1 剩余为 0，则两侧顺子都做不出来。
    """
    s, v = tile_kind
    n = rem.get(tile_kind, 0)
    if n <= 0:
        return 0.0
    f = n / 4.0
    if s != 'honor':
        left = rem.get((s, v - 1), 0) if v - 1 >= 1 else 0
        right = rem.get((s, v + 1), 0) if v + 1 <= 9 else 0
        # 一侧彻底没有 ⇒ 那一侧的两面/嵌张不可能
        if left == 0 and right == 0:
            f *= 0.25
        elif left == 0 or right == 0:
            f *= 0.70
    return f


def bayes_wait_prob(g, prof, my_pos):
    """返回 {kind: P(他听这张)}，已归一化（Σ=1）。

    这就是"对手持牌/待牌概率"的闭式估计 —— 不采样，34 次乘加即可。
    """
    rem = remaining_counts(g, my_pos)
    raw = {}
    for k in ALL:
        p0 = shape_prior(k, rem)
        if p0 <= 0:
            raw[k] = 0.0
            continue
        raw[k] = p0 * suji_factor(k, prof) * wall_factor(k, rem)
    tot = sum(raw.values())
    if tot <= 0:
        return {k: 0.0 for k in ALL}, rem
    return {k: v / tot for k, v in raw.items()}, rem


def bayes_danger(g, tile, prof, my_pos):
    """0~10 危险度（与 _danger_against 同量纲，便于直接替换/对比）。"""
    post, rem = bayes_wait_prob(g, prof, my_pos)
    k = (tile.suit, tile.value if tile.value else 5)
    p = post.get(k, 0.0)
    # 与 MC 路径同一个映射：P(荣和) ≈ min(0.32, p_cond × bias) × 33
    # 立直者 t_rate=1（必听），所以 p_cond 就是 p。
    bias = GUI._mc_bias(tile)
    return max(0, min(10, int(round(min(0.32, p * bias) * 33.0)))), p


# ======================================================================
# 验证
# ======================================================================
def spearman(a, b):
    """两个 dict 的 Spearman 秩相关（并列取平均秩）。"""
    keys = [k for k in a if k in b]
    if len(keys) < 3:
        return None

    def _ranks(d):
        srt = sorted(keys, key=lambda k: -d[k])
        out, i = {}, 0
        while i < len(srt):
            j = i
            while j + 1 < len(srt) and abs(d[srt[j + 1]] - d[srt[i]]) < 1e-12:
                j += 1
            r = (i + j) / 2.0
            for k in srt[i:j + 1]:
                out[k] = r
            i = j + 1
        return out

    ra, rb = _ranks(a), _ranks(b)
    n = len(keys)
    ma = sum(ra.values()) / n
    mb = sum(rb.values()) / n
    num = sum((ra[k] - ma) * (rb[k] - mb) for k in keys)
    da = math.sqrt(sum((ra[k] - ma) ** 2 for k in keys))
    db = math.sqrt(sum((rb[k] - mb) ** 2 for k in keys))
    if da <= 0 or db <= 0:
        return None
    return num / (da * db)


def main():
    import glob
    files = sorted(glob.glob(os.path.join(ROOT, 'logs', 'replay_202610*.json')))
    print('回放文件 %d 个' % len(files))

    ok_b1 = 0
    bad_b1 = []
    # B2：立直家实际荣和 → 贝叶斯排序里的名次
    b2 = []          # (rank_bayes, rank_mc, n_kinds)
    # B3：贝叶斯 vs MC 的 Spearman
    b3 = []

    for f in files:
        try:
            rounds = H.parse_rounds(f, want=('warn', 'mine', 'ron'))
        except Exception:
            continue
        for rd in rounds:
            # ---- B1：所有立直快照都能算 ----
            for o in rd.obs:
                if o.get('kind') != 'warn':
                    continue
                snap = o['snap']
                if not (snap.get('riichi') or set()):
                    continue
                try:
                    g = H.build_engine(snap)
                    my_pos = g.turn_manager.get_my_position()
                except Exception as e:
                    bad_b1.append(('build', repr(e)))
                    continue
                for pos in snap['riichi']:
                    try:
                        prof = g._read_opponent_profile(pos)
                        post, rem = bayes_wait_prob(g, prof, my_pos)
                    except Exception as e:
                        bad_b1.append(('bayes', repr(e)))
                        continue
                    if abs(sum(post.values()) - 1.0) > 1e-6 or len(post) != 34:
                        bad_b1.append(('norm', sum(post.values()), len(post)))
                    ok_b1 += 1
    print('B1 立直快照×家 = %d, 异常 %d' % (ok_b1, len(bad_b1)))
    for b in bad_b1[:5]:
        print('   ', b)

    # ---- B2/B3：正面对账 ----
    n_ron_riichi = 0
    n_skip = 0
    for f in files:
        try:
            rounds = H.parse_rounds(f, want=('warn', 'mine', 'ron'))
        except Exception:
            continue
        for rd in rounds:
            for o in rd.obs:
                if o.get('kind') != 'ron':
                    continue
                if o.get('is_tsumo'):
                    continue
                winner_abs = o.get('winner')
                if winner_abs is None or winner_abs == rd.my_seat:
                    continue
                snap = o['snap']
                riichi = snap.get('riichi') or set()
                if winner_abs not in riichi:
                    continue          # 只检验立直家（贝叶斯的主场）
                n_ron_riichi += 1
                try:
                    g = H.build_engine(snap)
                    my_pos = g.turn_manager.get_my_position()
                    wpos = rd.pos_of(winner_abs)
                    prof = g._read_opponent_profile(wpos)
                    post, rem = bayes_wait_prob(g, prof, my_pos)
                except Exception:
                    n_skip += 1
                    continue
                wt = o['tile']
                wk = (wt.suit, wt.value if wt.value else 5)
                # 贝叶斯名次
                bw = post.get(wk, 0.0)
                rk_b = 1 + sum(1 for v in post.values() if v > bw)
                # MC 名次（同快照，强制重算）
                try:
                    g2 = H.build_engine(snap)
                    g2._mc_get_tables(force=True)
                    kc = g2._get_known_used_counter(my_pos)
                    prof2 = g2._read_opponent_profile(wpos)
                    mc = {}
                    for t in H._all_kinds(g2):
                        mc[(t.suit, t.value if t.value else 5)] = \
                            g2._danger_against(t, prof2, kc)
                    mw = mc.get(wk, 0)
                    rk_m = 1 + sum(1 for v in mc.values() if v > mw)
                except Exception:
                    rk_m = None
                b2.append((rk_b, rk_m))
                # B3：两套概率的秩相关
                try:
                    g3 = H.build_engine(snap)
                    g3._mc_get_tables(force=True)
                    tab = (g3._mc_cache.get('tables') or {}).get(wpos) or {}
                    pron = tab.get('p_ron') or {}
                    if pron:
                        rho = spearman(post, pron)
                        if rho is not None:
                            b3.append(rho)
                except Exception:
                    pass

    print()
    print('B2 立直家荣和事件 = %d（跳过 %d）' % (n_ron_riichi, n_skip))
    if b2:
        n = len(b2)
        for k in (1, 3, 5):
            hb = sum(1 for r, _ in b2 if 1 <= r <= k) / float(n)
            hm = sum(1 for _, r in b2 if r and 1 <= r <= k) / float(n)
            print('   Top-%d  贝叶斯 %.1f%%   MC %.1f%%   (随机 %.1f%%)'
                  % (k, hb * 100, hm * 100, 100.0 * k / 34))
        avg_b = sum(r for r, _ in b2) / float(n)
        mcv = [r for _, r in b2 if r]
        avg_m = sum(mcv) / float(len(mcv)) if mcv else 0
        print('   平均名次 贝叶斯 %.1f  MC %.1f  (随机 17.5)' % (avg_b, avg_m))
    print()
    if b3:
        print('B3 贝叶斯 vs MC 秩相关: n=%d 平均 rho=%.3f'
              % (len(b3), sum(b3) / len(b3)))
    else:
        print('B3 无样本')


if __name__ == '__main__':
    main()
