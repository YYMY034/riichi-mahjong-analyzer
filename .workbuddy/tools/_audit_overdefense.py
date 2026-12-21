# -*- coding: utf-8 -*-
"""【r57.84 诊断】量化「防守过头」两个层面的影响面

层面 1：进张护栏把**低 danger** 候选换成**高 danger** 候选的次数
        （这层完全不看 danger ⇒ 可能把守门选出的安全牌换回危险牌）
层面 2：「否决向听优先」实例里，有多少是**已听牌 + 保向听组唯一**
        （这种情形下"否决"= 直接拆听牌，无替代）

用法：python _audit_overdefense.py <log 文件...>
"""
import re
import sys
import os

RE_UK = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[UKEIRE\] 进张护栏：Top1 (?P<a>\S+) → (?P<b>\S+)'
    r'（进张 (?P<ua>\d+) → (?P<ub>\d+)，少 (?P<pct>\d+)%）')
RE_TABLE = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[DEFENSE\] 候选危险度全表\(阈值(?P<thr>\d+),'
    r' 共(?P<n>\d+)张\)：(?P<body>.*)')
RE_VETO = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[DEFENSE\] 保向听组全是危险牌\((?P<keep>[^)]*)\)'
    r'且明显超线\(危险(?P<dk>\d+) >= 门槛(?P<thr>\d+)\)，'
    r'退向听里有安全牌\(危险(?P<dd>\d+)\) ⇒ 否决向听优先')
RE_LIFT = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[DEFENSE\] 保向听组全是危险牌\((?P<keep>[^)]*)\)'
    r'但牌山还剩 (?P<tl>\S+) 张 ⇒ 维持向听优先')
RE_PLAY = re.compile(r'\[(?P<t>[\d:.]+)\] \[PLAY\] 注入出牌 (?P<tile>\S+)')
RE_TENPAI = re.compile(r'\[(?P<t>[\d:.]+)\] \[AUTO\] 🎧 听牌')
RE_DEAD = re.compile(r'\[(?P<t>[\d:.]+)\] \[DEFENSE\] 场况弃和')


def parse_table(body):
    """'1筒:9 7条:9(Δ向听+1) 6筒:8(Δ向听+1)' → {'1筒':9, ...}"""
    out = {}
    for tok in body.split():
        if ':' not in tok:
            continue
        name, val = tok.split(':', 1)
        val = val.split('(')[0].strip()
        try:
            out[name] = int(val)
        except ValueError:
            pass
    return out


def ts_key(t):
    """'18:58:12.630' → 秒"""
    try:
        h, m, s = t.split(':')
        return int(h) * 3600 + int(m) * 60 + float(s)
    except Exception:
        return None


