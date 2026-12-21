# -*- coding: utf-8 -*-
import os, json, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, '_stat_probe_out.txt')
lines = []


def w(s):
    lines.append(str(s))


SKIP = {'.box-agent', '.box-agent-scratch', '.workbuddy', '.workbuddy-ai',
        'browser_data', 'majsoulrpa_ref', 'mj_helper_ref', 'test_fixtures',
        '__pycache__', '.git'}


today = datetime.date.today()
rows = []
for root, dirs, files in os.walk(BASE):
    rel = os.path.relpath(root, BASE)
    top = rel.split(os.sep)[0]
    if top in SKIP:
        dirs[:] = []
        continue
    for fn in files:
        p = os.path.join(root, fn)
        try:
            st = os.stat(p)
        except Exception:
            continue
        if datetime.date.fromtimestamp(st.st_mtime) != today:
            continue
        rows.append((st.st_mtime, st.st_size, os.path.relpath(p, BASE)))

rows.sort(reverse=True)
w('=== TODAY_FILES n=%d ===' % len(rows))
for mt, sz, rp in rows[:60]:
    w('%s  %9d  %s' % (datetime.datetime.fromtimestamp(mt).strftime('%H:%M:%S'), sz, rp))

logdir = os.path.join(BASE, 'logs')
logs = []
try:
    for fn in os.listdir(logdir):
        p = os.path.join(logdir, fn)
        if os.path.isfile(p):
            st = os.stat(p)
            logs.append((st.st_mtime, st.st_size, fn))
except Exception as e:
    w('LOGDIR_ERR %s' % e)
logs.sort(reverse=True)
w('=== LOGS n=%d ===' % len(logs))
for mt, sz, fn in logs[:30]:
    w('%s  %9d  %s' % (datetime.datetime.fromtimestamp(mt).strftime('%m-%d %H:%M'), sz, fn))


def read_text(p):
    raw = open(p, 'rb').read()
    for enc in ('utf-8-sig', 'utf-8', 'gbk'):
        try:
            return raw.decode(enc), enc
        except Exception:
            continue
    return raw.decode('utf-8', 'ignore'), 'ignore'


cands = [os.path.join(logdir, f) for _, _, f in logs
         if f.startswith('auto_debug_')]
if cands:
    target = cands[0]
    txt, enc = read_text(target)
    ls = txt.splitlines()
    w('=== LOGFILE %s enc=%s lines=%d ===' % (os.path.basename(target), enc, len(ls)))
    toks = ['和了', '荣和', '自摸', '放铳', '立直', '默听', '流局', '听牌',
            '副露', '番', '役', '点', '顺位', 'AGARI', 'RYUKYOKU', 'DORA',
            '本场', '供托', '结算', '终局']
    for t in toks:
        w('TOK %s = %d' % (t, txt.count(t)))
    for t in ['和了', '荣和', '自摸', 'AGARI', '结算', '终局']:
        hit = [l for l in ls if t in l][:6]
        if hit:
            w('--- SAMPLE %s ---' % t)
            for l in hit:
                w(l[:300])

for jn in ('hanchan_ab_games.jsonl', 'selfplay_games.jsonl'):
    p = os.path.join(logdir, jn)
    if not os.path.exists(p):
        continue
    w('=== JSONL %s ===' % jn)
    try:
        with open(p, 'r', encoding='utf-8', errors='ignore') as f:
            first = f.readline()
            n = 1
            for _ in f:
                n += 1
        w('records=%d' % n)
        rec = json.loads(first)
        w('keys=%s' % sorted(rec.keys()))
        w(json.dumps(rec, ensure_ascii=False)[:1200])
    except Exception as e:
        w('JSONL_ERR %s' % e)

open(OUT, 'w', encoding='utf-8').write('\n'.join(lines))
print('WROTE', OUT)
