import json, subprocess, sys, os, glob, re
from collections import Counter, defaultdict
sys.stdout.reconfigure(encoding='utf-8')
AKO, LOGS, DAY = sys.argv[1], sys.argv[2], sys.argv[3]
def kind(t):
    return t[:-1] if t.endswith('r') else t
MJ = {'东':'E','南':'S','西':'W','北':'N','白':'P','发':'F','中':'C'}
def cn2mj(t):
    t = t.replace('红', '')
    if t in MJ: return MJ[t]
    return t[0] + {'万':'m','筒':'p','条':'s'}[t[1]]
name = {'1m':'1万','2m':'2万','3m':'3万','4m':'4万','5m':'5万','6m':'6万','7m':'7万','8m':'8万','9m':'9万',
        '1p':'1筒','2p':'2筒','3p':'3筒','4p':'4筒','5p':'5筒','6p':'6筒','7p':'7筒','8p':'8筒','9p':'9筒',
        '1s':'1条','2s':'2条','3s':'3条','4s':'4条','5s':'5条','6s':'6条','7s':'7条','8s':'8条','9s':'9条',
        'E':'东','S':'南','W':'西','N':'北','P':'白','F':'发','C':'中'}
def cn(t):
    k = kind(t); return name.get(k, k) + ('红' if t.endswith('r') else '')
lines = open(os.path.join(LOGS, 'auto_debug_%s.log' % DAY), encoding='utf-8', errors='replace').read().split('\n')
events = []
rx_v = re.compile(r'\[AKO\] 防守否决：akochan (\S+?)\(危(\d+)\) 比我们的 (\S+?)\(危(\d+)\) 危险≥(\d+)且绝对危≥8（立直=(True|False)）')
rx_snap = re.compile(r'判据\[出推荐\] 手牌\[(.*?)\] (\d+)张 .*?立直(\d)人 .*?剩(\d+)张 .*?Top1=(\S+?)\(')
for n, l in enumerate(lines):
    mv = rx_v.search(l)
    if not mv: continue
    m = mv
    ako, ako_d, our, our_d, gapn, ri = m.group(1), int(m.group(2)), m.group(3), int(m.group(4)), int(m.group(5)), m.group(6)
    tm = l[1:13]
    snap = None
    for k in range(n + 1, min(n + 60, len(lines))):
        ms = rx_snap.search(lines[k])
        if ms and ms.group(5) == our:
            snap = ms; break
    if not snap: continue
    hand = [cn2mj(x) for x in snap.group(1).split(' ') if x]
    wall = int(snap.group(4))
    inj = None; hule = None
    for k in range(n + 1, min(n + 400, len(lines))):
        if '注入出牌 ' in lines[k] and inj is None and our in lines[k]:
            inj = k
        if inj is not None and '[HULE]' in lines[k]:
            hule = lines[k]; break
        if inj is not None and '判据[出推荐]' in lines[k]:
            break
    events.append(dict(line=n + 1, t=tm, ako=ako, ako_d=ako_d, our=our, our_d=our_d, gapn=gapn, ri=ri, hand=hand, wall=wall, hule=hule))
print(DAY, '防守否决 events parsed:', len(events))
index = defaultdict(list)
recs = {}
with open(os.path.join(LOGS, 'ako_record_%s.jsonl' % DAY), encoding='utf-8') as f:
    for i, line in enumerate(f, 1):
        line = line.strip()
        if not line: continue
        d = json.loads(line)
        rec = d.get('record') or []
        if not rec or rec[0].get('type') != 'start_kyoku': continue
        recs[i] = rec
        hand = Counter()
        for x in rec[0]['tehais'][0]: hand[x] += 1
        nts = 0
        for j, ev in enumerate(rec):
            t = ev.get('type'); a = ev.get('actor')
            if j == 0: continue
            if t == 'tsumo': nts += 1
            if a != 0: continue
            if t == 'tsumo':
                hand[ev['pai']] += 1
                index[(tuple(sorted(kind(x) for x in hand.elements())), 70 - nts)].append((i, j))
            elif t == 'dahai': hand[ev['pai']] -= 1
            elif t in ('chi', 'pon', 'daiminkan', 'ankan'):
                for x in ev.get('consumed') or []: hand[x] -= 1
            elif t == 'kakan': hand[ev['pai']] -= 1
