import json, subprocess, sys, os, glob, re, time
from collections import Counter, defaultdict
sys.stdout.reconfigure(encoding='utf-8')
AKO, LOGS = sys.argv[1], sys.argv[2]
DAYS = sys.argv[3].split(',')
def kind(t):
    return t[:-1] if t.endswith('r') else t
MJ = {'东':'E','南':'S','西':'W','北':'N','白':'P','发':'F','中':'C'}
def cn2mj(t):
    t = t.replace('红', '')
    return MJ[t] if t in MJ else t[0] + {'万':'m','筒':'p','条':'s'}[t[1]]
name = {'1m':'1万','2m':'2万','3m':'3万','4m':'4万','5m':'5万','6m':'6万','7m':'7万','8m':'8万','9m':'9万',
        '1p':'1筒','2p':'2筒','3p':'3筒','4p':'4筒','5p':'5筒','6p':'6筒','7p':'7筒','8p':'8筒','9p':'9筒',
        '1s':'1条','2s':'2条','3s':'3条','4s':'4条','5s':'5条','6s':'6条','7s':'7条','8s':'8条','9s':'9条',
        'E':'东','S':'南','W':'西','N':'北','P':'白','F':'发','C':'中'}
PATTERNS = [
    ('防守否决', re.compile(r'\[AKO\] 防守否决：akochan (\S+?)\(危(\d+)\) 比我们的 (\S+?)\(危(\d+)\)')),
    ('弃和否决', re.compile(r'\[AKO\] 弃和否决：弃和中 akochan (\S+?)\(危(\d+)\) 比弃和推荐 (\S+?)\(危(\d+)\)')),
    ('拆听否决', re.compile(r'\[AKO\] 拆听否决：akochan (\S+?)\(打后(\d)向\) 会退听，我们的 (\S+?)\(打后0向\)')),
    ('进听否决', re.compile(r'\[AKO\] 进听否决：akochan (\S+?)\(打后(\d)向,活(\d+)\) 退听仅换 (\d+) 张活张 ⇒ 保我们的 (\S+?)\(打后1向,活(\d+)\)')),
    ('换听变窄否决', re.compile(r'\[AKO\] 换听变窄否决：akochan (\S+?)\(听(\d+)种\) 比我们的 (\S+?)\(听(\d+)种\)')),
]
rx_snap = re.compile(r'判据\[出推荐\] 手牌\[(.*?)\] (\d+)张 .*?剩(\d+)张 .*?Top1=(\S+?)\(')
rx_hule = re.compile(r'\[HULE\] 和牌：玩家(\d+) (荣和|自摸) ｜胡牌 (\S+?)｜')
rx_final = re.compile(r'\[DECIDE\] \[FINAL\] 最终出牌 (\S+?)｜')
hules = []
for fn in sorted(glob.glob(os.path.join(LOGS, 'replay_*_game_end.json'))):
    try: d = json.load(open(fn, encoding='utf-8'))
    except Exception: continue
    ms = d.get('my_seat_no')
    for s in d.get('score_history') or []:
        if s.get('tag') == 'hule' and s.get('delta') and ms is not None and ms < len(s['delta']):
            hules.append((s['ts'], s['delta'][ms]))
events = []
for day in DAYS:
    y, m, dd = int(day[:4]), int(day[4:6]), int(day[6:])
    lines = open(os.path.join(LOGS, 'auto_debug_%s.log' % day), encoding='utf-8', errors='replace').read().split('\n')
    for n, l in enumerate(lines):
        if '[AKO]' not in l or '否决' not in l:
            continue
        for vtype, rx in PATTERNS:
            mv = rx.search(l)
            if not mv:
                continue
            if vtype in ('防守否决', '弃和否决'):
                ako, our = mv.group(1), mv.group(3)
            elif vtype == '拆听否决':
                ako, our = mv.group(1), mv.group(3)
            elif vtype == '进听否决':
                ako, our = mv.group(1), mv.group(5)
            else:
                ako, our = mv.group(1), mv.group(3)
            snap = None
            for k in range(n + 1, min(n + 60, len(lines))):
                ms = rx_snap.search(lines[k])
                if ms and ms.group(4) == our:
                    snap = ms
                    break
            if not snap:
                break
            hh, mm, ss = [int(x) for x in l[1:9].split(':')]
            ev = dict(day=day, t=l[1:9], vtype=vtype, ako=ako, our=our,
                      hand=[cn2mj(x) for x in snap.group(1).split(' ') if x], wall=int(snap.group(3)),
                      epoch=time.mktime((y, m, dd, hh, mm, ss, 0, 0, -1)), dealt=None)
            for k in range(n + 1, min(n + 900, len(lines))):
                mh = rx_hule.search(lines[k])
                if mh:
                    hms = [int(x) for x in lines[k][1:9].split(':')]
                    hev = time.mktime((y, m, dd, hms[0], hms[1], hms[2], 0, 0, -1))
                    best = None
                    for ts, dv in hules:
                        if abs(ts - hev) <= 6.0 and (best is None or abs(ts - hev) < best[0]):
                            best = (abs(ts - hev), dv)
                    ev['hand_delta'] = best[1] if best else None
                    ev['how'] = mh.group(2)
                    break
            events.append(ev)
            break
