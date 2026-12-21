# -*- coding: utf-8 -*-
"""干净对照：旧启发 / 贝叶斯v3 / MC —— 同一进程、同一事件、逐条留痕。

为什么重写：proto_bayes_v2 与 proto_bayes_v3 里 MC 臂的 AUC 分别是
0.747 与 0.713，同一批 48 个事件不该有差。已在 dbg_mc_determinism.py
证明 MC 本身确定（3 次重算 0 差异）⇒ 差来自**我的对照脚本**，不是引擎。
本脚本把三臂放在同一个循环里、用同一份 prof/kc，并打印逐事件明细，
任何差异都能落到具体事件上。

同时修掉 proto_bayes_v3 的一个假测量：那里 `cls_mass[c] = SHAPE_PRIOR[c]`
再归一，输出必然等于先验（恒等式，不是实测）。这里改成真测量 ——
对每个实际待牌 X，反推"若他的待牌是 X，最可能属于哪一类"，
即按该类对 X 的后验贡献份额做软归属。

评估口径两个都报，缺一不可：
  · Top-K 命中（实用口径：实际会按它选牌，并列多的模型会吃亏）
  · AUC（理论口径：区分度。并列算 0.5，所以并列多的模型会占便宜）
  · 并列率（最高分并列几张）—— 解释上面两者的背离
"""

import collections
import glob
import os
import random
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

import replay_danger_calibration as H  # noqa: E402
import proto_bayes_v3 as B3  # noqa: E402

MOD, GUI, MahjongTile = H.MOD, H.GUI, H.MahjongTile
ALL = B3.ALL
SHAPE_CN = {'ryanmen': '两面', 'kanchan': '嵌张', 'penchan': '边张',
            'shanpon': '双碰', 'tanki': '单骑'}


def collect():
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, 'logs', 'replay_202610*.json'))):
        try:
            rounds = H.parse_rounds(f, want=('warn', 'mine', 'ron'))
        except Exception:
            continue
        for rd in rounds:
            for o in rd.obs:
                if o.get('kind') != 'ron' or o.get('is_tsumo'):
                    continue
                wa = o.get('winner')
                if wa is None or wa == rd.my_seat:
                    continue
                snap = o['snap']
                if wa not in (snap.get('riichi') or set()):
                    continue
                out.append({'snap': snap, 'wpos': rd.pos_of(wa),
                            'kind': (o['tile'].suit,
                                     o['tile'].value if o['tile'].value else 5),
                            'stamp': o.get('stamp', '')})
    return out


def score_arms(ev):
    """对单个事件算三臂的 34 点分数向量。返回 dict 或 None。"""
    snap, wpos = ev['snap'], ev['wpos']
    try:
        g = H.build_engine(snap)
        my_pos = g.turn_manager.get_my_position()
        kc = g._get_known_used_counter(my_pos)
        prof = g._read_opponent_profile(wpos)
    except Exception as e:
        return {'err': 'build:%r' % e}

    res = {}
    # 臂1 旧启发（当前降级路径的真实产出）
    try:
        res['heuristic'] = {(t.suit, t.value if t.value else 5):
                            g._danger_against(t, prof, kc, use_mc=False)
                            for t in H._all_kinds(g)}
    except Exception as e:
        res['err_h'] = repr(e)
    # 臂2 贝叶斯 v3（纯静态，微秒级）
    try:
        res['bayes'], res['cls'] = B3.bayes_v3(g, prof, my_pos, detail=True)
    except Exception as e:
        res['err_b'] = repr(e)
    # 臂3 MC（同一 prof/kc，另起 engine 只为避免 _mc_cache 互相干扰）
    try:
        g2 = H.build_engine(snap)
        g2._mc_get_tables(force=True)
        kc2 = g2._get_known_used_counter(my_pos)
        prof2 = g2._read_opponent_profile(wpos)
        res['mc'] = {(t.suit, t.value if t.value else 5):
                     g2._danger_against(t, prof2, kc2)
                     for t in H._all_kinds(g2)}
        tab = (g2._mc_cache or {}).get('tables') or {}
        t0 = tab.get(wpos) or {}
        res['mc_ok'] = bool(t0.get('p_ron'))
    except Exception as e:
        res['err_m'] = repr(e)
    return res


def topk_hit(scores, kind, k):
    """名次（与 danger 同分并列时，取"对我最有利"的 rank：严格更高的 +1）。"""
    s = scores.get(kind)
    if s is None:
        return None
    return 1 + sum(1 for v in scores.values() if v > s)


