# -*- coding: utf-8 -*-
"""② 摸牌运气评分：每张进张离手牌的距离。

★★ 用户的方案 ★★
「每张进张算离手牌里有的牌的距离，这样不就能算出评分吗，
  这样就能看真实运气分层下，4 向听以内的分层后各率怎么提高」

距离定义（牌理口径）：
    同花色     |v1 − v2|
    字牌相同   0
    其余       10（不同花色 / 字牌不同 / 字牌 vs 数牌）

所以距离 0 = 成对，1 = 嵌张/边张，2 = 两面，≥3 基本无用，10 = 完全无关。
每巡取「进张到 13 张手牌的最小距离」，整局平均 = 该局的摸牌运气分（越低越好运）。

★★ 但这里有一个必须先处理的内生性 ★★
「手牌」是决策的累积结果。打得差 → 手牌结构差 → 摸到的牌离手牌更远 →
②评分变差。于是②里混进了决策质量，**直接拿它当协变量会把 skill 的效应
控制掉**（over-control bias），得出「skill 无关」的假结论。

所以本脚本同时算两个版本：

  A. dist_cur   进张 vs **当前 13 张手牌**   ← 用户原意，最准，但内生
  B. dist_deal  进张 vs **配牌 13 张**       ← 外生（配牌随机），但粗糙

B 完全不受决策影响（配牌在第一次决策之前就定了），所以只有 B 能当干净的协变量。
A 用来验证 B 的结论是否一致 —— 若两者给出同样方向，说明内生性没坏事。

★★ 另外做中介分析 ★★
  skill → 手牌改善（②）→ 结果
控制①后是总效应；再控制②是直接效应；两者之差 = 经由手牌改善的间接效应。
这能回答「决策质量的收益有多少是通过牌效推进实现的」。

输出 logs/draw_luck.json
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
PROBE = os.path.join(ROOT, '.workbuddy', 'tmp', 'probe_b440_v3.json')
OUT = os.path.join(ROOT, 'logs', 'draw_luck.json')

sys.path.insert(0, HERE)
from replay_export import detect_layout, iter_game_events  # noqa: E402

HON = {'E': 1, 'S': 2, 'W': 3, 'N': 4, 'P': 5, 'F': 6, 'C': 7}
SUIT = {'m': 'man', 'p': 'pin', 's': 'sou'}


# ---------------------------------------------------------------- 牌
def parse_tiles(cn):
    """'1m1p2mCEP' → [('man',1),('pin',1),('man',2),('honor',3),...]"""
    out = []
    i = 0
    while i < len(cn):
        ch = cn[i]
        if ch in HON:
            out.append(('honor', HON[ch]))
            i += 1
        elif i + 1 < len(cn) and cn[i + 1] in SUIT:
            out.append((SUIT[cn[i + 1]], int(ch)))
            i += 2
        else:
            return None
    return out


def tdist(a, b):
    """牌理距离：0=相同，1=嵌张/边张，2=两面，≥3 无用，10=完全无关。"""
    if a == b:
        return 0
    if a[0] != b[0]:
        return 10
    return abs(a[1] - b[1])


def min_dist(t, hand):
    if not hand:
        return None
    return min(tdist(t, h) for h in hand)


# ---------------------------------------------------------------- 统计
def pearson(x, y):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    if len(x) < 3:
        return float('nan')
    x = x - x.mean()
    y = y - y.mean()
    sx, sy = np.sqrt((x * x).sum()), np.sqrt((y * y).sum())
    if sx < 1e-12 or sy < 1e-12:
        return float('nan')
    return float((x * y).sum() / (sx * sy))


def rankdata(v):
    v = np.asarray(v, float)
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


def partial_spearman(x, y, zs):
    """控制多个变量（zs 为 list）后的偏相关。"""
    rx, ry = rankdata(x), rankdata(y)
    Z = np.column_stack([np.ones(len(rx))] + [rankdata(z) for z in zs])
    # 分别对 rx, ry 回归掉 Z，取残差
    def resid(v):
        coef, *_ = np.linalg.lstsq(Z, v, rcond=None)
        return v - Z @ coef
    return pearson(resid(rx), resid(ry))


def t_of_r(r, n, k=0):
    df = n - 2 - k
    if df <= 0 or abs(r) >= 1:
        return float('nan'), float('nan')
    t = r * math.sqrt(df / (1 - r * r))
    return float(t), float(math.erfc(abs(t) / math.sqrt(2.0)))


def r2_bins(x, y, nb=5):
    """把 x 分箱当预测器，算对 0/1 结果的解释比例。"""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    order = np.argsort(x)
    chunks = np.array_split(order, nb)
    gm = y.mean()
    between = sum(len(c) * (y[c].mean() - gm) ** 2 for c in chunks if len(c))
    total = ((y - gm) ** 2).sum()
    return float(between / total) if total > 0 else float('nan')


# ---------------------------------------------------------------- 主流程
_MAIN = {'G': None}


def shanten_calc(hand):
    """精确向听；hand 为牌对象 list。"""
    try:
        if _MAIN['G'] is None:
            import importlib.util
            src = os.path.join(ROOT, '日麻记牌器增强版.py')
            spec = importlib.util.spec_from_file_location('mj_dl', src)
            mod = importlib.util.module_from_spec(spec)
            sys.modules['mj_dl'] = mod
            spec.loader.exec_module(mod)
            mod.auto_diag = lambda *a, **k: None
            _MAIN['G'] = mod.CompleteMahjongRecordEnhancedGUI
            _MAIN['T'] = mod.MahjongTile
        T = _MAIN['T']
        inst = _MAIN['G'].__new__(_MAIN['G'])
        tiles = [T(s, v) for s, v in hand]
        return inst._calculate_shanten_exact(tiles)
    except Exception:
        return None


def scan_game(path, rec, probe_recs):
    """返回 dict(luck1, draws, skill, lab) 或 None。"""
    pos_map, my = detect_layout(path, rec)

    # 我方出牌决策的 Q 信息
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
        per_ev[ev_i] = {c['pai']: float(c.get('q') or 0.0) for c in cs}

    # 扫 mjai：全场 dahai 序列（probe 的 idx 是**全场**下标，不是我方下标）
    all_dahai = []      # [(actor, pai, 该 actor 上一次摸到的牌)]
    last_tsumo = {}
    regrets = []
    lab = {'agari': False, 'houjuu': False, 'any_hora': False}
    dahai_i = -1
    for ev in iter_game_events(path):
        t = ev.get('type')
        if t == 'start_kyoku':
            dahai_i = -1
            continue
        if t == 'tsumo':
            a = int(ev.get('actor', -1))
            pai = ev.get('pai')
            if pai and pai != '?':
                last_tsumo[a] = pai
            continue
        if t == 'dahai':
            dahai_i += 1
            a = int(ev.get('actor', -1))
            pai = ev.get('pai')
            all_dahai.append((a, pai, last_tsumo.get(a)))
            if a == my and pai:
                qm = per_ev.get(dahai_i)
                if qm and pai in qm:
                    regrets.append(max(qm.values()) - qm[pai])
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

    if not probe_recs or len(regrets) < 2:
        return None

    # probe 记录 → (idx, hand14, actual)
    recs = []
    for r in probe_recs:
        if r.get('empty') or not r.get('hand'):
            continue
        h = parse_tiles(r['hand'])
        if not h or len(h) not in (13, 14):
            continue
        recs.append({'idx': int(r['idx']), 'hand': h,
                     'actual': r.get('actual'), 'junme': int(r.get('junme') or 0)})
    if len(recs) < 3:
        return None
    recs.sort(key=lambda x: x['idx'])

    # 配牌：第一条记录的手牌减去这一巡的摸牌
    first = recs[0]
    if first['idx'] >= len(all_dahai):
        return None
    d0 = all_dahai[first['idx']][2]
    deal = list(first['hand'])
    if len(deal) == 14 and d0:
        t0 = parse_tiles(d0)
        if t0 and len(t0) == 1 and t0[0] in deal:
            deal.remove(t0[0])
    if len(deal) != 13:
        # 兜底：直接截 13 张
        deal = deal[:13]
    deal_sh = shanten_calc(deal)

    # 逐巡摸牌距离
    d_cur, d_deal, dsh = [], [], []
    for i, r in enumerate(recs):
        if r['idx'] >= len(all_dahai):
            continue
        draw_code = all_dahai[r['idx']][2]
        if not draw_code:
            continue
        t = parse_tiles(draw_code)
        if not t or len(t) != 1:
            continue
        t = t[0]
        hand14 = r['hand']
        # 13 张手牌 = 摸牌前
        h13 = list(hand14)
        if t in h13:
            h13.remove(t)
        if len(h13) != 13:          # 副露后手牌少 / 记录不全 → 跳过
            continue
        mc = min_dist(t, h13)
        md = min_dist(t, deal)
        if mc is not None:
            d_cur.append(mc)
        if md is not None:
            d_deal.append(md)
        # 向听变化：摸牌后（14 张最优）vs 摸牌前（13 张）
        s_after = shanten_calc(hand14)
        s_before = shanten_calc(h13)
        if s_after is not None and s_before is not None:
            dsh.append(s_before - s_after)   # 正 = 摸牌有帮助

    if len(d_cur) < 2:
        return None

    return {
        'luck1': -float(deal_sh) if deal_sh is not None else float('nan'),
        'dist_cur': float(np.mean(d_cur)),
        'dist_deal': float(np.mean(d_deal)) if d_deal else float('nan'),
        'dshanten': float(np.mean(dsh)) if dsh else float('nan'),
        'skill': float(np.mean(regrets)),
        'n_draw': len(d_cur),
        'lab': lab,
    }


def main():
    rev = json.load(io.open(REVIEW, encoding='utf-8'))
    probe = json.load(io.open(PROBE, encoding='utf-8'))
    files = sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson')))

    rows = []
    for k, path in enumerate(files):
        name = os.path.splitext(os.path.basename(path))[0]
        rec = rev.get(name)
        precs = probe.get(name)
        if not rec or not precs:
            continue
        try:
            got = scan_game(path, rec, precs)
        except Exception:
            got = None
        if got:
            got['name'] = name
            rows.append(got)
        if (k + 1) % 60 == 0:
            print('  ...%d/%d 局，已得 %d' % (k + 1, len(files), len(rows)),
                  flush=True)

    n = len(rows)
    if n < 50:
        print('可用局数太少：%d' % n)
        return 1
    print('\n可用 %d 局' % n)

    ag = np.array([1.0 if r['lab']['agari'] else 0.0 for r in rows])
    hj = np.array([1.0 if r['lab']['houjuu'] else 0.0 for r in rows])
    sk = np.array([r['skill'] for r in rows])
    l1 = np.array([r['luck1'] for r in rows])           # = −配牌向听
    dc = np.array([r['dist_cur'] for r in rows])
    dd = np.array([r['dist_deal'] for r in rows])
    ds = np.array([r['dshanten'] for r in rows])

    print('  和牌 %.1f%% / 放铳 %.1f%%'
          % (100 * ag.mean(), 100 * hj.mean()))
    print('  配牌向听 均值 %.2f   摸牌平均距离(当前手牌) %.2f   (配牌) %.2f'
          % (-l1.mean(), np.nanmean(dc), np.nanmean(dd)))
    print('  每局可评分摸牌数 均值 %.1f' % np.mean([r['n_draw'] for r in rows]))

    res = {'n': n, 'agari_rate': float(ag.mean()),
           'houjuu_rate': float(hj.mean())}

    # ---------------- 1. 三个摸牌评分各自的相关 ----------------
    print('\n' + '=' * 68)
    print('一、摸牌评分与结果的相关')
    print('=' * 68)
    specs = [('dist_cur  进张vs当前手牌（用户法，内生）', dc, +1),
             ('dist_deal 进张vs配牌（外生）', dd, +1),
             ('dshanten  摸牌带来的向听下降（内生）', ds, -1)]
    for nm, v, sign in specs:
        ok = np.isfinite(v)
        if ok.sum() < 50:
            print('\n  %s —— 样本不足' % nm)
            continue
        r_ag = spearman(v[ok], ag[ok])
        r_hj = spearman(v[ok], hj[ok])
        t1, p1 = t_of_r(r_ag, int(ok.sum()))
        t2, p2 = t_of_r(r_hj, int(ok.sum()))
        print('\n  %s  (n=%d)' % (nm, ok.sum()))
        print('    与和牌 Spearman=%+.4f  t=%+.2f  p=%.4g  %s'
              % (r_ag, t1, p1, '显著' if p1 < 0.05 else '不显著'))
        print('    与放铳 Spearman=%+.4f  t=%+.2f  p=%.4g  %s'
              % (r_hj, t2, p2, '显著' if p2 < 0.05 else '不显著'))
        res[nm.split()[0]] = {'agari': r_ag, 'houjuu': r_hj,
                              'p_agari': p1, 'p_houjuu': p2}

    # ---------------- 2. 组合评分 ----------------
    print('\n' + '=' * 68)
    print('二、①配牌 + ②摸牌 组合能解释多少')
    print('=' * 68)
    print('\n  %-34s %8s %8s' % ('评分', 'R²(和牌)', 'R²(放铳)'))
    print('  %-34s %8.4f %8.4f'
          % ('① −配牌向听', r2_bins(l1, ag), r2_bins(l1, hj)))
    for nm, v in (('② dist_cur（内生）', dc), ('② dist_deal（外生）', dd),
                  ('② dshanten（内生）', ds)):
        ok = np.isfinite(v)
        if ok.sum() >= 50:
            print('  %-34s %8.4f %8.4f'
                  % (nm, r2_bins(v[ok], ag[ok]), r2_bins(v[ok], hj[ok])))

    # 组合：z-score 相加（权重由最小二乘定）
    for tag, v2 in (('dist_cur', dc), ('dist_deal', dd), ('dshanten', ds)):
        ok = np.isfinite(v2)
        if ok.sum() < 50:
            continue
        X = np.column_stack([np.ones(int(ok.sum())), l1[ok], v2[ok]])
        y = ag[ok]
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        pred = X @ coef
        r2 = 1 - ((y - pred) ** 2).sum() / max(1e-12, ((y - y.mean()) ** 2).sum())
        print('  %-34s %8.4f' % ('①+② (%s) 线性组合' % tag, r2))
        res['combo_' + tag] = {'r2': float(r2),
                               'w1': float(coef[1]), 'w2': float(coef[2])}

    # ---------------- 3. 真实运气分层下的各率 ----------------
    print('\n' + '=' * 68)
    print('三、真实运气分层下的各率（按用户要求，4 向听以内单独看）')
    print('=' * 68)

    def stratify(label, v, tag):
        print('\n  ── 用「%s」当第二个分层维度 ──' % label)
        shanten = -l1
        ok_all = np.isfinite(shanten) & np.isfinite(v)
        for thr in (2, 3, 4, 6):
            sub = ok_all & (shanten <= thr)
            if sub.sum() < 40:
                continue
            print('  配牌 %d 向听以内：%d 局，整体和牌率 %.1f%% / 放铳率 %.1f%%'
                  % (thr, sub.sum(), 100 * ag[sub].mean(), 100 * hj[sub].mean()))
            vv = v[sub]
            idx = np.where(sub)[0]
            order = np.argsort(vv)
            for ch in np.array_split(order, 3):
                ii = idx[ch]
                if len(ii) == 0:
                    continue
                print('     %s[%+.2f,%+.2f]  n=%3d  和牌率 %5.1f%%  放铳率 %5.1f%%'
                      % (tag, vv[ch].min(), vv[ch].max(), len(ii),
                         100 * ag[ii].mean(), 100 * hj[ii].mean()))
            res['strata_%s_%d' % (tag, thr)] = {
                'n': int(sub.sum()), 'agari': float(ag[sub].mean())}

        # 二维交叉
        print('\n  二维交叉（配牌档 × %s 档）的和牌率：' % tag)
        ok2 = np.isfinite(shanten) & np.isfinite(v)
        for a1, a2 in ((0, 3), (3, 4), (4, 7)):
            m1 = ok2 & (shanten >= a1) & (shanten < a2)
            if m1.sum() < 20:
                continue
            q = np.quantile(v[m1], [1 / 3, 2 / 3])
            cells = []
            for lo, hi in ((-1e9, q[0]), (q[0], q[1]), (q[1], 1e9)):
                m2 = m1 & (v >= lo) & (v < hi)
                cells.append('%3d局 %5.1f%%' % (int(m2.sum()),
                                                100 * ag[m2].mean() if m2.sum() else float('nan')))
            print('    配牌 %d~%d 向听:  %s'
                  % (a1, a2 - 1, '  |  '.join(cells)))

    stratify('距离当前手牌（用户原法）', dc, '距离')
    stratify('摸牌带来的向听下降', ds, '推进')

    # ---------------- 4. 控制运气后的 skill 信号 + 中介 ----------------
    print('\n' + '=' * 68)
    print('四、控制运气后 skill 的信号（含中介分解）')
    print('=' * 68)
    ok = np.isfinite(l1) & np.isfinite(dd) & np.isfinite(dc)
    sk2, ag2 = sk[ok], ag[ok]
    m = int(ok.sum())
    print('\n  样本 %d 局' % m)
    print('  %-40s %9s %8s %9s' % ('控制变量', '偏r', 't', 'p'))
    cases = [
        ('不控制', []),
        ('① 配牌向听', [l1[ok]]),
        ('① + ②dist_deal（全外生）', [l1[ok], dd[ok]]),
        ('① + ②dist_cur（含内生，会吸收skill）', [l1[ok], dc[ok]]),
        ('① + ②dshanten（含内生）', [l1[ok], ds[ok]] if np.isfinite(ds[ok]).all() else None),
    ]
    for nm, zs in cases:
        if zs is None:
            continue
        r = partial_spearman(sk2, ag2, zs) if zs else spearman(sk2, ag2)
        t, p = t_of_r(r, m, k=len(zs))
        print('  %-40s %+9.4f %8.2f %9.4g  %s'
              % (nm, r, t, p, '★' if p < 0.05 else ''))
        res['skill_' + nm[:12]] = {'r': r, 't': t, 'p': p, 'k': len(zs)}

    json.dump(res, io.open(OUT, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
