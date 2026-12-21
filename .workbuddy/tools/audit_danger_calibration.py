# -*- coding: utf-8 -*-
"""audit_danger_calibration.py —— 单张危险度 0~10 档的真实放铳率标定

要回答的问题（用户 2026-10-29 第②条）
------------------------------------
`_apply_danger_guard` 当前阈值：
    有立直 + 已听牌   8
    有立直 + 未听牌   6
    无立直            8（r57.52：局面高危 + 未听牌 ⇒ 7）
    终盘(牌山<=12)    6
这些数字是拍的还是量出来的？「降到 7」「降到 6」分别会多压掉多少张、
其中有多少张原本真的放铳？

做法
----
对每一手**我实际打出的牌**，取：
  · 当时的单张危险度（引擎算的 `danger_score`，0~10）
  · 这张牌**有没有被荣和**（mjson 里 dahai 之后紧接的 hora，target == 我）
然后按档位统计放铳率。

为什么可信：这是**实盘结果**，不是"引擎觉得危险"。危险度只解释
「引擎当时的判断」，放铳是「真实后果」。两者对齐才叫标定。

数据源
------
  · `logs/mjai/*.mjson` —— 我实际打了什么、有没有被荣和
  · `.workbuddy/tmp/ab_off.json` —— 每个决策点全候选的 `danger` 值
    （`offline_discard_probe.py` 产出；off 臂 = 生产默认行为）

用法
----
    python audit_danger_calibration.py [ab_off.json] [--verbose]
"""
import glob
import importlib
import io
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

MJAI = os.path.join(ROOT, 'logs', 'mjai')
DEF_JSON = os.path.join(ROOT, '.workbuddy', 'tmp', 'ab_off.json')


def build_trigger_index(events, seat):
    """与 offline_discard_probe.replay_game 完全同口径（顺序敏感，别改）"""
    trig = [e for e in events
            if e.get('actor') is not None and
            ((e['actor'] == seat and e['type'] == 'tsumo') or
             (e['actor'] != seat and e['type'] in ('dahai', 'kakan')))]
    idx = {}
    for i, e in enumerate(trig):
        idx.setdefault(id(e), i)
    return trig, idx


def find_ron(events, dai_i, seat):
    """我打出的牌之后有没有被荣和。返回 True/False"""
    for j in range(dai_i + 1, min(dai_i + 4, len(events))):
        e = events[j]
        t = e.get('type')
        if t == 'hora':
            return e.get('target') == seat
        if t in ('tsumo', 'dahai', 'ryukyoku', 'end_kyoku',
                 'chi', 'pon', 'daiminkan', 'ankan', 'kakan'):
            return False
    return False


def riichi_timeline(events, seat):
    """riichi_state[i] = 在事件 i **发生前**已宣言立直的非我方座位集合"""
    out = []
    cur = set()
    for e in events:
        out.append(frozenset(cur))
        if e.get('type') == 'reach' and e.get('actor') is not None:
            if e['actor'] != seat:
                cur = cur | {e['actor']}
    return out