index = defaultdict(list)
recs = {}
for day in DAYS:
    path = os.path.join(LOGS, 'ako_record_%s.jsonl' % day)
    if not os.path.isfile(path):
        continue
    with open(path, encoding='utf-8') as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            rec = d.get('record') or []
            if not rec or rec[0].get('type') != 'start_kyoku':
                continue
            recs[(day, i)] = rec
            hand = Counter()
            for x in rec[0]['tehais'][0]:
                hand[x] += 1
            for j, e in enumerate(rec):
                t = e.get('type'); a = e.get('actor')
                if j == 0 or a != 0:
                    continue
                if t == 'tsumo':
                    hand[e['pai']] += 1
                    index[(day, tuple(sorted(kind(x) for x in hand.elements())))].append((i, j))
                elif t == 'dahai':
                    hand[e['pai']] -= 1
                elif t in ('chi', 'pon', 'daiminkan', 'ankan'):
                    for x in e.get('consumed') or []:
                        hand[x] -= 1
                elif t == 'kakan':
                    hand[e['pai']] -= 1
env = dict(os.environ); env['OMP_NUM_THREADS'] = '4'
p = subprocess.Popen([AKO, 'pipe', '_tactics_live.json', '0'], cwd=os.path.dirname(AKO), stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
def w(ev):
    p.stdin.write((json.dumps(ev, separators=(',', ':')) + '\n').encode('utf-8')); p.stdin.flush()
w({'type': 'start_game', 'kyoku_first': 0, 'aka_flag': True})
def last_dahai(mv):
    for m in reversed(mv):
        if m.get('type') == 'dahai':
            return kind(m.get('pai'))
    return None
for e in events:
    cands = index.get((e['day'], tuple(sorted(kind(x) for x in e['hand']))), [])
    if not cands:
        continue
    i, j = cands.pop(0)
    rec = recs[(e['day'], i)]
    w(rec[0])
    for ev2 in rec[1:j + 1]:
        w(ev2)
    w({'type': '__ask2'})
    ranked = json.loads(p.stdout.readline().decode('utf-8', 'replace'))
    sc = {}
    for r in ranked:
        ld = last_dahai(r['moves'])
        if ld is not None and ld not in sc:
            sc[ld] = r['score']
    e['ev_ako'] = sc.get(cn2mj(e['ako']))
    e['ev_our'] = sc.get(cn2mj(e['our']))
    e['ev_best'] = ranked[0]['score'] if ranked else None
p.stdin.close()
try: p.wait(timeout=5)
except Exception: p.kill()
json.dump(events, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '_ako_veto_type_audit.json'), 'w', encoding='utf-8'), ensure_ascii=False)
by = defaultdict(list)
for e in events:
    by[e['vtype']].append(e)
for vt in sorted(by):
    es = by[vt]
    gaps = sorted(e['ev_our'] - e['ev_ako'] for e in es if e.get('ev_ako') is not None and e.get('ev_our') is not None)
    ds = [e['hand_delta'] for e in es if e.get('hand_delta') is not None]
    better = sum(1 for g in gaps if g > 0)
    neg = sum(1 for v in ds if v < 0)
    pos = sum(1 for v in ds if v > 0)
    print('%-10s n=%3d | akochan口径 EV(我们)-EV(ako): 均值 %+.2f 中位 %+.2f 我们更好 %d/%d | 该局结果: 和牌 %d 输分 %d 平 %d 合计 %+d' % (
        vt, len(es), (sum(gaps) / len(gaps)) if gaps else float('nan'), (gaps[len(gaps) // 2] if gaps else float('nan')),
        better, len(gaps), pos, neg, len(ds) - pos - neg, sum(ds)))
print('--- 非防守否决的逐条 ---')
for e in events:
    if e['vtype'] == '防守否决':
        continue
    print('  %s %s %s: ako %s EV %s | 我们 %s EV %s | 该局 %+s' % (
        e['day'], e['t'], e['vtype'], e['ako'], None if e.get('ev_ako') is None else round(e['ev_ako'], 2),
        e['our'], None if e.get('ev_our') is None else round(e['ev_our'], 2), e.get('hand_delta')))