def audit(path):
    lines = open(path, 'r', encoding='utf-8', errors='replace').read().splitlines()

    uk_events = []     # 进张护栏换牌
    tables = []        # 候选危险度全表
    vetoes = []        # 否决向听优先
    lifts = []         # 维持向听优先
    plays = []         # 实际出牌
    tenpai_marks = []  # 听牌标记
    dead_marks = []    # 场况弃和

    for ln in lines:
        m = RE_UK.search(ln)
        if m:
            uk_events.append(m)
            continue
        m = RE_TABLE.search(ln)
        if m:
            tables.append((m, parse_table(m.group('body'))))
            continue
        m = RE_VETO.search(ln)
        if m:
            vetoes.append(m)
            continue
        m = RE_LIFT.search(ln)
        if m:
            lifts.append(m)
            continue
        m = RE_PLAY.search(ln)
        if m:
            plays.append(m)
            continue
        m = RE_TENPAI.search(ln)
        if m:
            tenpai_marks.append(m)
            continue
        m = RE_DEAD.search(ln)
        if m:
            dead_marks.append(m)
            continue

    # ---------- 层面 1：进张护栏的 danger 归因 ----------
    up = 0        # 换牌后 danger 变高
    down = 0      # 换牌后 danger 变低
    same = 0
    matched = 0
    bad_examples = []
    for m in uk_events:
        t = ts_key(m.group('t'))
        if t is None:
            continue
        # 找时间上最接近、且不晚于本事件 5 秒的"候选危险度全表"
        best = None
        for tm, tbl in tables:
            tt = ts_key(tm.group('t'))
            if tt is None or tt > t + 0.5:
                continue
            if t - tt > 30:
                continue
            if best is None or tt > ts_key(best[0].group('t')):
                best = (tm, tbl)
        if best is None:
            continue
        tbl = best[1]
        a, b = m.group('a'), m.group('b')
        if a not in tbl or b not in tbl:
            continue
        matched += 1
        da, db = tbl[a], tbl[b]
        if db > da:
            up += 1
            if len(bad_examples) < 12:
                bad_examples.append(
                    (m.group('t'), a, da, b, db, best[0].group('thr'),
                     m.group('ua'), m.group('ub')))
        elif db < da:
            down += 1
        else:
            same += 1

    # ---------- 层面 2：否决向听优先的形态 ----------
    veto_unique = []     # 保向听组只有 1 张
    veto_multi = []
    for m in vetoes:
        keep = [x for x in m.group('keep').split('/') if x]
        (veto_unique if len(keep) == 1 else veto_multi).append(m)

    print('=' * 78)
    print(' %s' % os.path.basename(path))
    print('=' * 78)
    print(' 进张护栏换牌总数            ：%d' % len(uk_events))
    print('   其中能匹配到危险度全表    ：%d' % matched)
    print('   换牌后 danger **变高**     ：%d  ★防守过头候选★'
          % up)
    print('   换牌后 danger 变低         ：%d' % down)
    print('   换牌后 danger 不变         ：%d' % same)
    if bad_examples:
        print('   --- danger 变高的样例（时间 / Top1旧(危险) → 新(危险) / '
              '守门阈值 / 进张）---')
        for e in bad_examples:
            print('     %s  %s(%d) → %s(%d)  阈值%s  进张 %s→%s'
                  % (e[0], e[1], e[2], e[3], e[4], e[5], e[6], e[7]))

    print()
    print(' 「否决向听优先」总数         ：%d' % len(vetoes))
    print('   保向听组**只有 1 张**      ：%d  ★= 直接拆听牌，无替代★'
          % len(veto_unique))
    print('   保向听组多张（可选别的）   ：%d' % len(veto_multi))
    print(' 「维持向听优先」总数         ：%d' % len(lifts))
    print(' 听牌标记 / 场况弃和          ：%d / %d'
          % (len(tenpai_marks), len(dead_marks)))
    print()

    # ---------- 关联：否决实例之后是否走向了"场况弃和" ----------
    if veto_unique:
        print(' --- 保向听组唯一的「否决」实例 ＋ 其后 6 秒内是否触发场况弃和 ---')
        for m in veto_unique:
            t = ts_key(m.group('t'))
            hit = any(ts_key(d.group('t')) is not None
                      and 0 <= ts_key(d.group('t')) - t <= 6
                      for d in dead_marks)
            print('   %s  保向听=%s 危险%d 门槛%d 退向听最安全%d%s'
                  % (m.group('t'), m.group('keep'), int(m.group('dk')),
                     int(m.group('thr')), int(m.group('dd')),
                     '  ⇒ 之后 6 秒内【场况弃和】' if hit else ''))
    print()
    return {
        'uk': len(uk_events), 'uk_matched': matched, 'uk_up': up,
        'uk_down': down, 'uk_same': same,
        'veto': len(vetoes), 'veto_unique': len(veto_unique),
        'lift': len(lifts),
    }


def main():
    files = sys.argv[1:] or [
        'logs/auto_debug_20261028.log',
        'logs/auto_debug_20261029.log',
        'logs/auto_debug_20261030.log',
    ]
    tot = {}
    for f in files:
        if not os.path.exists(f):
            print('[skip] %s 不存在' % f)
            continue
        r = audit(f)
        for k, v in r.items():
            tot[k] = tot.get(k, 0) + v
    print('=' * 78)
    print(' 合计')
    print('=' * 78)
    for k in ('uk', 'uk_matched', 'uk_up', 'uk_down', 'uk_same',
              'veto', 'veto_unique', 'lift'):
        print(' %-14s %d' % (k, tot.get(k, 0)))
    up = tot.get('uk_up', 0)
    mt = tot.get('uk_matched', 0)
    if mt:
        print(' → 进张护栏换牌中 %.1f%% 把 danger 换高了' % (100.0 * up / mt))


if __name__ == '__main__':
    main()
