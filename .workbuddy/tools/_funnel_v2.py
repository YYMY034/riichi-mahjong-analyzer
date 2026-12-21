# -*- coding: utf-8 -*-
"""逐局漏斗 v2 —— 更稳的听牌判定 + 放铳归因。

听牌判定（任一命中即算本局到过听牌）：
  1) 「🧠 智能分析完成」里出现「仍是听牌」或「待牌」
  2) 「🎧 听牌」
  3) 「📌 [雀魂] 我已立直」
"""
import collections, glob, json, re, sys
sys.stdout.reconfigure(encoding='utf-8')

DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'
WANT = sys.argv[2] if len(sys.argv) > 2 else ''

best = {}
for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
    d = json.load(open(p, encoding='utf-8'))
    k = (d.get('session_start') or '')[:19]
    if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
        best[k] = (p, d)

rows = []
for k in sorted(best):
    if WANT and WANT not in k:
        continue
    p, d = best[k]
    cur = None
    for e in d['events']:
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            cur = dict(sess=k, tp=0, ri=0, me=0, ron=0, tsu=0, meld=0,
                       n_dec=0, n_tpmsg=0, n_ri_msg=0, n_ron=0, n_tsu=0,
                       n_meld=0, n_noyaku=0, ts=e.get('timestamp'))
            rows.append(cur)
            continue
        if cur is None:
            continue
        if '智能分析完成' in m:
            cur['n_dec'] += 1
            if '仍是听牌' in m or '待牌' in m:
                cur['tp'] = 1
                cur['n_tpmsg'] += 1
        if '🎧 听牌' in m:
            cur['tp'] = 1
            cur['n_tpmsg'] += 1
            if '无役' in m:
                cur['n_noyaku'] += 1
        if '我已立直' in m or '立直判断 [✅推荐立直]' in m:
            cur['ri'] = 1
        if '我已立直' in m:
            cur['n_ri_msg'] += 1
        if re.search(r'🎉 我(荣和|自摸)', m):
            cur['me'] += 1
        if re.search(r'🎉 玩家\d荣和', m):
            cur['ron'] = 1
            cur['n_ron'] += 1
        if re.search(r'🎉 玩家\d自摸', m):
            cur['tsu'] = 1
            cur['n_tsu'] += 1
        if re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m):
            cur['meld'] = 1
            cur['n_meld'] += 1

n = len(rows)
f = lambda key: sum(1 for r in rows if r[key])
g = lambda key: sum(r[key] for r in rows)
print('=' * 92)
print('逐局漏斗 v2（%s%s）  总局数 %d' % (DAY, ' / ' + WANT if WANT else '', n))
print('=' * 92)
print('  到过听牌       %3d 局 (%.0f%%)' % (f('tp'), 100.0 * f('tp') / n))
print('  宣告立直       %3d 局 (%.0f%%)' % (f('ri'), 100.0 * f('ri') / n))
print('  有副露         %3d 局 (%.0f%%)' % (f('meld'), 100.0 * f('meld') / n))
print('  我和           %3d 局 (%.0f%%)' % (f('me'), 100.0 * f('me') / n))
print('  他家荣和       %3d 局 (%.0f%%)' % (f('ron'), 100.0 * f('ron') / n))
print('  他家自摸       %3d 局 (%.0f%%)' % (f('tsu'), 100.0 * f('tsu') / n))
print('  无人和(流局等) %3d 局 (%.0f%%)' % (n - f('me') - f('ron') - f('tsu'),
      100.0 * (n - f('me') - f('ron') - f('tsu')) / n))
print()
print('  【关键转化】')
tp = max(1, f('tp'))
print('    听牌 → 和      %.0f%%   (%d/%d)' % (100.0 * f('me') / tp, f('me'), f('tp')))
ri_tp = [r for r in rows if r['ri'] and r['tp']]
print('    立直局里和了   %.0f%%   (%d/%d)'
      % (100.0 * sum(1 for r in ri_tp if r['me']) / max(1, len(ri_tp)),
         sum(1 for r in ri_tp if r['me']), len(ri_tp)))
nt = [r for r in rows if not r['tp']]
print('    没听牌的局     %d 局 (%.0f%%)，其中他家和 %d 局'
      % (len(nt), 100.0 * len(nt) / n,
         sum(1 for r in nt if r['ron'] or r['tsu'])))
print()
print('  【听牌质量的信号】')
print('    带「无役」标注的听牌提示  %d 条' % g('n_noyaku'))
print('    分析次数合计 %d（均 %.1f 次/局）' % (g('n_dec'), g('n_dec') / n))
