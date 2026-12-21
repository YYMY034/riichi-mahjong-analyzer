# -*- coding: utf-8 -*-
"""audit_tenpai_outcome.py —— 和牌率拆解（和牌率是最后一个没被证伪的塌方点）

背景
----
r57.38 体检：和牌 **18/116 = 15.5%**（应 ~25%）、番数 2.78 vs 别家 3.97、
放铳 19%、自摸 4 vs 35。番数低、打点差**可能都只是"少和牌"的结果**
（少和牌 ⇒ 样本里剩下的都是小牌）。之前几轮判死的杠杆（构造期做役 / 阈值6 /
shanten_weight / w_big_yaku / 副露率 / 按 han_est 的打点缺口）都绕开了它。

要回答的六件事
--------------
  A. 结局分布：听牌之后输在哪一步。
  B. 听牌时活张数 → 和牌率（死听占比 / 平均活张）。
  C. 听的是幺九字还是中张（用户最初的怀疑）。
  E. ★别家舍牌牌种分布★ —— 直接检验"幺九字更容易被打出来"。
     这是全篇最干净的判据：不涉及我方和牌结局，没有删失。
  F. 牌种 × 活张 分层表 —— 控制活张后牌种还有没有独立效应。
  G. ★原始和牌率（分母 = 全部局数）★ —— 不经过"有听牌"这个筛子。
  H. 没听牌的局：最终最好向听是多少 ⇒ 是"我们慢"还是"别人先和了"。

★口径纪律（本文件踩过的坑都写在这里）★
  ① 向听/和牌判定**全部用引擎自己的** `_open_hand_shanten`
     （13 张=0 即听牌，加一张=-1 即和）—— 不复刻判据。
     （r57.61 的「81.5% vs 真 12.7%」就是复刻判据复刻错的。）
  ② **一个 mjson 文件里有多局**，必须 `start_kyoku` 时 flush 上一局。
     首版把汇总写在文件末尾 ⇒ 每盘只统计了最后一局。
  ③ 一局只记**第一次**听牌；后续听牌变化另算，避免同局重复计数。
  ④ 活张 = 4 − 我手里 − 公开可见（四家舍牌 + 所有副露 + 宝牌指示）。
     **不要再减 1** —— 和牌张本来就不在我手里（减 1 会把"单骑听 3 张"算成 2）。
  ⑤ ★杠的张数（r57.62 修正）★ 物理持牌 = 13 + 杠数，而
     物理持牌 = 暗手 + Σ(每组副露的**实际张数**)，所以
         need = 13 + 杠数 − Σ(len(meld.tiles))
     旧版写的是 `13 + 杠数 − 3×副露组数` —— 每有一组杠就多算 1 张，
     **所有带杠的局都被静默跳过**（旧版 128 次 skip 里大部分是这个）。
     加杠还要把碰升级成 4 张并把杠数 +1，旧版完全没跟。
  ⑥ 和牌率 CI 用 Wilson 区间，样本 15~20 的桶不靠点估计下结论。
"""
import glob
import importlib
import json
import math
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
MJAI = os.path.join(ROOT, 'logs', 'mjai')

HONOR = set('ESWNPFC')
_SUIT_MAP = {'m': 'man', 'p': 'pin', 's': 'sou'}
_HONOR_V = {'E': 1, 'S': 2, 'W': 3, 'N': 4, 'P': 5, 'F': 6, 'C': 7}

SUITS = ('man', 'pin', 'sou')
TILES = ([(s, v) for s in SUITS for v in range(1, 10)]
         + [('honor', v) for v in range(1, 8)])

LIVE_BUCKETS = ('0（死听）', '1-2', '3-4', '5-8', '9+')
KIND_BUCKETS = ('全幺九字', '全中张', '混合')
JUNME_BUCKETS = ('1-6 巡', '7-9 巡', '10-12 巡', '13+ 巡')


def tk(p):
    if p in HONOR:
        return ('honor', _HONOR_V[p])
    v = int(p[0])
    if v == 0:
        v = 5
    return (_SUIT_MAP[p[1]], v)


def is_yao(k):
    return k[0] == 'honor' or k[1] in (1, 9)


def bucket_live(n):
    if n <= 0:
        return '0（死听）'
    if n <= 2:
        return '1-2'
    if n <= 4:
        return '3-4'
    if n <= 8:
        return '5-8'
    return '9+'


