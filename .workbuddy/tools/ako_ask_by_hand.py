import json, subprocess, sys, os
from collections import Counter
sys.stdout.reconfigure(encoding='utf-8')
AKO, LOGS, DAY = sys.argv[1], sys.argv[2], sys.argv[3]
HAND = sys.argv[4].split(',')
NTH = int(sys.argv[5]) if len(sys.argv) > 5 else 0
def kind(t): return t[:-1] if t.endswith('r') else t
MJ = {'东':'E','南':'S','西':'W','北':'N','白':'P','发':'F','中':'C'}
def cn2mj(t):
    t = t.replace('红', '')
    return MJ[t] if t in MJ else t[0] + {'万':'m','筒':'p','条':'s'}[t[1]]
name = {'1m':'1万','2m':'2万','3m':'3万','4m':'4万','5m':'5万','6m':'6万','7m':'7万','8m':'8万','9m':'9万',
        '1p':'1筒','2p':'2筒','3p':'3筒','4p':'4筒','5p':'5筒','6p':'6筒','7p':'7筒','8p':'8筒','9p':'9筒',
        '1s':'1条','2s':'2条','3s':'3条','4s':'4条','5s':'5条','6s':'6条','7s':'7条','8s':'8条','9s':'9条',
        'E':'东','S':'南','W':'西','N':'北','P':'白','F':'发','C':'中'}
def cn(t):
    k = kind(t); return name.get(k, k) + ('红' if t.endswith('r') else '')
key = tuple(sorted(cn2mj(x) for x in HAND))
hits = []
with open(os.path.join(LOGS, 'ako_record_%s.jsonl' % DAY), encoding='utf-8') as f:
    for i, line in enumerate(f, 1):
        line = line.strip()
        if not line: continue
        d = json.loads(line)
        rec = d.get('record') or []
        if not rec or rec[0].get('type') != 'start_kyoku': continue
        hand = Counter()
        for x in rec[0]['tehais'][0]: hand[x] += 1
        for j, ev in enumerate(rec):
            t = ev.get('type'); a = ev.get('actor')
            if j == 0 or a != 0: continue
            if t == 'tsumo':
                hand[ev['pai']] += 1
                if tuple(sorted(kind(x) for x in hand.elements())) == key: hits.append((i, j, rec, d))
            elif t == 'dahai': hand[ev['pai']] -= 1
            elif t in ('chi', 'pon', 'daiminkan', 'ankan'):
                for x in ev.get('consumed') or []: hand[x] -= 1
            elif t == 'kakan': hand[ev['pai']] -= 1
print('hits:', [(h[0], h[1], h[3].get('ts')) for h in hits])
i, j, rec, d = hits[NTH]
nreach = sum(1 for e in rec[:j + 1] if e.get('type') == 'reach' and e.get('actor') != 0)
print('record', i, 'ev', j, 'kyoku_end', d.get('ts'), 'others reach:', nreach, 'hand:', [cn(x) for x in HAND])
env = dict(os.environ); env['OMP_NUM_THREADS'] = '4'
p = subprocess.Popen([AKO, 'pipe', '_tactics_live.json', '0'], cwd=os.path.dirname(AKO), stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
def w(ev):
    p.stdin.write((json.dumps(ev, separators=(',', ':')) + '\n').encode('utf-8')); p.stdin.flush()
w({'type': 'start_game', 'kyoku_first': 0, 'aka_flag': True})
for ev in rec[:j + 1]: w(ev)
w({'type': '__ask2'})
ranked = json.loads(p.stdout.readline().decode('utf-8', 'replace'))
p.stdin.close()
try: p.wait(timeout=5)
except Exception: p.kill()
for r in ranked:
    out = []
    for m in r['moves']:
        t = m.get('type')
        if t == 'dahai': out.append('打' + cn(m.get('pai')))
        elif t in ('kakan', 'ankan'):
            tt = m.get('pai') or (m.get('consumed') or [None])[0]
            out.append(('加杠' if t == 'kakan' else '暗杠') + cn(tt))
        elif t == 'reach': out.append('立直')
        elif t == 'tsumo': out.append('自摸')
        else: out.append(str(t))
    print('%8.2f  %s' % (r['score'], '→'.join(out)))
