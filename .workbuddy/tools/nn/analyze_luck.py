# -*- coding: utf-8 -*-
"""能不能给「摸牌运气」打分，然后在同分下比胜率？

★★ 用户的问题 ★★
「以放铳率低为奖励，但麻将局里有摸牌运气成分，那能不能对摸牌进行评分，
  看怎么在同评分下的胜率提高」

这是标准的**控制变量法**。要回答它需要三步：
  1. 摸牌运气能不能量化成一个分？
  2. 这个分能解释多少结果方差？（解释不了的部分才是"真本事"的空间）
  3. 控制了它之后，决策质量与结果的关联会不会浮现出来？（ANCOVA 偏相关）

★★ 为什么之前的「无信号」可能是运气掩盖的 ★★
之前测的是**无条件**相关：420 局 r=−0.0155 p=0.75。
如果摸牌运气解释 60% 的结果方差，那剩下 40% 里的小效应会被压得测不出来。
控制运气 = 把这 60% 从分母里拿掉。这是用户的直觉里最有价值的一点。

★★ 运气分怎么取（三个口径，互相验证）★★
  luck_q   首个决策点 Mortal 的 max Q —— Mortal 对这个局面「我值多少点」的判断，
           天然综合了手牌质量、宝牌、巡目、场况。这是最权威的口径。
  luck_sh  首个决策点的最小向听数（φ.shanten）
  luck_uk  首个决策点的最大进张数（φ.ukeire_abs）

★★ 标签 ★★
从 mjai 的 hora 事件读，已验证可靠：412 局里 和牌 99 / 放铳 48 / 他家互和 219 / 流局 46
（和牌率 24.0%、放铳率 11.7%，与麻将常识一致）。

注意：logs/ev_baseline.json 里那份「向听×巡目」和率表不能用 ——
它算出来的整体和率只有 2.11%，而 0 向听（听牌）的局和率也才 3.7%，
明显是 kyoku_labels 的标签对错了。本脚本用 mjai 直接读，不复用那份。

输出 logs/luck_score.json
"""
import glob
import io
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
MJAI_DIR = os.path.join(ROOT, 'logs', 'mjai')
REVIEW = os.path.join(ROOT, 'logs', 'engine_review_best.json')
OUT = os.path.join(ROOT, 'logs', 'luck_score.json')

sys.path.insert(0, HERE)
from replay_export import detect_layout, iter_game_events  # noqa: E402


def pearson(x, y):
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    if len(x) < 3:
        return float('nan')
    x = x - x.mean()
    y = y - y.mean()
    sx, sy = np.sqrt((x * x).sum()), np.sqrt((y * y).sum())
    if sx < 1e-12 or sy < 1e-12:
        return float('nan')
    return float((x * y).sum() / (sx * sy))


