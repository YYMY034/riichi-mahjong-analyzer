# -*- coding: utf-8 -*-
"""跨天一致的交叉表：立直 × 副露 × 结果。

★为什么换口径★
10-29/10-30 的 events 里**完全没有**「仍是听牌」「🎧 听牌」这类文案
（r57.8x 才加），所以拿它们判「到过听牌」会得出 0~5% 的假数据，
跨天四象限对比不成立。这里只用三条**从 10-26 起就存在**的硬信号：

  立直   「📌 [雀魂] 我已立直」
  副露   「🤖 自动吃/碰/大明杠/暗杠」
  和了权 「📡 [雀魂] 服务器允许的操作: …荣和/自摸」
  结果   score_history 的 delta[my_seat]（不依赖 events，最可靠）
"""
import collections, glob, json, re, sys
sys.stdout.reconfigure(encoding='utf-8')

DAYS = sys.argv[1:] or ['20261026', '20261027', '20261028',
                        '20261029', '20261030', '20261031']

RE_RI = re.compile(r'我已立直')
RE_MELD = re.compile(r'🤖 自动(吃|碰|大明杠|暗杠)')
RE_CANWIN = re.compile(r'服务器允许的操作:.*(荣和|自摸)')

print('%-10s %5s | %6s %6s | %6s %6s | %s' % (
    '日期', '局', '立直局', '立直和', '副露局', '副露和', '和了权/局'))
print('-' * 78)
grand = collections.Counter()
detail = {}
for DAY in DAYS:
    best = {}
    for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        if d.get('final_rank') is None:
            continue
        k = (d.get('session_start') or '')[:19]
        if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
            best[k] = (p, d)
    rounds = []
    for k in best:
        d = best[k][1]
        me = d.get('my_seat_no')
        sh = d.get('score_history') or []
        # 按 new_round 切局，把结果按顺序喂给 events 切的局
        results = []
        cur = False
        for s in sh:
            t = s.get('tag')
            if t == 'new_round':
                cur = True
            elif t in ('hule', 'liuju'):
                if not cur:
                    continue
                cur = False
                if t == 'liuju':
                    results.append('流局')
                    continue
                dl = s.get('delta') or []
                v = dl[me] if me is not None and me < len(dl) else 0
                if v > 0:
                    results.append('和')
                elif v < 0:
                    results.append('被荣' if sum(1 for x in dl if x < 0) == 1 else '被摸')
                else:
                    results.append('其他')
        # events 切局
        r2 = []
        cur = None
        for e in d['events']:
            m = (e.get('details') or {}).get('message') or ''
            if '对局初始化' in m:
                cur = dict(ri=0, meld=0, canwin=0)
                r2.append(cur)
                continue
            if cur is None:
                continue
            if RE_RI.search(m):
                cur['ri'] += 1
            if RE_MELD.search(m):
                cur['meld'] += 1
            if RE_CANWIN.search(m):
                cur['canwin'] += 1
        # 对齐（局数应相同；不等时以 events 为准，结果补 None）
        for i, r in enumerate(r2):
            r['res'] = results[i] if i < len(results) else None
        rounds.extend(r2)

    n = len(rounds)
    if not n:
        continue
    ri = [r for r in rounds if r['ri'] > 0]
    ml = [r for r in rounds if r['meld'] > 0]
    cw = [r for r in rounds if r['canwin'] > 0]
    f = lambda g: (len(g), sum(1 for r in g if r['res'] == '和'))
    a, b = f(ri); c, e2 = f(ml)
    print('%-10s %5d | %6d %6.0f%% | %6d %6.0f%% | %d/%d (%.0f%%)' % (
        DAY, n, a, 100.0 * b / max(1, a), c, 100.0 * e2 / max(1, c),
        len(cw), n, 100.0 * len(cw) / n))
    grand['n'] += n
    grand['ri'] += a; grand['riw'] += b
    grand['ml'] += c; grand['mlw'] += e2
    grand['cw'] += len(cw)
    detail[DAY] = rounds

print('-' * 78)
print('%-10s %5d | %6d %6.0f%% | %6d %6.0f%% | %d/%d (%.0f%%)' % (
    '合计', grand['n'], grand['ri'], 100.0 * grand['riw'] / max(1, grand['ri']),
    grand['ml'], 100.0 * grand['mlw'] / max(1, grand['ml']),
    grand['cw'], grand['n'], 100.0 * grand['cw'] / max(1, grand['n'])))

print()
print('=' * 78)
print('四格：立直 × 副露（跨天合计，结果用 score_history）')
print('=' * 78)
print('%-26s %6s %8s %8s %8s %8s' % ('格子', '局数', '和率', '被荣和', '被自摸', '流局/其他'))
allr = [r for r in detail.values() for r in detail.keys()] if False else \
       [r for k in detail for r in detail[k]]
for label, pred in (
        ('立直 + 没副露', lambda r: r['ri'] > 0 and r['meld'] == 0),
        ('立直 + 有副露', lambda r: r['ri'] > 0 and r['meld'] > 0),
        ('没立直 + 有副露', lambda r: r['ri'] == 0 and r['meld'] > 0),
        ('没立直 + 没副露', lambda r: r['ri'] == 0 and r['meld'] == 0)):
    g = [r for r in allr if pred(r)]
    m = len(g)
    if not m:
        continue
    c = collections.Counter(r['res'] for r in g)
    print('%-26s %6d %7.0f%% %7.0f%% %7.0f%% %7.0f%%' % (
        label, m, 100.0 * c['和'] / m, 100.0 * c['被荣'] / m,
        100.0 * c['被摸'] / m, 100.0 * (m - c['和'] - c['被荣'] - c['被摸']) / m))
