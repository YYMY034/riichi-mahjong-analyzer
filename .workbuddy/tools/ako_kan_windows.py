import json, subprocess, sys, os, glob
from collections import Counter
sys.stdout.reconfigure(encoding='utf-8')
AKO = sys.argv[1]
LOGS = sys.argv[2]
def kind(t):
    return t[:-1] if t.endswith('r') else t
name = {'1m':'1万','2m':'2万','3m':'3万','4m':'4万','5m':'5万','6m':'6万','7m':'7万','8m':'8万','9m':'9万',
        '1p':'1筒','2p':'2筒','3p':'3筒','4p':'4筒','5p':'5筒','6p':'6筒','7p':'7筒','8p':'8筒','9p':'9筒',
        '1s':'1条','2s':'2条','3s':'3条','4s':'4条','5s':'5条','6s':'6条','7s':'7条','8s':'8条','9s':'9条',
        'E':'东','S':'南','W':'西','N':'北','P':'白','F':'发','C':'中'}
def cn(t):
    k = kind(t); return name.get(k, k) + ('红' if t.endswith('r') else '')
windows = []
DAYS = sys.argv[3].split(',') if len(sys.argv) > 3 else None
for fn in sorted(glob.glob(os.path.join(LOGS, 'ako_record_*.jsonl'))):
    if DAYS and not any(dd in os.path.basename(fn) for dd in DAYS): continue
    with open(fn, encoding='utf-8') as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line: continue
            d = json.loads(line)
            rec = d.get('record') or []
            if not rec or rec[0].get('type') != 'start_kyoku': continue
            hand = Counter(); pons = Counter(); melds = 0
            for x in rec[0]['tehais'][0]: hand[x] += 1
            for j, ev in enumerate(rec):
                t = ev.get('type'); a = ev.get('actor')
                if j == 0 or a != 0: continue
                if t == 'tsumo':
                    hand[ev['pai']] += 1
                    kk = sorted({x for x in hand if hand[x] and pons[kind(x)]})
                    an = sorted({x for x in hand if hand[x] and sum(v for y, v in hand.items() if kind(y) == kind(x)) == 4})
                    if kk or an: windows.append((d.get('ts'), os.path.basename(fn), i, rec, j, kk, an))
                elif t == 'dahai': hand[ev['pai']] -= 1
                elif t in ('pon',):
                    for x in ev.get('consumed') or []: hand[x] -= 1
                    pons[kind(ev['pai'])] += 1; melds += 1
                elif t in ('chi', 'daiminkan', 'ankan'):
                    for x in ev.get('consumed') or []: hand[x] -= 1
                    if t == 'daiminkan': pons[kind(ev['pai'])] = 0
                    melds += 1
                elif t == 'kakan':
                    hand[ev['pai']] -= 1; pons[kind(ev['pai'])] = 0
print('kan windows (kakan or ankan) found:', len(windows))
env = dict(os.environ); env['OMP_NUM_THREADS'] = '4'
p = subprocess.Popen([AKO, 'pipe', '_tactics_live.json', '0'], cwd=os.path.dirname(AKO),
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
def w(ev):
    p.stdin.write((json.dumps(ev, separators=(',', ':')) + '\n').encode('utf-8')); p.stdin.flush()
w({'type': 'start_game', 'kyoku_first': 0, 'aka_flag': True})
def desc(mv):
    out = []
    for m in mv:
        t = m.get('type')
        if t == 'dahai': out.append('打' + cn(m.get('pai')))
        elif t in ('kakan', 'ankan'):
            tt = m.get('pai') or (m.get('consumed') or [None])[0] or '?'
            out.append(('加杠' if t == 'kakan' else '暗杠') + (cn(tt) if isinstance(tt, str) else str(tt)))
        elif t == 'reach': out.append('立直')
        elif t == 'tsumo': out.append('自摸')
        elif t == 'hora': out.append('荣和')
        else: out.append(str(t))
    return '→'.join(out)
rows = []
for ts, fn, i, rec, j, kk, an in windows:
    w(rec[0])
    for ev in rec[1:j + 1]: w(ev)
    w({'type': '__ask2'})
    line = p.stdout.readline().decode('utf-8', 'replace')
    try:
        ranked = json.loads(line)
    except Exception:
        print('  !! bad output at', ts, j, line[:120]); continue
    if not isinstance(ranked, list) or not ranked:
        nts = sum(1 for e in rec[:j + 1] if e.get('type') == 'tsumo')
        print('%s rec%-3d ev%-3d | %s%s | 剩牌山%2d | akochan 返回空候选表 ⇒ 首选视为打牌 ⇒ 记为杠否决' % (ts, i, j, '加杠' if kk else '暗杠', [cn(x) for x in (kk or an)], 70 - nts))
        continue
    best = ranked[0]
    kans = [r for r in ranked if any(m.get('type') in ('kakan', 'ankan') for m in r['moves'])]
    kt = '加杠' if kk else '暗杠'
    kan = kans[0] if kans else None
    ks = kan['score'] if kan else float('nan')
    kdesc = desc(kan['moves']) if kan else '(候选表里没有杠)'
    nxt = rec[j + 1] if j + 1 < len(rec) else {}
    ntype = nxt.get('type')
    actual = '暗杠' if ntype == 'ankan' else ('加杠' if ntype == 'kakan' else ('打' + cn(nxt.get('pai')) if ntype == 'dahai' else str(ntype)))
    nts = sum(1 for e in rec[:j + 1] if e.get('type') == 'tsumo')
    wall = 70 - nts
    nreach = sum(1 for e in rec[:j + 1] if e.get('type') == 'reach' and e.get('actor') != 0)
    rank = ranked.index(kan) + 1 if kan else -1
    rows.append(dict(ts=ts, fn=fn, i=i, j=j, kt=kt, tiles=kk or an, best=desc(best['moves']), best_score=best['score'],
                     kan=kdesc, kan_score=ks, delta=ks - best['score'], actual=actual, wall=wall, nreach=nreach, rank=rank, n=len(ranked)))
    print('%s rec%-3d ev%-3d | %s%s | 剩牌山%2d 立直%d家 | akochan首选[%s] %.2f | 杠[%s] %.2f Δ=%+.2f 排名%d/%d | 实际=%s' % (
        ts, i, j, kt, [cn(x) for x in (kk or an)], wall, nreach, desc(best['moves']), best['score'], kdesc, ks,
        ks - best['score'], rank, len(ranked), actual))
p.stdin.close()
try: p.wait(timeout=5)
except Exception: p.kill()
json.dump(rows, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kan_windows.json'), 'w', encoding='utf-8'), ensure_ascii=False)