def bucket_junme(j):
    if j <= 6:
        return '1-6 巡'
    if j <= 9:
        return '7-9 巡'
    if j <= 12:
        return '10-12 巡'
    return '13+ 巡'


def pct(a, b):
    return 100.0 * a / b if b else 0.0


def wilson(k, n, z=1.96):
    """Wilson 95% 区间，返回 (lo, hi) 百分比。"""
    if n <= 0:
        return (0.0, 0.0)
    p = float(k) / n
    d = 1.0 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4.0 * n * n))
    return (100.0 * (c - r) / d, 100.0 * (c + r) / d)


def pf(k, n):
    """k/n 带 Wilson 区间，格式化成字符串。"""
    lo, hi = wilson(k, n)
    return '%5.1f%%  [%4.1f-%4.1f]' % (pct(k, n), lo, hi)


N_YAO_KINDS = 13   # 幺九 + 字 共 13 种
N_MID_KINDS = 21   # 2~8 共 21 种


def analyze(path, st, g, T):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        lines = [json.loads(l) for l in f if l.strip()]

    S = {}

    def reset():
        S.clear()
        S.update({
            'me': None, 'cnt': Counter(), 'melds': [], 'visible': Counter(),
            'my_disc': Counter(), 'in_k': False, 'n_kan': 0,
            'tenpai': None, 'draws': 0, 'opp_reach': False,
            'outcome': None, 'bad_cnt': 0, 'riichi_final': False,
            'seen': False, 'min_sh': 9, 'n_disc': 0,
        })

    def concealed():
        out = []
        for (s, v), c in S['cnt'].items():
            for _ in range(c):
                out.append(T(s, v))
        return out

    def sh(hand_list):
        return g._open_hand_shanten(hand_list, S['melds'])

    def meld_need():
        tot = sum(m['n'] for m in S['melds'])
        return 13 + S['n_kan'] - tot

    def flush():
        """把一局的结果并进全局统计。**必须每局调用**。"""
        if not S.get('seen'):
            return
        st['kyoku'] += 1
        st['bad_cnt'] += S['bad_cnt']
        oc = S['outcome'] or '未知'
        st['oc_all'][oc] += 1
        if oc == '我和':
            st['won_all'] += 1
            if S['tenpai'] is None:
                st['win_no_tp'] += 1
        tp = S['tenpai']
        if tp is None:
            st['no_tp'] += 1
            st['no_tp_min_sh'][min(S['min_sh'], 8)] += 1
            st['no_tp_oc'][oc] += 1
            return
        st['tenpai'] += 1
        st['oc'][oc] += 1
        won = (oc == '我和')
        if won:
            st['won'] += 1
        st['live_sum'] += tp['live']
        st['kinds_sum'] += tp['n_wait_kinds']
        st['junme_sum'] += tp['junme']
        b = bucket_live(tp['live'])
        st['by_live'][b][0] += 1
        if won:
            st['by_live'][b][1] += 1
        kind = ('全幺九字' if tp['all_yao']
                else '全中张' if tp['all_mid'] else '混合')
        st['by_kind'][kind][0] += 1
        if won:
            st['by_kind'][kind][1] += 1
        st['cross'][(kind, b)][0] += 1
        if won:
            st['cross'][(kind, b)][1] += 1
        jb = bucket_junme(tp['junme'])
        st['by_junme'][jb][0] += 1
        if won:
            st['by_junme'][jb][1] += 1
        nk = min(tp['n_wait_kinds'], 3)
        st['by_nkind'][nk][0] += 1
        if won:
            st['by_nkind'][nk][1] += 1
        if tp['furiten']:
            st['furiten'] += 1
            if won:
                st['furiten_won'] += 1
        if S['riichi_final']:
            st['r_final'] += 1
            if won:
                st['r_won'] += 1
        if S['opp_reach']:
            st['opp_reach'] += 1
            if won:
                st['opp_reach_won'] += 1
        st['ndraw'].append(S['draws'])
        st['draws'] += S['draws']
        st['by_win_kind'][tp['win_kind']] += 1

    reset()
    for ev in lines:
        t = ev.get('type')
        if t == 'start_kyoku':
            flush()
            reset()
            for i, th in enumerate(ev.get('tehais') or []):
                if th and all(x != '?' for x in th):
                    S['me'] = i
                    S['cnt'] = Counter(tk(x) for x in th)
                    S['in_k'] = True
                    S['seen'] = True
                    break
            for d in (ev.get('dora_markers') or []):
                if d and d != '?':
                    S['visible'][tk(d)] += 1
            continue
        if S['me'] is None or not S['in_k']:
            continue

        me = S['me']
        if t == 'dahai':
            if ev.get('pai') in (None, '?'):
                continue
            pai = tk(ev.get('pai'))
            if ev.get('actor') == me:
                if S['cnt'].get(pai, 0) > 0:
                    S['cnt'][pai] -= 1
                    if S['cnt'][pai] <= 0:
                        del S['cnt'][pai]
                S['my_disc'][pai] += 1
                S['visible'][pai] += 1
                S['n_disc'] += 1
                hid = concealed()
                if len(hid) != meld_need():
                    S['bad_cnt'] += 1
                    continue
                try:
                    s0 = sh(hid)
                except Exception:
                    s0 = 9
                if s0 < S['min_sh']:
                    S['min_sh'] = s0
                if s0 == 0 and S['tenpai'] is None:
                    waits, live = [], 0
                    for k in TILES:
                        if S['cnt'].get(k, 0) >= 4:
                            continue
                        try:
                            if sh(hid + [T(k[0], k[1])]) != -1:
                                continue
                        except Exception:
                            continue
                        left = max(0, 4 - S['cnt'].get(k, 0)
                                   - S['visible'].get(k, 0))
                        waits.append((k, left))
                        live += left
                    S['tenpai'] = {
                        'junme': ev.get('junme') or S['n_disc'],
                        'n_wait_kinds': len(waits),
                        'live': live,
                        'all_yao': bool(waits) and all(
                            is_yao(k) for k, _ in waits),
                        'all_mid': bool(waits) and not any(
                            is_yao(k) for k, _ in waits),
                        'furiten': any(S['my_disc'].get(k, 0) > 0
                                       for k, _ in waits),
                        'n_meld': len(S['melds']),
                        'win_kind': '待定',
                    }
                continue
            # ---- 别家舍牌：直接检验"幺九字是否更容易被打出来" ----
            S['visible'][pai] += 1
            st['opp_disc'][is_yao(pai)] += 1
            continue

        if t == 'tsumo':
            if ev.get('actor') == me:
                p = ev.get('pai')
                if p and p != '?':
                    S['cnt'][tk(p)] += 1
                if S['tenpai'] is not None:
                    S['draws'] += 1
            continue
        if t == 'reach':
            if ev.get('actor') == me:
                S['riichi_final'] = True
            elif S['tenpai'] is not None:
                S['opp_reach'] = True
            continue
        if t in ('chi', 'pon', 'daiminkan', 'ankan'):
            consumed = [tk(c) for c in (ev.get('consumed') or [])]
            for c2 in consumed:
                S['visible'][c2] += 1
            called = None
            if ev.get('pai') not in (None, '?'):
                called = tk(ev.get('pai'))
                S['visible'][called] += 1
            if ev.get('actor') == me:
                tiles = list(consumed)
                if called is not None:
                    tiles.append(called)
                for c2 in consumed:
                    if S['cnt'].get(c2, 0) > 0:
                        S['cnt'][c2] -= 1
                        if S['cnt'][c2] <= 0:
                            del S['cnt'][c2]
                S['melds'].append({'type': t, 'n': len(tiles),
                                   'tiles': [T(a, b) for (a, b) in tiles]})
                if t in ('ankan', 'daiminkan'):
                    S['n_kan'] += 1
            continue
        if t == 'kakan':
            p = tk(ev.get('pai'))
            S['visible'][p] += 1
            if ev.get('actor') == me:
                if S['cnt'].get(p, 0) > 0:
                    S['cnt'][p] -= 1
                    if S['cnt'][p] <= 0:
                        del S['cnt'][p]
                # 把对应的碰升级成杠：张数 3→4、杠数 +1
                for m in S['melds']:
                    if m['type'] == 'pon' and any(
                            a.suit == p[0] and a.value == p[1]
                            for a in m['tiles']):
                        m['type'] = 'kakan'
                        m['n'] = 4
                        m['tiles'].append(T(p[0], p[1]))
                        break
                S['n_kan'] += 1
            continue
        if t == 'hora':
            if S['outcome'] is None:
                if ev.get('actor') == me:
                    S['outcome'] = '我和'
                    if S['tenpai'] is not None:
                        S['tenpai']['win_kind'] = (
                            '自摸' if ev.get('target') in (None, me) else '荣和')
                elif ev.get('target') == me:
                    S['outcome'] = '我放铳'
                else:
                    S['outcome'] = '别人先和'
            continue
        if t == 'ryukyoku':
            if S['outcome'] is None:
                S['outcome'] = '流局'
            S['in_k'] = False
            continue
        if t == 'end_kyoku':
            S['in_k'] = False
            continue

    flush()


