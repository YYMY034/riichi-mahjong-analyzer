# -*- coding: utf-8 -*-
"""没听牌的局：到底卡在哪一层（向听分布）。"""
import collections, glob, json, re, sys
sys.stdout.reconfigure(encoding='utf-8')

DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'
best = {}
for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
    d = json.load(open(p, encoding='utf-8'))
    k = (d.get('session_start') or '')[:19]
    if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
        best[k] = (p, d)

RE_SHANTEN = re.compile(r'向听\s*[:：=]?\s*(-?\d+)')
RE_SHANTEN2 = re.compile(r'向听(-?\d)')
rows = []
for k in sorted(best):
    p, d = best[k]
    cur = None
    for e in d['events']:
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            cur = dict(tp=0, sh=[], me=0, ron=0, tsu=0, meld=0, n_dec=0)
            rows.append(cur); continue
        if cur is None: continue
        if '智能分析完成' in m:
            cur['n_dec'] += 1
            if '仍是听牌' in m or '待牌' in m or '听牌' in m:
                cur['tp'] = 1
            mm = RE_SHANTEN.search(m) or RE_SHANTEN2.search(m)
            if mm:
                try: cur['sh'].append(int(mm.group(1)))
                except: pass
        if '🎧 听牌' in m: cur['tp'] = 1
        if '我已立直' in m: cur['tp'] = 1
        if re.search(r'🎉 我(荣和|自摸)', m): cur['me'] = 1
        if re.search(r'🎉 玩家\d荣和', m): cur['ron'] = 1
        if re.search(r'🎉 玩家\d自摸', m): cur['tsu'] = 1
        if re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m): cur['meld'] = 1

nt = [r for r in rows if not r['tp']]
c = collections.Counter()
for r in nt:
    last = r['sh'][-1] if r['sh'] else None
    c[last] += 1
print('没听牌的局 %d 局，最终向听分布：' % len(nt))
for k2 in sorted(x for x in c if x is not None):
    print('   向听 %-3d  %3d 局 (%.0f%%)' % (k2, c[k2], 100.0 * c[k2] / len(nt)))
if c[None]:
    print('   无向听记录 %3d 局' % c[None])
best_sh = collections.Counter(min(r['sh']) if r['sh'] else None for r in nt)
print()
print('这些局「最好时」的向听：')
for k2 in sorted(x for x in best_sh if x is not None):
    print('   向听 %-3d  %3d 局 (%.0f%%)' % (k2, best_sh[k2], 100.0 * best_sh[k2] / len(nt)))
print()
print('其中：有副露 %d 局  他家荣和 %d  他家自摸 %d'
      % (sum(1 for r in nt if r['meld']), sum(1 for r in nt if r['ron']),
         sum(1 for r in nt if r['tsu'])))
