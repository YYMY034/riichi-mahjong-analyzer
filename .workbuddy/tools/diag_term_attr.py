# -*- coding: utf-8 -*-
"""逐项归因：把「1-6 巡 regret 变差」精确摊到每一个评分项上

方法（差中之差 / difference-in-differences）
--------------------------------------------
对每个「Top1 被翻案」的决策点，记
    A = 旧口径下的 Top1（新口径下它是输家）
    B = 新口径下的 Top1（旧口径下它是输家）
翻案的"推力"就是两段分差的差：
    Δgap = (score_B,on − score_A,on) − (score_B,off − score_A,off)
**注意方向**：分数越低越该出 ⇒ Δgap < 0 才翻案。所以对每一项定义
    push_x = − Δterm_x        （正 = 这一项把牌推向 B）
这样各项 push 之和 = −Δgap > 0，且符号直觉一致：正 = 出力推。

再看"这笔翻案是好是坏"：dreg = regret(B) − regret(A)，>0 = B 更差。
于是：
    坏翻案上 Σpush = 这一项对退化的总推力（正 = 帮凶）
    好翻案上 Σpush = 这一项对改善的总推力（正 = 功臣）
    净伤害 = 坏 − 好（正 = 净伤害）

★可加性只对"真正进 total_score 的项"成立★
    total_score 里与本次修复相关的可加项：
        defense_term（合成）、read_guard、wait_hit、dead_shape_pen、
        ukeire_abs_guard、noyaku_guard、route_kill_guard、shanten_change×50
    `w_safety` / `safety` / `danger` / `other_meld` 是 defense_term 的**输入**，
    不能与 defense_term 同时相加（会重复计数）。脚本对它们单独做二次拆分。

为什么必须这么做
----------------
前三版都在猜权重：UKEIRE_ABS_W（越调越差）、MELD_READ_W（−0.003）、
W_SAFETY_PER_MELD（−0.004），而退化是 +0.102 —— 差两个量级。
说明主因不在任何单个权重里，必须逐项看位移。

用法
----
    python diag_term_attr.py --band 1-6 --judge mortal
    python diag_term_attr.py --band 1-6 --judge ako --detail 8
"""
import argparse
import io
import json
import os
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))

# 与 offline_discard_probe.TERM_KEYS 严格同序
TERM_KEYS = [
    'score', 'defense', 'w_safety', 'safety', 'danger', 'meld_read_score',
    'read_guard', 'wait_hit', 'dead_shape', 'abs_guard', 'noyaku',
    'route_kill', 'shanten_change', 'new_ukeire', 'other_meld',
]

# 真正进 total_score 的可加项（其余是输入量，只做二次拆分）
ADDITIVE = ['defense', 'read_guard', 'wait_hit', 'dead_shape', 'abs_guard',
            'noyaku', 'route_kill']

CN = {
    'score': '总分', 'defense': '防守项(合成)', 'w_safety': '防守权重',
    'safety': '安全度', 'danger': '危险度', 'meld_read_score': '副露读牌(折后)',
    'read_guard': '读牌反哺', 'wait_hit': '排行榜重罚', 'dead_shape': '死形构件',
    'abs_guard': '绝对进张守护', 'noyaku': '无役守门', 'route_kill': '役路守护',
    'shanten_change': '向听变化(×50)', 'new_ukeire': '打后进张', 'other_meld': '别家副露数',
}


def load(p):
    if not os.path.isabs(p):
        p = os.path.join(HERE, p)
    return json.load(io.open(p, encoding='utf-8'))


def band_of(j):
    return '1-6' if j <= 6 else ('7-12' if j <= 12 else '13+')


