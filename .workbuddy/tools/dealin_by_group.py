import sys, os, re, glob
sys.stdout.reconfigure(encoding='utf-8')
LOGS = sys.argv[1]
days = sys.argv[2].split(',')
rx_final = re.compile(r'\[DECIDE\] \[FINAL\] 最终出牌 (\S+?)｜危险 (\d+)（本巡最低 (\d+)）｜向听(\d+)')
rx_inj = re.compile(r'\[PLAY\] 注入出牌 (\S+?) → (\S+?)（')
rx_hule = re.compile(r'\[HULE\] 和牌：玩家(\d+) (荣和|自摸) ｜胡牌 (\S+?)｜')
rx_snap = re.compile(r'判据\[出推荐\] 手牌\[.*?\] \d+张 .*?立直(\d)人')
rows = []
for day in days:
    lines = open(os.path.join(LOGS, 'auto_debug_%s.log' % day), encoding='utf-8', errors='replace').read().split('\n')
    cur = None; ako_tags = []; own_ri = False; last_ri_n = None
    for i, l in enumerate(lines):
        if '[AKO]' in l:
            if '防守否决：' in l: ako_tags.append('veto')
            elif '弃和否决：' in l: ako_tags.append('foldveto')
            elif '否决换问：' in l: ako_tags.append('ako2')
            elif '接管出牌：' in l: ako_tags.append('ako_take')
            elif '同意 Top1' in l: ako_tags.append('agree')
            elif '补打接管' in l or '回退' in l or '维持原推荐' in l or '未就绪' in l or '不在候选表' in l: ako_tags.append('fallback')
        if '排程检查：' in l:
            own_ri = '立直=True' in l
        m = rx_final.search(l)
        if m:
            cur = dict(day=day, t=l[1:13], tile=m.group(1), d=int(m.group(2)), dmin=int(m.group(3)), sh=int(m.group(4)), tags=ako_tags or ['none'], own_ri=own_ri, line=i)
            ako_tags = []; own_ri = False
            continue
        mi = rx_inj.search(l)
        if mi and cur is not None and mi.group(1) == cur['tile']:
            cur['code'] = mi.group(2); cur['inj'] = i
            for k in range(i + 1, min(i + 500, len(lines))):
                lk = lines[k]
                if '[HULE]' in lk:
                    mh = rx_hule.search(lk)
                    cur['hule'] = (mh.group(1), mh.group(2), mh.group(3)) if mh else ('?', '?', '?')
                    break
                if '最终出牌' in lk or '[NEWROUND]' in lk or '新局' in lk:
                    break
            if 'hule' in cur:
                w, how, tile = cur['hule']
                cur['dealin'] = (how == '荣和' and tile == cur['code'])
            else:
                cur['dealin'] = False
            for k in range(cur['inj'], max(0, cur['inj'] - 12), -1):
                ms = rx_snap.search(lines[k])
                if ms: cur['rin'] = int(ms.group(1)); break
            cur.setdefault('rin', -1)
            rows.append(cur); cur = None
def grp(r):
    if 'veto' in r['tags']: return '1 防守否决→打我们的牌'
    if 'foldveto' in r['tags']: return '1 防守否决→打我们的牌'
    if 'ako2' in r['tags']: return '2 否决换问→ako第二顺位'
    if 'ako_take' in r['tags']: return '3 ako接管'
    if 'agree' in r['tags']: return '4 ako同意我方Top1'
    return '5 无ako裁决'
def bucket(d):
    return '危0-3' if d <= 3 else ('危4-7' if d <= 7 else '危8+')
print('own discard decisions parsed:', len(rows), 'days', days)
rs = [r for r in rows if not r['own_ri'] and r['code'] != '?']
from collections import defaultdict
agg = defaultdict(lambda: [0, 0])
for r in rs:
    agg[(grp(r), bucket(r['d']))][0] += 1
    agg[(grp(r), bucket(r['d']))][1] += 1 if r['dealin'] else 0
print('%-28s %-6s %6s %6s %7s' % ('组', '危档', '出牌数', '当巡放铳', '放铳率'))
for k in sorted(agg):
    n, dl = agg[k]
    print('%-28s %-6s %6d %6d %6.2f%%' % (k[0], k[1], n, dl, 100.0 * dl / n))
print()
for ri in (0, 1):
    print('== 立直家数 == %d' % ri)
    agg2 = defaultdict(lambda: [0, 0])
    for r in rs:
        if r['rin'] != ri: continue
        agg2[(grp(r), bucket(r['d']))][0] += 1
        agg2[(grp(r), bucket(r['d']))][1] += 1 if r['dealin'] else 0
    for k in sorted(agg2):
        n, dl = agg2[k]
        if n >= 8: print('%-28s %-6s %6d %6d %6.2f%%' % (k[0], k[1], n, dl, 100.0 * dl / n))
v = [r for r in rs if grp(r).startswith('1')]
print('\n防守否决组 明细: n=%d 放铳=%d' % (len(v), sum(1 for r in v if r['dealin'])))
for r in v:
    if r['dealin']: print('  ', r['day'], r['t'], r['tile'], '危', r['d'], '本巡最低', r['dmin'], '向听', r['sh'], '立直', r['rin'], '家')
