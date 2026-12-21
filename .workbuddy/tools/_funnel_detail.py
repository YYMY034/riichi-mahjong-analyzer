# -*- coding: utf-8 -*-
"""今天逐局明细：立直局结果 / 放铳局我在什么状态。"""
import collections, glob, json, re, sys
sys.stdout.reconfigure(encoding='utf-8')

best = {}
for p in sorted(glob.glob('logs/replay_20261031_*_game_end.json')):
    d = json.load(open(p, encoding='utf-8'))
    k = (d.get('session_start') or '')[:19]
    if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
        best[k] = (p, d)

rows = []
for k in sorted(best):
    p, d = best[k]
    cur = None
    for e in d['events']:
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            cur = dict(sess=k, tp=0, ri=0, me=0, ron=0, tsu=0, meld=0,
                       guard_leak=0, furiten=0, noyaku=0, kyoku=m[:80])
            rows.append(cur)
            continue
        if cur is None:
            continue
        if '智能分析完成' in m and ('仍是听牌' in m or '待牌' in m):
            cur['tp'] = 1
        if '我已立直' in m:
            cur['ri'] = 1
        if re.search(r'🎉 我(荣和|自摸)', m):
            cur['me'] = 1
        if re.search(r'🎉 玩家\d荣和', m):
            cur['ron'] = 1
        if re.search(r'🎉 玩家\d自摸', m):
            cur['tsu'] = 1
        if re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m):
            cur['meld'] = 1
        if '被下游层抬回' in m:
            cur['guard_leak'] += 1
        if '振听标注' in m:
            cur['furiten'] += 1
        if '无役' in m:
            cur['noyaku'] += 1

print('总局数 %d' % len(rows))
print()
def cross(name, key):
    g = collections.Counter()
    for r in rows:
        if r[key]:
            out = '我和' if r['me'] else ('他荣' if r['ron'] else ('他摸' if r['tsu'] else '流局'))
            g[out] += 1
    n = sum(g.values())
    print('%s  共 %d 局：%s' % (name, n,
          '  '.join('%s %d(%.0f%%)' % (k2, g[k2], 100.0 * g[k2] / max(1, n))
                    for k2 in ('我和', '他荣', '他摸', '流局'))))
    return g

cross('【立直局】', 'ri')
cross('【有副露的局】', 'meld')
cross('【全程没听牌的局】', None) if False else None

no_tp = [r for r in rows if not r['tp']]
g = collections.Counter('我和' if r['me'] else ('他荣' if r['ron'] else ('他摸' if r['tsu'] else '流局')) for r in no_tp)
print('【没听牌的局】 共 %d 局：%s' % (len(no_tp),
      '  '.join('%s %d(%.0f%%)' % (k2, g[k2], 100.0 * g[k2] / max(1, len(no_tp)))
                for k2 in ('我和', '他荣', '他摸', '流局'))))
print()
print('守门「被下游层抬回」出现次数合计 %d' % sum(r['guard_leak'] for r in rows))
print('振听标注出现次数合计 %d' % sum(r['furiten'] for r in rows))