def main():
    mod = importlib.import_module('日麻记牌器增强版')
    g = mod.CompleteMahjongRecordEnhancedGUI.__new__(
        mod.CompleteMahjongRecordEnhancedGUI)
    T = mod.MahjongTile

    st = {'oc': Counter(), 'oc_all': Counter(), 'by_win_kind': Counter(),
          'by_live': {}, 'by_kind': {}, 'by_junme': {}, 'by_nkind': {},
          'cross': {}, 'no_tp_oc': Counter(), 'no_tp_min_sh': Counter(),
          'ndraw': [], 'opp_disc': Counter()}
    for k in ('kyoku', 'tenpai', 'won', 'won_all', 'win_no_tp', 'no_tp',
              'furiten', 'furiten_won', 'draws', 'opp_reach', 'opp_reach_won',
              'r_final', 'r_won', 'live_sum', 'kinds_sum', 'junme_sum',
              'bad_cnt'):
        st[k] = 0
    for b in LIVE_BUCKETS:
        st['by_live'][b] = [0, 0]
    for k in KIND_BUCKETS:
        st['by_kind'][k] = [0, 0]
    for j in JUNME_BUCKETS:
        st['by_junme'][j] = [0, 0]
    for i in (1, 2, 3):
        st['by_nkind'][i] = [0, 0]
    for k in KIND_BUCKETS:
        for b in LIVE_BUCKETS:
            st['cross'][(k, b)] = [0, 0]

    files = sorted(glob.glob(os.path.join(MJAI, '*.mjson')))
    ok, bad = 0, 0
    for p in files:
        try:
            analyze(p, st, g, T)
            ok += 1
        except Exception as e:
            bad += 1
            if bad <= 3:
                print('[warn] %s : %s' % (os.path.basename(p), e))

    print('=' * 78)
    print('和牌率拆解 —— %d/%d 文件可解析' % (ok, len(files)))
    print('=' * 78)
    NG = st['kyoku']
    n = st['tenpai']
    if not n:
        print('没有听牌局？检查解析')
        return
    print('总局数 %d；张数口径不匹配跳过 %d 次（修正杠公式后应显著下降）'
          % (NG, st['bad_cnt']))
    print('')
    print('★G. 原始和牌率（分母 = 全部 %d 局）★' % NG)
    print('   我和 %d = %s' % (st['won_all'], pf(st['won_all'], NG)))
    print('   其中"没被听牌检测到就和了"= %d 局（检测漏）' % st['win_no_tp'])
    for k, v in st['oc_all'].most_common():
        print('   %-8s %5d  %5.1f%%' % (k, v, pct(v, NG)))
    print('')
    print('   有听牌的局 %d = %.1f%%' % (n, pct(n, NG)))
    print('   听牌→和牌转化 %d/%d = %s' % (st['won'], n, pf(st['won'], n)))
    print('   两段乘积：%.1f%% × %.1f%% = %.1f%%（准恒等 ⇔ 检测无漏）'
          % (pct(n, NG), pct(st['won'], n),
             pct(n, NG) * pct(st['won'], n) / 100.0))
    print('-' * 78)
    print('A. 结局分布（分母 = 有听牌的 %d 局）' % n)
    for k, v in st['oc'].most_common():
        print('   %-10s %5d  %5.1f%%' % (k, v, pct(v, n)))
    print('   和牌方式：%s' % '，'.join('%s %d' % (k, v)
                                    for k, v in st['by_win_kind'].most_common()))
    print('-' * 78)
    print('B. 按"听牌时活张数"分桶的和牌率')
    for b in LIVE_BUCKETS:
        t_, w_ = st['by_live'][b]
        if t_:
            print('   活张 %-8s %5d 局  和 %4d  = %s'
                  % (b, t_, w_, pf(w_, t_)))
    print('   平均活张 %.2f / 平均待牌种类 %.2f / 平均听牌巡目 %.2f'
          % (st['live_sum'] / float(n), st['kinds_sum'] / float(n),
             st['junme_sum'] / float(n)))
    print('-' * 78)
    print('C. 按"待牌牌种"分桶的和牌率（用户最初的怀疑）')
    for k in KIND_BUCKETS:
        t_, w_ = st['by_kind'][k]
        if t_:
            print('   %-8s %5d 局  和 %4d  = %s' % (k, t_, w_, pf(w_, t_)))
    print('-' * 78)
    print('E. ★别家舍牌牌种分布（无删失、最干净的判据）★')
    oy = st['opp_disc'][True]
    om = st['opp_disc'][False]
    tot = oy + om
    if tot:
        print('   别家舍牌共 %d 张：幺九字 %d (%.1f%%) / 中张 %d (%.1f%%)'
              % (tot, oy, pct(oy, tot), om, pct(om, tot)))
        print('   若均匀随机应 ≈ %.1f%% / %.1f%%（%d 种 vs %d 种）'
              % (pct(N_YAO_KINDS, N_YAO_KINDS + N_MID_KINDS),
                 pct(N_MID_KINDS, N_YAO_KINDS + N_MID_KINDS),
                 N_YAO_KINDS, N_MID_KINDS))
        print('   每种牌平均被舍次数：幺九字 %.3f / 中张 %.3f  ⇒ 比值 %.2fx'
              % (oy / float(N_YAO_KINDS), om / float(N_MID_KINDS),
                 (oy / float(N_YAO_KINDS)) / max(1e-9, om / float(N_MID_KINDS))))
        print('   ⇒ 比值 >1 表示"幺九字确实更容易被打出来"（用户的直觉）')
    print('-' * 78)
    print('F. 牌种 × 活张 交叉（控制活张后牌种还有独立效应吗）')
    hdr = '   %-8s' % '牌种'
    for b in LIVE_BUCKETS:
        hdr += '  %-16s' % b
    print(hdr)
    for k in KIND_BUCKETS:
        row = '   %-8s' % k
        for b in LIVE_BUCKETS:
            t_, w_ = st['cross'][(k, b)]
            row += '  %5d/%-10s' % (t_, ('%d %.0f%%' % (w_, pct(w_, t_)))
                                    if t_ else '-')
        print(row)
    print('-' * 78)
    print('D. 振听 / 立直 / 对手立直 / 巡目 / 待牌种类')
    print('   听牌时已振听      : %5d 局 %5.1f%%  和 %d = %s'
          % (st['furiten'], pct(st['furiten'], n), st['furiten_won'],
             pf(st['furiten_won'], st['furiten'])))
    print('   本局最终立直      : %5d 局 %5.1f%%  和 %d = %s'
          % (st['r_final'], pct(st['r_final'], n), st['r_won'],
             pf(st['r_won'], st['r_final'])))
    print('   听牌后对手立直    : %5d 局 %5.1f%%  和 %d = %s'
          % (st['opp_reach'], pct(st['opp_reach'], n), st['opp_reach_won'],
             pf(st['opp_reach_won'], st['opp_reach'])))
    print('   按首次听牌巡目：')
    for j in JUNME_BUCKETS:
        t_, w_ = st['by_junme'][j]
        if t_:
            print('     %-10s %5d 局  和 %4d = %s'
                  % (j, t_, w_, pf(w_, t_)))
    print('   按待牌种类数：')
    for i in (1, 2, 3):
        t_, w_ = st['by_nkind'][i]
        if t_:
            print('     %d 种%s  %5d 局  和 %4d = %s'
                  % (i, '' if i < 3 else '或更多', t_, w_, pf(w_, t_)))
    if st['ndraw']:
        d = sorted(st['ndraw'])
        print('   听牌后我方摸牌次数：均值 %.2f / 中位 %d / 0 次 %d 局(%.0f%%)'
              % (sum(d) / float(len(d)), d[len(d) // 2],
                 sum(1 for x in d if x == 0),
                 pct(sum(1 for x in d if x == 0), len(d))))
    print('-' * 78)
    print('H. 没听牌的 %d 局（%.1f%%）：最终最好向听是多少' % (st['no_tp'], pct(st['no_tp'], NG)))
    for shn in sorted(st['no_tp_min_sh']):
        c = st['no_tp_min_sh'][shn]
        print('   最好 %d 向听  %5d 局  %5.1f%%' % (shn, c, pct(c, st['no_tp'])))
    print('   这 %d 局的结局：%s' % (st['no_tp'], '，'.join(
        '%s %d' % (k, v) for k, v in st['no_tp_oc'].most_common())))
    print('=' * 78)


if __name__ == '__main__':
    main()