env = dict(os.environ); env['OMP_NUM_THREADS'] = '4'
p = subprocess.Popen([AKO, 'pipe', '_tactics_live.json', '0'], cwd=os.path.dirname(AKO),
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
def w(ev):
    p.stdin.write((json.dumps(ev, separators=(',', ':')) + '\n').encode('utf-8')); p.stdin.flush()
w({'type': 'start_game', 'kyoku_first': 0, 'aka_flag': True})
used = set()
def last_dahai(mv):
    for m in reversed(mv):
        if m.get('type') == 'dahai': return kind(m.get('pai'))
    return None
out = []
for e in events:
    hkey = tuple(sorted(kind(x) for x in e['hand']))
    cands = [c for c in index.get((hkey, e['wall']), []) if c not in used]
    if not cands:
        cands = [c for (k, wl), v in index.items() if k == hkey for c in v if c not in used]
    if not cands:
        e['match'] = None; out.append(e); continue
    ri_, rj = cands[0]; used.add((ri_, rj))
    rec = recs[ri_]
    w(rec[0])
    for ev in rec[1:rj + 1]: w(ev)
    w({'type': '__ask2'})
    ranked = json.loads(p.stdout.readline().decode('utf-8', 'replace'))
    sc = {}
    for r in ranked:
        ld = last_dahai(r['moves'])
        if ld is not None and ld not in sc: sc[ld] = r['score']
    best = ranked[0]['score'] if ranked else None
    e.update(match=(ri_, rj), ev_ako=sc.get(cn2mj(e['ako'])), ev_our=sc.get(cn2mj(e['our'])), ev_best=best,
             best_desc='→'.join((m.get('type') if m.get('type') != 'dahai' else '打' + cn(m.get('pai'))) for m in ranked[0]['moves']) if ranked else None)
    out.append(e)
p.stdin.close()
try: p.wait(timeout=5)
except Exception: p.kill()
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'veto_%s.json' % DAY), 'w', encoding='utf-8'), ensure_ascii=False)
nm = [e for e in out if e.get('match')]
print('matched to record:', len(nm), '/', len(out))
def summ(tag, es):
    if not es: print(tag, 'n=0'); return
    gaps = sorted(e['ev_our'] - e['ev_ako'] for e in es if e['ev_ako'] is not None and e['ev_our'] is not None)
    full = [g for g, e in zip(gaps, [e for e in es if e['ev_ako'] is not None and e['ev_our'] is not None])]
    dealin = [e for e in es if e['hule']]
    better = sum(1 for g in gaps if g > 0)
    print('%s n=%d | akochan口径 EV(我们换的牌)-EV(ako原选): 均值 %+.2f 中位 %+.2f | 我们更好 %d / 更差 %d | 换牌当巡被荣和 %d' % (
        tag, len(es), sum(gaps) / len(gaps) if gaps else float('nan'), gaps[len(gaps)//2] if gaps else float('nan'), better, len(gaps) - better, len(dealin)))
summ('全部', nm)
summ('有立直', [e for e in nm if e['ri'] == 'True'])
summ('无立直', [e for e in nm if e['ri'] == 'False'])
print('--- 被荣和的 ---')
for e in nm:
    if e['hule']: print(' ', e['t'], 'ako', e['ako'], e['ako_d'], '→ 我们', e['our'], e['our_d'], '立直', e['ri'], 'EV ako/ours', e['ev_ako'], e['ev_our'], '|', e['hule'][:110])