def rankdata(v):
    v = np.asarray(v, dtype=np.float64)
    order = np.argsort(v, kind='mergesort')
    r = np.empty(len(v))
    r[order] = np.arange(1, len(v) + 1)
    s = v[order]
    i, n = 0, len(v)
    while i < n:
        j = i
        while j + 1 < n and s[j + 1] == s[i]:
            j += 1
        if j > i:
            r[order[i:j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return r


def spearman(x, y):
    return pearson(rankdata(x), rankdata(y))


def partial_spearman(x, y, z):
    """控制 z 之后 x 与 y 的偏相关（Spearman 版，用秩做）。"""
    rx, ry, rz = rankdata(x), rankdata(y), rankdata(z)
    rxy, rxz, ryz = pearson(rx, ry), pearson(rx, rz), pearson(ry, rz)
    den = (1 - rxz ** 2) * (1 - ryz ** 2)
    if den <= 1e-12:
        return float('nan')
    return float((rxy - rxz * ryz) / math.sqrt(den))


def t_of_r(r, n, k=1):
    """相关系数的 t 值；k=控制变量个数（偏相关时自由度减 k）。"""
    df = n - 2 - k
    if df <= 0 or abs(r) >= 1:
        return float('nan'), float('nan')
    t = r * math.sqrt(df / (1 - r * r))
    p = math.erfc(abs(t) / math.sqrt(2.0))
    return float(t), float(p)


def perm_test_partial(x, y, z, obs, n_iter=4000, seed=20261028):
    """置换检验：打乱 x，重算偏相关，得到经验 p。

    ★为什么必须做这个★
    n≈380 时偏相关 p=0.04 只是"勉强显著"，正态近似在边界上不可靠。
    置换检验不假设分布，是这里唯一能信的判据。
    """
    rng = np.random.default_rng(seed)
    cnt = 0
    xa = np.asarray(x, dtype=np.float64)
    for _ in range(n_iter):
        r = partial_spearman(rng.permutation(xa), y, z)
        if r == r and abs(r) >= abs(obs):
            cnt += 1
    return (cnt + 1) / (n_iter + 1)


# ---------------------------------------------------------------- 向听
_MAIN = {'mod': None, 'G': None}


def load_main():
    if _MAIN['mod'] is not None:
        return _MAIN['mod'], _MAIN['G']
    import importlib.util
    src = os.path.join(ROOT, '日麻记牌器增强版.py')
    if not os.path.exists(src):
        return None, None
    spec = importlib.util.spec_from_file_location('mj_luck', src)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['mj_luck'] = mod
    spec.loader.exec_module(mod)
    mod.auto_diag = lambda *a, **k: None
    _MAIN['mod'] = mod
    _MAIN['G'] = mod.CompleteMahjongRecordEnhancedGUI
    return mod, _MAIN['G']


def shanten_of_hand(cn, T):
    """probe 里的手牌串 '1m1p1p2m...' → 精确向听。取不到返回 None。"""
    HON = {'E': 1, 'S': 2, 'W': 3, 'N': 4, 'P': 5, 'F': 6, 'C': 7}
    SUIT = {'m': 'man', 'p': 'pin', 's': 'sou'}
    tiles = []
    i = 0
    while i < len(cn):
        ch = cn[i]
        if ch in HON:
            tiles.append(T('honor', HON[ch]))
            i += 1
        elif i + 1 < len(cn) and cn[i + 1] in SUIT:
            tiles.append(T(SUIT[cn[i + 1]], int(ch)))
            i += 2
        else:
            return None
    if len(tiles) not in (13, 14):
        return None
    try:
        mod, G = load_main()
        if G is None:
            return None
        inst = G.__new__(G)
        return inst._calculate_shanten_exact(tiles)
    except Exception:
        return None


# ---------------------------------------------------------------- 宝牌
_HON_NEXT = {'E': 'S', 'S': 'W', 'W': 'N', 'N': 'E',
             'P': 'F', 'F': 'C', 'C': 'P'}
_SUIT_OF = {'m': 'm', 'p': 'p', 's': 's'}


def next_tile(code):
    """mjai 码 → 宝牌指示牌对应的实际宝牌。'4m'→'5m'，'9m'→'1m'，'N'→'E'。"""
    if not code:
        return None
    c = code.replace('r', '')
    if c in _HON_NEXT:
        return _HON_NEXT[c]
    if len(c) >= 2 and c[-1] in _SUIT_OF and c[:-1].isdigit():
        v = int(c[:-1])
        return '%d%s' % (v % 9 + 1, c[-1])
    return None


def dora_count(hand_cn, marker):
    """手牌里有几张宝牌。

    probe 的手牌串形如 '1m1p1p2m4m5s6p6p7p8m8mCEP'（无赤宝标记），
    所以只数普通宝牌。
    """
    if not hand_cn or not marker:
        return None
    d = next_tile(marker)
    if not d:
        return None
    HON = {'E', 'S', 'W', 'N', 'P', 'F', 'C'}
    SUIT = {'m', 'p', 's'}
    cnt = 0
    i = 0
    while i < len(hand_cn):
        ch = hand_cn[i]
        if ch in HON:
            code = ch
            i += 1
        elif i + 1 < len(hand_cn) and hand_cn[i + 1] in SUIT:
            code = hand_cn[i:i + 2]
            i += 2
        else:
            return None
        if code == d:
            cnt += 1
    return cnt


def scan_game(path, rec):
    """返回 (luck 三元组, skill, outcome)。

    luck 用「首个决策点」的局面价值；skill 用整局平均 Q 损失。
    """
    pos_map, my = detect_layout(path, rec)
    per_ev = {}
    for r in rec:
        if r.get('seat') is None:
            continue
        if int(r['trigger_actor']) != int(r['seat']):
            continue
        cs = [c for c in (r.get('candidates') or [])
              if c.get('type') == 'dahai' and c.get('pai')]
        if len(cs) < 2:
            continue
        ev_i = pos_map.get(int(r['idx']))
        if ev_i is None:
            continue
        per_ev[ev_i] = cs

    decs = []      # 按时间顺序的决策
    lab = {'agari': False, 'houjuu': False, 'any_hora': False}
    dahai_i = -1
    n_mine = 0
    for ev in iter_game_events(path):
        t = ev.get('type')
        if t == 'start_kyoku':
            dahai_i = -1
            continue
        if t == 'dahai':
            dahai_i += 1
            if int(ev.get('actor', -1)) != my:
                continue
            pai = ev.get('pai')
            n_mine += 1
            cs = per_ev.get(dahai_i)
            if not cs or not pai:
                continue
            qm = {c['pai']: float(c.get('q') or 0.0) for c in cs}
            if pai not in qm:
                continue
            phi = [c.get('phi') or {} for c in cs]
            decs.append({
                'ord': n_mine,
                'q_best': max(qm.values()),
                'regret': max(qm.values()) - qm[pai],
                # 手牌质量：取所有候选里最好的那个（= 当前手牌的真实状态）
                'shanten': min(float(p.get('shanten', 9)) for p in phi),
                'ukeire': max(float(p.get('ukeire_abs', 0)) for p in phi),
            })
            continue
        if t == 'hora':
            a, tg = int(ev.get('actor', -1)), int(ev.get('target', -1))
            lab['any_hora'] = True
            if a == my:
                lab['agari'] = True
            elif tg == my:
                lab['houjuu'] = True
            break
        if t == 'ryukyoku':
            break
    if len(decs) < 2:
        return None
    first = decs[0]
    luck = {'q': first['q_best'], 'shanten': first['shanten'],
            'ukeire': first['ukeire']}
    skill = float(np.mean([d['regret'] for d in decs]))
    return luck, skill, lab, len(decs)


def bin_report(name, luck, y, nb=5):
    """按 luck 分位数分箱，报每箱的结果率。"""
    order = np.argsort(luck)
    chunks = np.array_split(order, nb)
    print('\n  按 %s 分 %d 箱：' % (name, nb))
    print('    %-18s %6s %8s %8s' % ('区间', 'n', '和牌率', '放铳率'))
    rates = []
    for ci, idx in enumerate(chunks):
        if len(idx) == 0:
            continue
        lo, hi = luck[idx].min(), luck[idx].max()
        ag = np.mean([y[i]['agari'] for i in idx])
        hj = np.mean([y[i]['houjuu'] for i in idx])
        rates.append((np.mean(idx), ag, hj, len(idx)))
        print('    [%+7.2f,%+7.2f] %6d %7.1f%% %7.1f%%'
              % (lo, hi, len(idx), 100 * ag, 100 * hj))
    return rates


def r2_binary(luck, yv, nb=5):
    """把 luck 分箱当预测器，算它对 0/1 结果的解释比例（层间/总方差）。"""
    order = np.argsort(luck)
    chunks = np.array_split(order, nb)
    n = len(yv)
    gm = yv.mean()
    between = sum(len(c) * (yv[c].mean() - gm) ** 2 for c in chunks if len(c))
    total = ((yv - gm) ** 2).sum()
    return float(between / total) if total > 0 else float('nan')


def main():
    rev = json.load(io.open(REVIEW, encoding='utf-8'))
    files = sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson')))

    # 从 probe 拿「首个决策点的手牌」，算精确向听当配牌质量分
    probe = {}
    ppath = os.path.join(ROOT, '.workbuddy', 'tmp', 'probe_b440_v3.json')
    if os.path.exists(ppath):
        probe = json.load(io.open(ppath, encoding='utf-8'))
        print('probe 载入 %d 局' % len(probe))

    rows = []
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        rec = rev.get(name)
        if not rec:
            continue
        try:
            got = scan_game(path, rec)
        except Exception:
            continue
        if not got:
            continue
        luck, skill, lab, nd = got
        rows.append({'name': name, 'luck': luck, 'skill': skill,
                     'lab': lab, 'nd': nd})

    n = len(rows)
    print('可用 %d 局（每局都有首决策局面价值 + 整局平均 Q 损失）' % n)
    print('  和牌 %d (%.1f%%) / 放铳 %d (%.1f%%) / 无和牌 %d'
          % (sum(r['lab']['agari'] for r in rows),
             100.0 * sum(r['lab']['agari'] for r in rows) / n,
             sum(r['lab']['houjuu'] for r in rows),
             100.0 * sum(r['lab']['houjuu'] for r in rows) / n,
             sum(1 for r in rows if not r['lab']['any_hora'])))

    lq = np.array([r['luck']['q'] for r in rows])
    lu = np.array([r['luck']['ukeire'] for r in rows])
    sk = np.array([r['skill'] for r in rows])
    ag = np.array([1.0 if r['lab']['agari'] else 0.0 for r in rows])
    hj = np.array([1.0 if r['lab']['houjuu'] else 0.0 for r in rows])

    # 配牌向听（从 probe）
    ls = np.full(n, np.nan)
    if probe:
        T = None
        try:
            _mod, _G = load_main()
            if _mod is not None:
                T = _mod.MahjongTile
        except Exception:
            T = None
        if T is not None:
            hit = 0
            for i, r in enumerate(rows):
                recs = probe.get(r['name']) or []
                if not recs:
                    continue
                best = min(recs, key=lambda x: int(x.get('junme') or 99))
                st = shanten_of_hand(best.get('hand') or '', T)
                if st is not None:
                    ls[i] = st
                    hit += 1
            print('  配牌向听可算 %d/%d 局' % (hit, n))
    # 宝牌数（配牌里有几张宝）
    dora = np.full(n, np.nan)
    if probe:
        marker_of = {}
        for path in files:
            nm = os.path.splitext(os.path.basename(path))[0]
            for ev in iter_game_events(path):
                if ev.get('type') == 'start_kyoku':
                    marker_of[nm] = ev.get('dora_marker')
                    break
        for i, r in enumerate(rows):
            recs = probe.get(r['name']) or []
            if not recs:
                continue
            best = min(recs, key=lambda x: int(x.get('junme') or 99))
            dc = dora_count(best.get('hand') or '', marker_of.get(r['name']))
            if dc is not None:
                dora[i] = dc
        print('  配牌宝牌数可算 %d/%d 局（均值 %.2f 张）'
              % (int(np.isfinite(dora).sum()), n,
                 float(np.nanmean(dora)) if np.isfinite(dora).any() else -1))
    has_ls = int(np.isfinite(ls).sum())

    res = {'n_games': n}

    # ---------------- 1. 运气分能不能解释结果 ----------------
    print('\n' + '=' * 66)
    print('一、摸牌运气分能解释多少结果方差')
    print('=' * 66)
    cands = [('luck_q（Mortal 首决策 max Q）', lq),
             ('luck_ukeire（首决策最大进张）', lu)]
    if has_ls > 50:
        cands.insert(1, ('luck_shanten（配牌精确向听）', ls))
    for nm, lv in cands:
        ok = np.isfinite(lv)
        if ok.sum() < 50:
            print('\n  %s —— 样本不足，跳过' % nm)
            continue
        r_ag = spearman(lv[ok], ag[ok])
        r_hj = spearman(lv[ok], hj[ok])
        t_ag, p_ag = t_of_r(r_ag, int(ok.sum()))
        t_hj, p_hj = t_of_r(r_hj, int(ok.sum()))
        print('\n  %s  (n=%d)' % (nm, ok.sum()))
        print('    与和牌  Spearman=%+.4f  t=%+.2f  p=%.4g  %s'
              % (r_ag, t_ag, p_ag, '显著' if p_ag < 0.05 else '不显著'))
        print('    与放铳  Spearman=%+.4f  t=%+.2f  p=%.4g  %s'
              % (r_hj, t_hj, p_hj, '显著' if p_hj < 0.05 else '不显著'))
        res['corr_' + nm.split('（')[0]] = {
            'agari': r_ag, 'houjuu': r_hj,
            't_agari': t_ag, 'p_agari': p_ag, 'n': int(ok.sum())}

    # 分箱看单调性
    bin_report('luck_q', lq, [r['lab'] for r in rows])
    if has_ls > 50:
        ok = np.isfinite(ls)
        sub = [rows[i]['lab'] for i in range(n) if ok[i]]
        bin_report('luck_shanten', ls[ok], sub)

    r2_ag = r2_binary(lq, ag)
    r2_hj = r2_binary(lq, hj)
    print('\n  分箱解释比例 R²（luck_q）：')
    print('    和牌  %.3f' % r2_ag)
    print('    放铳  %.3f' % r2_hj)
    if has_ls > 50:
        ok = np.isfinite(ls)
        print('  分箱解释比例 R²（luck_shanten）：和牌 %.3f'
              % r2_binary(ls[ok], ag[ok]))
    res['r2'] = {'agari_q': r2_ag, 'houjuu_q': r2_hj}

    # ---------------- 1b. 复合摸牌评分：向听 + 宝牌 ----------------
    print('\n' + '-' * 66)
    print('1b. 复合摸牌评分 = 配牌向听 + 宝牌数')
    print('-' * 66)
    ok = np.isfinite(ls) & np.isfinite(dora)
    if ok.sum() >= 80:
        X = np.column_stack([np.ones(ok.sum()), -ls[ok], dora[ok]])
        y = ag[ok]
        # 最小二乘拟合权重（3 个参数，n≈380，不至于过拟合）
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        pred = X @ coef
        ss_res = ((y - pred) ** 2).sum()
        ss_tot = ((y - y.mean()) ** 2).sum()
        r2_fit = 1 - ss_res / ss_tot if ss_tot > 0 else float('nan')
        print('\n  拟合 agari ~ 1 + (−向听) + 宝牌数   n=%d' % ok.sum())
        print('    权重：向听 %+.4f /张   宝牌 %+.4f /张'
              % (coef[1], coef[2]))
        print('    R² = %.4f   （单用向听分箱 R² = %.4f）'
              % (r2_fit, r2_binary(ls[ok], y)))
        # 复合评分的分箱表
        order2 = np.argsort(-pred)
        chunks2 = np.array_split(order2, 5)
        print('\n    复合评分分 5 箱：')
        print('      %-22s %6s %8s %8s' % ('向听/宝牌范围', 'n', '和牌率', '放铳率'))
        for c in chunks2:
            if len(c) == 0:
                continue
            print('      %d~%d向听 / %d~%d宝     %6d %7.1f%% %7.1f%%'
                  % (int(ls[ok][c].min()), int(ls[ok][c].max()),
                     int(dora[ok][c].min()), int(dora[ok][c].max()),
                     len(c), 100 * y[c].mean(),
                     100 * hj[ok][c].mean()))
        res['composite'] = {'coef_shanten': float(coef[1]),
                            'coef_dora': float(coef[2]),
                            'r2': float(r2_fit), 'n': int(ok.sum())}
    else:
        print('  宝牌数样本不足（%d），跳过' % int(ok.sum()))

    # ---------------- 2. 控制运气后，决策质量有没有信号 ----------------
    print('\n' + '=' * 66)
    print('二、控制摸牌运气后，决策质量与结果的关联')
    print('=' * 66)
    print('\n  （skill = 整局平均 Q 损失，越小越好；偏相关为负 = Q 损失小则和牌多）')

    for nm, lv in (('不控制', None), ('控制 luck_q', lq),
                   ('控制 luck_shanten', ls if has_ls > 50 else None)):
        if lv is None and nm != '不控制':
            continue
        for tgt, tv in (('和牌', ag), ('放铳', hj)):
            if lv is None:
                ok = np.ones(n, dtype=bool)
                r = spearman(sk, tv)
                t, p = t_of_r(r, n, k=0)
            else:
                ok = np.isfinite(lv)
                r = partial_spearman(sk[ok], tv[ok], lv[ok])
                t, p = t_of_r(r, int(ok.sum()), k=1)
            mark = '★显著★' if p < 0.05 else ''
            print('    %-18s skill~%-4s 偏r=%+.4f  t=%+.2f  p=%.4g  %s'
                  % (nm, tgt, r, t, p, mark))
            res['partial_%s_%s' % (nm, tgt)] = {'r': r, 't': t, 'p': p}

    # ---------------- 2b. 置换检验（边界显著必须验） ----------------
    print('\n  ★ 置换检验（4000 次，不假设分布）★')
    for nm, lv in (('不控制', None), ('控制 luck_q', lq)):
        if lv is None:
            obs = spearman(sk, ag)
            # 打乱 skill 重算普通相关
            rng = np.random.default_rng(20261028)
            cnt = 0
            for _ in range(4000):
                if abs(spearman(rng.permutation(sk), ag)) >= abs(obs):
                    cnt += 1
            pp = (cnt + 1) / 4001.0
        else:
            ok = np.isfinite(lv)
            obs = partial_spearman(sk[ok], ag[ok], lv[ok])
            pp = perm_test_partial(sk[ok], ag[ok], lv[ok], obs)
        print('    %-14s skill~和牌 观测 r=%+.4f  置换 p=%.4f  %s'
              % (nm, obs, pp, '★显著★' if pp < 0.05 else '不显著'))
        res['perm_%s_agari' % nm] = {'r': obs, 'p_perm': pp}

    # ---------------- 3. 层内配对：同运气下，决策好的是否赢得更多 ----------------
    print('\n' + '=' * 66)
    print('三、同运气层内：决策好的局是否赢得更多')
    print('=' * 66)
    print('\n  做法：按 luck_q 分 3 档，每档内按 skill 中位数切成「好/差」两半，')
    print('        比和牌率。这是「同评分下比胜率」的直接实现。')
    order = np.argsort(lq)
    chunks = np.array_split(order, 3)
    tot_good = tot_bad = 0
    win_good = win_bad = 0
    print('\n    %-10s %6s %10s %10s %10s'
          % ('档', 'n', '决策好和率', '决策差和率', '差'))
    for ci, idx in enumerate(chunks):
        if len(idx) < 8:
            continue
        s = sk[idx]
        med = np.median(s)
        good = idx[s <= med]
        bad = idx[s > med]
        wg = ag[good].mean() if len(good) else float('nan')
        wb = ag[bad].mean() if len(bad) else float('nan')
        tot_good += len(good)
        tot_bad += len(bad)
        win_good += ag[good].sum()
        win_bad += ag[bad].sum()
        print('    档%d        %6d %9.1f%% %9.1f%% %+9.1fpt'
              % (ci + 1, len(idx), 100 * wg, 100 * wb, 100 * (wg - wb)))
    wg = win_good / max(1, tot_good)
    wb = win_bad / max(1, tot_bad)
    print('    %-10s %6d %9.1f%% %9.1f%% %+9.1fpt'
          % ('合计', tot_good + tot_bad, 100 * wg, 100 * wb, 100 * (wg - wb)))
    se = math.sqrt(wg * (1 - wg) / max(1, tot_good) + wb * (1 - wb) / max(1, tot_bad))
    z = (wg - wb) / se if se > 0 else float('nan')
    print('\n    合并后 z=%+.2f  （|z|>1.96 才算显著）' % z)
    res['strata'] = {'n_good': tot_good, 'n_bad': tot_bad,
                     'win_good': wg, 'win_bad': wb, 'z': z}

    # ---------------- 4. 功效：控制运气能省多少局 ----------------
    print('\n' + '=' * 66)
    print('四、控制摸牌运气能省多少局')
    print('=' * 66)
    p0 = ag.mean()
    base_n = 2.80 ** 2 * p0 * (1 - p0) / (0.05 ** 2)
    print('\n  和牌率基线 %.1f%%' % (100 * p0))
    for r2 in (0.0, r2_ag, 0.2, 0.6):
        n_need = base_n * (1 - r2)
        print('    控制 R²=%.2f → 检测 +5pt 需要 %5.0f 局（不控制 %5.0f 局，省 %.0f%%）'
              % (r2, n_need, base_n, 100 * r2))
    res['power'] = {'p0': float(p0), 'r2_agari_q': r2_ag,
                    'base_n': float(base_n)}

    json.dump(res, io.open(OUT, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