def wilson(k, n, z=1.96):
    """Wilson 95% 置信区间 —— 小样本必须给区间，不能只报点估计"""
    if n <= 0:
        return (0.0, 0.0, 0.0)
    p = k / float(n)
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return (100 * p, 100 * max(0.0, (c - r) / d), 100 * min(1.0, (c + r) / d))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    src_json = args[0] if args else DEF_JSON
    verbose = '--verbose' in sys.argv

    probe = importlib.import_module('offline_discard_probe')
    probe._init()                      # 注入 MahjongTile

    data = json.load(io.open(src_json, encoding='utf-8'))
    files = {os.path.basename(p)[:-6]: p
             for p in glob.glob(os.path.join(MJAI, '*.mjson'))}

    # (是否放铳) -> Counter[危险度]
    n_by = Counter()
    ron_by = Counter()
    # 分层：是否有对手立直 / 是否终盘 / 是否引擎自己的 Top1
    strat = {'riichi': (Counter(), Counter()),
             'noriichi': (Counter(), Counter()),
             'endgame': (Counter(), Counter()),
             'top1': (Counter(), Counter()),
             'nottop1': (Counter(), Counter())}
    missing_danger = 0
    missing_actual = 0
    total = 0
    no_actual = 0
    ron_map = {}

    for name, recs in data.items():
        if not recs or recs[0].get('_error'):
            continue
        path = files.get(name)
        if not path:
            continue
        try:
            events = []
            with io.open(path, encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        events.append(json.loads(line))
            seat, _pts = probe.replay_game(path)
        except Exception:
            continue
        trig, _tid = build_trigger_index(events, seat)
        rstate = riichi_timeline(events, seat)
        ev_pos = {}
        for i, e in enumerate(events):
            ev_pos.setdefault(id(e), i)

        for r in recs:
            if r.get('empty'):
                continue
            if not r.get('actual') or not r.get('my_top1'):
                no_actual += 1
                continue
            k = r.get('idx')
            if k is None or k >= len(trig):
                continue
            tsumo_ev = trig[k]
            if tsumo_ev.get('type') != 'tsumo':
                continue
            base = ev_pos.get(id(tsumo_ev))
            if base is None:
                continue
            # 我的下一手 dahai
            dai_i = None
            for j in range(base + 1, min(base + 4, len(events))):
                if events[j].get('type') == 'dahai' and events[j].get('actor') == seat:
                    dai_i = j
                    break
            if dai_i is None:
                continue
            # 危险度
            terms = (r.get('my_terms') or {}).get(r['actual'])
            if not terms:
                missing_danger += 1
                continue
            try:
                dang = terms[probe.TERM_KEYS.index('danger')]
            except Exception:
                missing_danger += 1
                continue
            if dang is None:
                missing_danger += 1
                continue
            d = int(round(float(dang)))
            d = max(0, min(10, d))
            ron = find_ron(events, dai_i, seat)
            total += 1
            n_by[d] += 1
            if ron:
                ron_by[d] += 1
            ron_map[(name, r.get('idx'))] = ron
            sk = 'riichi' if rstate[dai_i] else 'noriichi'
            strat[sk][0][d] += 1
            if ron:
                strat[sk][1][d] += 1
            # 终盘近似：我的摸牌巡目 >=14 ⇒ 牌山约剩 70-4*14 = 14 张
            if (r.get('junme') or 0) >= 14:
                strat['endgame'][0][d] += 1
                if ron:
                    strat['endgame'][1][d] += 1
            # ★关键区分★：这手牌是引擎自己推荐的 Top1，还是人打的别张？
            if r['actual'] == r['my_top1']:
                strat['top1'][0][d] += 1
                if ron:
                    strat['top1'][1][d] += 1
            else:
                strat['nottop1'][0][d] += 1
                if ron:
                    strat['nottop1'][1][d] += 1

    print('=' * 80)
    print('单张危险度标定 —— %s' % os.path.basename(src_json))
    print('有效对局 %d 局 / 有效打牌 %d 手 / 无 actual %d / 缺危险度 %d'
          % (len(data), total, no_actual, missing_danger))
    print('=' * 80)
    if not total:
        print('无数据')
        return

    print('%-8s %8s %6s %9s %18s' % ('危险度', '打牌', '放铳', '放铳率', '95%CI(Wilson)'))
    for d in range(11):
        n = n_by[d]
        if not n:
            continue
        rn = ron_by[d]
        p, lo, hi = wilson(rn, n)
        print('%-8d %8d %6d %8.2f%%   [%5.2f%%, %5.2f%%]'
              % (d, n, rn, p, lo, hi))

    print('-' * 80)
    # 分桶：当前守门线 6 / 8 两侧
    def bucket(lo, hi, label):
        n = sum(n_by[d] for d in range(lo, hi + 1))
        rn = sum(ron_by[d] for d in range(lo, hi + 1))
        if not n:
            return None
        print('  %-16s %6d 手  放铳 %4d  放铳率 %6.2f%%'
              % (label, n, rn, 100.0 * rn / n))
        return (n, rn)

    print('分桶（守门线两侧）：')
    b_low = bucket(0, 5, '0~5 安全区')
    b_6 = bucket(6, 6, '6（终盘/未听牌线）')
    b_7 = bucket(7, 7, '7（r57.52 收紧档）')
    b_hi = bucket(8, 10, '8~10 应垫后区')
    bucket(0, 10, '合计')

    print('-' * 80)
    print('★分层：有无对手立直（守门阈值 6 只在"有立直+未听牌"生效）★')
    for sk, label in (('riichi', '有对手立直'), ('noriichi', '无立直')):
        cn, cr = strat[sk]
        if not sum(cn.values()):
            continue
        print('  [%s]' % label)
        for d in range(11):
            n = cn[d]
            if not n:
                continue
            rn = cr[d]
            p, lo, hi = wilson(rn, n)
            print('     档%-2d %6d 手  放铳 %3d  %6.2f%%  [%5.2f%%, %5.2f%%]'
                  % (d, n, rn, p, lo, hi))

    print('-' * 80)
    print('★★决定性分层：这是引擎自己推荐的那张（Top1），还是人打的别张？★★')
    print('  （若不是 Top1，说明引擎没推荐它 ⇒ 这笔放铳不算守门的账）')
    for sk, label in (('top1', '引擎 Top1'), ('nottop1', '非 Top1（人打的）')):
        cn, cr = strat[sk]
        if not sum(cn.values()):
            continue
        print('  [%s]' % label)
        for lo_d, hi_d, tag in ((0, 5, '0~5'), (6, 6, '6'), (7, 7, '7'),
                                (8, 10, '8~10')):
            n = sum(cn[d] for d in range(lo_d, hi_d + 1))
            rn = sum(cr[d] for d in range(lo_d, hi_d + 1))
            if not n:
                continue
            p, lo, hi = wilson(rn, n)
            print('     档%-5s %6d 手  放铳 %3d  %6.2f%%  [%5.2f%%, %5.2f%%]'
                  % (tag, n, rn, p, lo, hi))

    print('-' * 80)
    print('★终盘近似（我的巡目 >=14，牌山约剩 14 张）—— 终盘阈值 6 的依据★')
    cn, cr = strat['endgame']
    if sum(cn.values()):
        for lo_d, hi_d, tag in ((0, 5, '0~5'), (6, 6, '6'), (7, 7, '7'),
                                (8, 10, '8~10')):
            n = sum(cn[d] for d in range(lo_d, hi_d + 1))
            rn = sum(cr[d] for d in range(lo_d, hi_d + 1))
            if not n:
                continue
            p, lo, hi = wilson(rn, n)
            print('     档%-5s %6d 手  放铳 %3d  %6.2f%%  [%5.2f%%, %5.2f%%]'
                  % (tag, n, rn, p, lo, hi))
    else:
        print('     （无终盘样本）')

    print('-' * 80)
    print('★★★守门到底有没有生效：Top1 高危时，桌上还有没有更安全的牌？★★★')
    print('  （守门判据 max(danger_score, 非立直对手) >= 阈值 ⇒ 该候选进 dead 组，')
    print('    不该当 Top1。所以 Top1 档>=8 只有两种解释：')
    print('      ① 桌上**有** <8 的候选却仍选了 >=8  ⇒ ★守门漏了★')
    print('      ② 全部候选都 >=8（无安全牌）        ⇒ 合理，_all_dead 按危险度排）')
    gi = probe.TERM_KEYS.index('danger')
    holes = {'hole': [0, 0], 'alldead': [0, 0]}
    for name, recs in data.items():
        if not recs or recs[0].get('_error'):
            continue
        for r in recs:
            if r.get('empty') or not r.get('my_top1'):
                continue
            terms = r.get('my_terms') or {}
            t1 = terms.get(r['my_top1'])
            if not t1 or t1[gi] is None:
                continue
            try:
                t1d = int(round(float(t1[gi])))
            except Exception:
                continue
            if t1d < 8:
                continue
            cand = []
            for _p, _tm in terms.items():
                if _tm and _tm[gi] is not None:
                    try:
                        cand.append(int(round(float(_tm[gi]))))
                    except Exception:
                        pass
            if not cand:
                continue
            k = 'hole' if min(cand) < 8 else 'alldead'
            holes[k][0] += 1
            if ron_map.get((name, r.get('idx'))):
                holes[k][1] += 1
    for k, label in (('hole', '① 有安全牌(<8)却仍打高危 ⇒ 守门漏'),
                     ('alldead', '② 全部候选>=8（无安全牌）⇒ 合理')):
        n, rn = holes[k]
        if not n:
            print('  %-34s 无样本' % label)
            continue
        p, lo, hi = wilson(rn, n)
        print('  %-34s %5d 手  放铳 %3d  %6.2f%%  [%5.2f%%, %5.2f%%]'
              % (label, n, rn, p, lo, hi))

    print('-' * 80)
    tot_ron = sum(ron_by.values())
    print('总放铳 %d / %d = %.2f%%' % (tot_ron, total, 100.0 * tot_ron / total))
    if b_low and b_low[1] is not None and b_low[0]:
        base = 100.0 * b_low[1] / b_low[0]
        for lbl, b in (('6', b_6), ('7', b_7), ('8~10', b_hi)):
            if b and b[0]:
                r = 100.0 * b[1] / b[0]
                print('  lift(%s vs 0~5) = %.2fx' % (lbl, (r / base) if base else 0))
        if b_hi and b_hi[0] and b_6 and b_6[0]:
            print('  ★关键对照：档6 放铳率 %.2f%% vs 档8~10 放铳率 %.2f%%★'
                  % (100.0 * b_6[1] / b_6[0], 100.0 * b_hi[1] / b_hi[0]))

    print('-' * 80)
    print('阈值 A/B 推演（假设把守门线整体下调）：')
    for thr in (10, 9, 8, 7, 6):
        n = sum(n_by[d] for d in range(thr, 11))
        rn = sum(ron_by[d] for d in range(thr, 11))
        if not n:
            continue
        print('  阈值=%d ⇒ 垫后 %4d 手(%.1f%%)，其中原本放铳 %3d (占全部放铳 %.1f%%)'
              % (thr, n, 100.0 * n / total, rn,
                100.0 * rn / max(tot_ron, 1)))
    print('  ↑ 「垫后 N 手」= 这个阈值会拦掉多少张实际打出去的牌；')
    print('    「其中原本放铳」= 拦对了多少。比值越高越值。')
    print('=' * 80)


if __name__ == '__main__':
    main()
