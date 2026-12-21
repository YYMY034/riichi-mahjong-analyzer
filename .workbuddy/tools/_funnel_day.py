# -*- coding: utf-8 -*-
"""逐日「局级漏斗」：听牌率 / 立直率 / 和率 / 放铳率 / 被自摸率。
数据源：每个 session 只取 events 最多的那个 replay（累积快照，避免重复计数）。"""
import collections, glob, json, os, re, sys
sys.stdout.reconfigure(encoding='utf-8')

DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'

best = {}
for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
    try:
        d = json.load(open(p, encoding='utf-8'))
    except Exception:
        continue
    k = (d.get('session_start') or '')[:19]
    if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
        best[k] = (p, d)

RE_INIT = re.compile(r'对局初始化')
RE_AN = re.compile(r'智能分析完成')
RE_TP = re.compile(r'仍是听牌|待牌')
RE_RI = re.compile(r'我已立直')
RE_ME = re.compile(r'🎉 我(荣和|自摸)')
RE_RON = re.compile(r'🎉 玩家\d荣和')
RE_TSU = re.compile(r'🎉 玩家\d自摸')
RE_MELD = re.compile(r'🤖 自动(吃|碰|大明杠|暗杠)')
RE_NOMELD = re.compile(r'自动跳过吃/碰/杠')
RE_FURITEN = re.compile(r'振听标注')

tot = collections.Counter()
print('=' * 100)
print('逐局漏斗（%s）' % DAY)
print('=' * 100)
print('%-20s %4s %5s %6s %6s %6s %6s %6s %6s' % (
    'session', '局', '有分析', '曾听牌', '曾立直', '副露局', '我和', '被荣和', '被自摸'))
for k in sorted(best):
    p, d = best[k]
    R = []
    cur = None
    for e in d['events']:
        m = (e.get('details') or {}).get('message') or ''
        if RE_INIT.search(m):
            cur = dict(an=0, tp=0, ri=0, me=0, ron=0, tsu=0, meld=0)
            R.append(cur)
            continue
        if cur is None:
            continue
        if RE_AN.search(m):
            cur['an'] += 1
            if RE_TP.search(m):
                cur['tp'] = 1
        if RE_RI.search(m):
            cur['ri'] = 1
        if RE_ME.search(m):
            cur['me'] = 1
        if RE_RON.search(m):
            cur['ron'] = 1
        if RE_TSU.search(m):
            cur['tsu'] = 1
        if RE_MELD.search(m):
            cur['meld'] = 1
    n = len(R)
    if not n:
        continue
    f = lambda key: sum(r[key] for r in R)
    print('%-20s %4d %5d %6.0f%% %6.0f%% %6.0f%% %6.0f%% %6.0f%% %6.0f%%' % (
        k, n, f('an'), 100.0 * f('tp') / n, 100.0 * f('ri') / n,
        100.0 * f('meld') / n, 100.0 * f('me') / n,
        100.0 * f('ron') / n, 100.0 * f('tsu') / n))
    for key in ('an', 'tp', 'ri', 'meld', 'me', 'ron', 'tsu'):
        tot[key] += f(key)
    tot['n'] += n

n = max(1, tot['n'])
print('-' * 100)
print('%-20s %4d %5d %6.0f%% %6.0f%% %6.0f%% %6.0f%% %6.0f%% %6.0f%%' % (
    '合计', tot['n'], tot['an'], 100.0 * tot['tp'] / n, 100.0 * tot['ri'] / n,
    100.0 * tot['meld'] / n, 100.0 * tot['me'] / n,
    100.0 * tot['ron'] / n, 100.0 * tot['tsu'] / n))
print()
print('  听牌→和 转化 %.0f%%（听牌 %d 局，和 %d 局）'
      % (100.0 * tot['me'] / max(1, tot['tp']), tot['tp'], tot['me']))
print('  被和合计 %.0f%%（荣和 %d + 自摸 %d）'
      % (100.0 * (tot['ron'] + tot['tsu']) / n, tot['ron'], tot['tsu']))