def flat_probe(d):
    out = {}
    for g, recs in d.items():
        for r in recs:
            if r.get('empty') or not r.get('my_top1'):
                continue
            out[(g, r.get('junme'))] = r
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--on', default='../tmp/probe_term_on.json')
    ap.add_argument('--off', default='../tmp/probe_term_off.json')
    ap.add_argument('--four-old', default='../tmp/four_way.json')
    ap.add_argument('--four-new', default='../tmp/four_way_v3.json')
    ap.add_argument('--band', default='1-6')
    ap.add_argument('--judge', default='mortal')
    ap.add_argument('--detail', type=int, default=0)
    args = ap.parse_args()

    on = flat_probe(load(args.on))
    off = flat_probe(load(args.off))
    fo = {(p['game'], p['junme']): p for p in load(args.four_old)['points']}
    fn = {(p['game'], p['junme']): p for p in load(args.four_new)['points']}

    keys = [k for k in on if k in off and k in fo and k in fn]
    keys = [k for k in keys if band_of(on[k].get('junme', 0)) == args.band]
    print('band=%s 可配对点 %d' % (args.band, len(keys)))

    bad = defaultdict(float)
    good = defaultdict(float)
    # regret 分摊：按各项 push 的份额，把该点的 regret 变化摊给各项
    #   （push 空间 ≠ regret 空间：同样多的推力，推错时更贵。所以必须分开看）
    rshare = defaultdict(float)
    rshare_bad = defaultdict(float)
    rshare_good = defaultdict(float)
    # defense_term 的三路拆分
    d_safety = defaultdict(float)     # 安全度重算（known_used 变准 ⇒ 逐对手危险度变）
    d_wsafe = defaultdict(float)      # w_safety 加成（other_meld_count * 1.5）
    d_meld = defaultdict(float)       # 副露读牌（meld_read_score * 5.0）
    n_chg = n_bad = n_good = 0
    resid = []
    split_chk = []
    rows_detail = []

    for k in keys:
        ron, roff = on[k], off[k]
        A, B = roff['my_top1'], ron['my_top1']
        if A == B:
            continue
        ta_on, tb_on = ron['my_terms'].get(A), ron['my_terms'].get(B)
        ta_off, tb_off = roff['my_terms'].get(A), roff['my_terms'].get(B)
        if not all((ta_on, tb_on, ta_off, tb_off)):
            continue
        da = dict(zip(TERM_KEYS, ta_on))
        db = dict(zip(TERM_KEYS, tb_on))
        ea = dict(zip(TERM_KEYS, ta_off))
        eb = dict(zip(TERM_KEYS, tb_off))

        ra = (fo[k].get('reg') or {}).get('%s|MY' % args.judge)
        rb = (fn[k].get('reg') or {}).get('%s|MY' % args.judge)
        if ra is None or rb is None:
            continue
        dreg = rb - ra
        n_chg += 1
        if dreg > 0:
            n_bad += 1
        elif dreg < 0:
            n_good += 1
        tgt = bad if dreg > 0 else (good if dreg < 0 else None)

        # ---- 可加项：push = -(B_on - A_on) + (B_off - A_off)
        gap = 0.0
        per = {}
        for t in ADDITIVE:
            p = -(((db[t] or 0) - (da[t] or 0)) - ((eb[t] or 0) - (ea[t] or 0)))
            per[t] = p
            gap += p
            if tgt is not None:
                tgt[t] += p
        # 向听变化 ×50（打后向听一变，50 分权重的惩罚项直接翻盘）
        p = -(((db['shanten_change'] or 0) - (da['shanten_change'] or 0))
              - ((eb['shanten_change'] or 0) - (ea['shanten_change'] or 0))) * 50.0
        per['shanten_change'] = p
        gap += p
        if tgt is not None:
            tgt['shanten_change'] += p

        # regret 分摊（只在该点确有净推力时做，避免除零/反向）
        if gap > 1e-6:
            for t, p in per.items():
                rshare[t] += dreg * p / gap
                if dreg > 0:
                    rshare_bad[t] += dreg * p / gap
                elif dreg < 0:
                    rshare_good[t] += dreg * p / gap

        # ---- defense_term 三路拆分（中点法，避免路径依赖）
        def dsplit(x, y):
            """x = off 侧字段, y = on 侧字段 → (安全度, 权重, 读牌) 三份贡献"""
            sa, sas = (x['safety'] or 0), (y['safety'] or 0)
            wa, ws = (x['w_safety'] or 0), (y['w_safety'] or 0)
            ma, ms = (x['meld_read_score'] or 0), (y['meld_read_score'] or 0)
            c1 = -(sas - sa) * (wa + ws) / 2.0          # 安全度变化 × 平均权重
            c2 = -((sa + sas) / 2.0) * (ws - wa)        # 权重变化 × 平均安全度
            c3 = (ms - ma) * 5.0                        # 读牌增量 × MELD_READ_W
            return c1, c2, c3

        c1a, c2a, c3a = dsplit(ea, da)   # 牌 A 自身在 on 下怎么变
        c1b, c2b, c3b = dsplit(eb, db)
        cat = 'bad' if dreg > 0 else ('good' if dreg < 0 else 'flat')
        # c* 是 Δterm（defense_term 的分量），push 要取负号
        d_safety[cat] += -(c1b - c1a)
        d_wsafe[cat] += -(c2b - c2a)
        d_meld[cat] += -(c3b - c3a)
        _def_push = -(((db['defense'] or 0) - (da['defense'] or 0))
                      - ((eb['defense'] or 0) - (ea['defense'] or 0)))
        split_chk.append((-(c1b - c1a) - (c2b - c2a) - (c3b - c3a))
                         - _def_push)

        # ---- 自洽校验：可加项之和 vs 实际分差变化
        real = -(((db['score'] or 0) - (da['score'] or 0))
                 - ((eb['score'] or 0) - (ea['score'] or 0)))
        resid.append((gap - real, k, A, B, gap, real, dreg))
        rows_detail.append((k, A, B, dreg, gap, real,
                            c1b - c1a, c2b - c2a, c3b - c3a))

    print('翻案点 %d（坏 %d / 好 %d / 平 %d）'
          % (n_chg, n_bad, n_good, n_chg - n_bad - n_good))
    print()
    print('=' * 100)
    print('【表 1】可加项归因（%s 判官，%s 巡）—— push 正 = 把牌推向 B' %
          (args.judge, args.band))
    print('=' * 100)
    print('%-16s %12s %12s %12s %10s' %
          ('评分项', '坏翻案Σpush', '好翻案Σpush', '净伤害', '占净伤害'))
    tot = sum(bad[t] - good[t] for t in ADDITIVE + ['shanten_change'])
    lines = []
    for t in ADDITIVE + ['shanten_change']:
        lines.append((bad[t] - good[t], t))
    for net, t in sorted(lines, key=lambda x: -abs(x[0])):
        if abs(bad[t]) + abs(good[t]) < 1e-9:
            continue
        print('%-16s %12.1f %12.1f %12.1f %9.1f%%'
              % (CN.get(t, t), bad[t], good[t], net,
                 100.0 * net / tot if tot else 0))
    print('%-16s %12s %12s %12.1f' % ('合计', '', '', tot))

    print()
    print('=' * 100)
    print('【表 1b】regret 分摊（按各项 push 份额，把每点的 regret 变化摊给各项）')
    print('  这是"谁付了钱"：push 空间和 regret 空间不同 —— 同样多的推力，')
    print('  推错时更贵，所以表 1 的净伤害可能和表 1b 的方向相反。')
    print('=' * 100)
    print('%-16s %12s %12s %12s' % ('评分项', '坏翻案分摊', '好翻案分摊', '净付出'))
    for t in sorted(ADDITIVE + ['shanten_change'], key=lambda x: -abs(rshare[x])):
        if abs(rshare[t]) < 1e-9:
            continue
        print('%-16s %12.3f %12.3f %12.3f'
              % (CN.get(t, t), rshare_bad[t], rshare_good[t], rshare[t]))
    print('%-16s %12s %12s %12.3f' % ('合计', '', '', sum(rshare.values())))

    print()
    print('=' * 100)
    print('【表 2】defense_term 三路拆分（同一批翻案点）')
    print('=' * 100)
    print('%-22s %12s %12s %12s' % ('通道', '坏翻案', '好翻案', '净伤害'))
    for nm, dd in (('① 安全度重算', d_safety),
                   ('② w_safety 加成(+1.5/副露)', d_wsafe),
                   ('③ 副露读牌(×5.0)', d_meld)):
        print('%-22s %12.1f %12.1f %12.1f'
              % (nm, dd.get('bad', 0.0), dd.get('good', 0.0),
                 dd.get('bad', 0.0) - dd.get('good', 0.0)))
    if split_chk:
        sc = sorted(abs(x) for x in split_chk)
        print('  拆分自洽：|三路之和 − defense 实际位移| 中位 %.3f / max %.3f'
              '（非零只可能来自"有立直者"的另一条 defense 公式）'
              % (sc[len(sc) // 2], sc[-1]))

    print()
    errs = [abs(r[0]) for r in resid]
    print('【校验】可加项之和 vs 实际分差变化：|残差| 中位 %.3f / p90 %.3f / max %.3f'
          % (sorted(errs)[len(errs) // 2], sorted(errs)[int(len(errs) * .9)],
             max(errs)))
    print('       （残差非零 = 该点还有未落盘的评分项在起作用，或后处理重分区翻案）')

    if args.detail:
        print()
        print('【明细】按 |Δgap| 降序前 %d 条' % args.detail)
        for r in sorted(rows_detail, key=lambda x: -abs(x[4]))[:args.detail]:
            print('  %-28s j=%-2d %-4s→%-4s dreg=%+7.3f gap=%+8.2f real=%+8.2f'
                  ' | 安全度push%+7.1f 权重push%+7.1f 读牌push%+7.1f'
                  % (r[0][0], on[r[0]]['junme'], r[1], r[2], r[3], r[4], r[5],
                     -r[6], -r[7], -r[8]))


if __name__ == '__main__':
    main()
