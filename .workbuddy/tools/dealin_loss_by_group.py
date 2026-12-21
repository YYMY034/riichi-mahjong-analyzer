import json, sys, glob, re, os, time
from collections import defaultdict
sys.stdout.reconfigure(encoding='utf-8')
LOGS = sys.argv[1]
days = sys.argv[2].split(',')
hules = []
for fn in sorted(glob.glob(os.path.join(LOGS, 'replay_*_game_end.json'))):
    try: d = json.load(open(fn, encoding='utf-8'))
    except Exception: continue
    ms = d.get('my_seat_no')
    for s in d.get('score_history') or []:
        if s.get('tag') == 'hule' and s.get('delta'):
            hules.append((s['ts'], s['delta'], ms, os.path.basename(fn)))
rx_final = re.compile(r'\[DECIDE\] \[FINAL\] 最终出牌 (\S+?)｜危险 (\d+)（本巡最低 (\d+)）｜向听(\d+)')
rx_inj = re.compile(r'\[PLAY\] 注入出牌 (\S+?) → (\S+?)（')
rx_hule = re.compile(r'\[HULE\] 和牌：玩家(\d+) (荣和|自摸) ｜胡牌 (\S+?)｜')
rows = []
for day in days:
    y, m, dd = int(day[:4]), int(day[4:6]), int(day[6:])
    lines = open(os.path.join(LOGS, 'auto_debug_%s.log' % day), encoding='utf-8', errors='replace').read().split('\n')
    cur = None; tags = []; own_ri = False
    for i, l in enumerate(lines):
        if '[AKO]' in l:
            if '防守否决：' in l or '弃和否决：' in l: tags.append('veto')
            elif '否决换问：' in l: tags.append('ako2')
            elif '接管出牌：' in l: tags.append('ako_take')
            elif '同意 Top1' in l: tags.append('agree')
        if '排程检查：' in l: own_ri = '立直=True' in l
        mf = rx_final.search(l)
        if mf:
            cur = dict(day=day, t=l[1:9], tile=mf.group(1), d=int(mf.group(2)), sh=int(mf.group(4)), tags=tags or ['none'], own_ri=own_ri)
            tags = []; own_ri = False; continue
        mi = rx_inj.search(l)
        if mi and cur and mi.group(1) == cur['tile']:
            cur['code'] = mi.group(2)
            hh, mm, ss = [int(x) for x in cur['t'].split(':')]
            cur['epoch'] = time.mktime((y, m, dd, hh, mm, ss, 0, 0, -1))
            for k in range(i + 1, min(i + 500, len(lines))):
                lk = lines[k]
                if '[HULE]' in lk:
                    mh = rx_hule.search(lk)
                    cur['hule'] = (mh.group(2), mh.group(3)) if mh else None
                    break
                if '最终出牌' in lk or '[NEWROUND]' in lk: break
            cur['dealin'] = bool(cur.get('hule') and cur['hule'][0] == '荣和' and cur['hule'][1] == cur['code'])
            rows.append(cur); cur = None
def grp(r):
    if 'veto' in r['tags']: return '1 防守否决→我们的牌'
    if 'ako2' in r['tags']: return '2 否决换问→ako第二顺位'
    if 'ako_take' in r['tags']: return '3 ako接管'
    if 'agree' in r['tags']: return '4 ako同意'
    return '5 无ako裁决'
def loss_of(r):
    best = None
    for ts, delta, ms, fn in hules:
        if abs(ts - r['epoch']) <= 6.0 and ms is not None and ms < len(delta):
            v = -delta[ms]
            if v > 0 and (best is None or abs(ts - r['epoch']) < best[0]): best = (abs(ts - r['epoch']), v)
    return best[1] if best else None
agg = defaultdict(lambda: [0, 0, 0, 0])
for r in rows:
    if r['own_ri']: continue
    g = grp(r); a = agg[g]
    a[0] += 1
    if r['dealin']:
        a[1] += 1
        v = loss_of(r)
        if v is not None: a[2] += v; a[3] += 1
print('%-24s %7s %8s %14s %s' % ('组', '出牌数', '当巡点炮', '点炮损失合计', '对上笔数'))
for g in sorted(agg):
    n, dl, loss, k = agg[g]
    print('%-24s %7d %8d %14d %d' % (g, n, dl, loss, k))
print('--- 防守否决组点炮明细 ---')
for r in rows:
    if r['dealin'] and grp(r).startswith('1'):
        print('  ', r['day'], r['t'], r['tile'], '危', r['d'], '损失', loss_of(r))