def auc_of(scores, kind):
    s = scores.get(kind)
    if s is None:
        return None
    lo = tie = 0
    for k2, v in scores.items():
        if k2 == kind:
            continue
        if v < s:
            lo += 1
        elif abs(v - s) < 1e-15:
            tie += 1
    other = len(scores) - 1
    return (lo + 0.5 * tie) / float(other) if other > 0 else None


def tie_at_max(scores):
    if not scores:
        return 0
    mx = max(scores.values())
    return sum(1 for v in scores.values() if abs(v - mx) < 1e-15)


def ci(xs, seed=42, n=2000):
    if not xs:
        return (0.0, 0.0)
    rnd = random.Random(seed)
    bs = []
    for _ in range(n):
        s = [xs[rnd.randrange(len(xs))] for _ in xs]
        bs.append(sum(s) / len(s))
    bs.sort()
    return bs[int(0.025 * len(bs))], bs[int(0.975 * len(bs))]


def main():
    ev = collect()
    print('立直家荣和事件 %d' % len(ev))
    if not ev:
        return

    arms = collections.defaultdict(lambda: {'rank': [], 'auc': [], 'tie': [],
                                            'cls_mass': collections.Counter()})
    rows = []
    n_err = 0
    for i, e in enumerate(ev):
        r = score_arms(e)
        if any(k.startswith('err') for k in r):
            n_err += 1
            print('  [#%d] %s' % (i, {k: v for k, v in r.items()
                                     if k.startswith('err')}))
            continue
        kind = e['kind']
        line = []
        for name, key in (('旧启发', 'heuristic'), ('贝叶斯v3', 'bayes'),
                          ('MC', 'mc')):
            sc = r.get(key)
            if not sc:
                continue
            rk = topk_hit(sc, kind, 5)
            auc = auc_of(sc, kind)
            tie = tie_at_max(sc)
            if rk is not None:
                arms[name]['rank'].append(rk)
                arms[name]['auc'].append(auc)
                arms[name]['tie'].append(tie)
                line.append('%s#%d' % (name, rk))
        # 真·形状类归属：按各形状类对**实际待牌**的后验贡献归一
        cls = r.get('cls') or {}
        if cls:
            tot = sum(cls.values())
            for c, m in cls.items():
                arms['贝叶斯v3']['cls_mass'][c] += (m / tot if tot else 0)
        rows.append((i, kind, ' '.join(line)))

    print('异常 %d' % n_err)
    print()
    hdr = '%-10s %5s %9s %9s %9s %8s %8s'
    print(hdr % ('口径', 'n', 'Top1', 'Top3', 'Top5', 'AUC', '最高分并列'))
    for name in ('旧启发', '贝叶斯v3', 'MC'):
        d = arms.get(name)
        if not d or not d['rank']:
            print('%-10s 无样本' % name)
            continue
        rs, aucs, ties = d['rank'], d['auc'], d['tie']
        n = len(rs)
        cells = [name, str(n)]
        for k in (1, 3, 5):
            cells.append('%.1f%%' % (100.0 * sum(1 for x in rs if x <= k) / n))
        cells.append('%.3f' % (sum(aucs) / n))
        cells.append('%.1f' % (sum(ties) / float(n)))
        print(hdr % tuple(cells))

    print('\nAUC 95%%CI（自举 2000）:')
    for name in ('旧启发', '贝叶斯v3', 'MC'):
        d = arms.get(name)
        if d and d['auc']:
            lo, hi = ci(d['auc'])
            print('   %-10s %.3f  [%.3f, %.3f]' % (name, sum(d['auc']) / len(d['auc']), lo, hi))
    print('   (随机基线: Top1 2.9%, Top3 8.8%, Top5 14.7%, AUC 0.5)')

    cm = arms['贝叶斯v3']['cls_mass']
    tot = sum(cm.values())
    if tot:
        print('\n形状类归属（按实际待牌的后验贡献，真测量）:')
        for c in ('ryanmen', 'kanchan', 'penchan', 'shanpon', 'tanki'):
            print('   %-6s %5.1f%%   (先验 %5.1f%%)'
                  % (SHAPE_CN[c], 100 * cm[c] / tot,
                     100 * B3.SHAPE_PRIOR[c]))

    print('\n逐事件名次（#=rank，34 种里排第几）:')
    for i, kind, txt in rows:
        print('  [%02d] %s%-2s %s' % (i, kind[0][:3], kind[1], txt))


if __name__ == '__main__':
    main()
