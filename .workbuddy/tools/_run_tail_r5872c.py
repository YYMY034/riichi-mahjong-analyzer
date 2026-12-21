# -*- coding: utf-8 -*-
"""补跑 r58.72c 回归被掐断的尾巴（15:50 那次只跑到 121/146）。

复用 `run_regress_r5678.py` 的 SUITE / _parse / BAD 口径，只跑上次没跑到的
套件；已完成的前 121 项结果（reg_r5872c.log）不作废、不重跑。
"""
import io, os, re, subprocess, sys, time

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
REG = os.path.join(ROOT, '.workbuddy', 'tools', 'run_regress_r5678.py')
PREV_LOG = os.path.join(ROOT, '.box-agent-scratch', '8e032d4408354cda8979ce32808455ae',
                        'reg_r5872c.log')
TMP = os.path.join(ROOT, '.workbuddy', 'tmp')
sys.stdout.reconfigure(encoding='utf-8')

src = io.open(REG, encoding='utf-8').read()
import re as _re
ns = {'os': os, 'ROOT': ROOT, 'TMP': TMP, 're': _re}
exec(src[src.index('SUITE = ['):src.index('\n]', src.index('SUITE = [')) + 2], ns)
SUITE = ns['SUITE']
i_p = src.index('def _parse'); i_r = src.index('results = []')
exec(src[i_p:i_r], ns)
_parse = ns['_parse']

done = set(re.findall(r'^\[done\] (\S+)', io.open(PREV_LOG, encoding='utf-8',
             errors='replace').read(), re.M))
todo = [s for s in SUITE if s[0] not in done]
print('上次已完成 %d 项，本次补跑 %d 项：%s' % (len(done), len(todo),
      ' '.join(n for n, _, _ in todo)), flush=True)

PY = r"C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe"
_FLAKY = ('r5841', 'r5841mut', 'r5738_diag', 'r5738_mut')
results = []
for name, path, baseline in SUITE:
    if name in done:
        continue
    if not os.path.exists(path):
        results.append((name, "MISSING", "-", baseline))
        print('[done] %-10s MISSING' % name, flush=True)
        continue
    t0 = time.time()
    tries = 2 if name in _FLAKY else 1
    retried = False
    for attempt in range(tries):
        try:
            p = subprocess.run([PY, path], cwd=ROOT, capture_output=True,
                               text=True, encoding='utf-8', errors='replace',
                               timeout=900,
                               env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
            out = (p.stdout or '') + (p.stderr or '')
            np_, nf = _parse(out)
            if attempt + 1 < tries and (p.returncode != 0 or nf not in ('0', '')):
                retried = True
                continue
            break
        except subprocess.TimeoutExpired:
            if attempt + 1 < tries:
                retried = True
                continue
            np_ = nf = '0'
            p = None
            out = 'TIMEOUT'
    if retried:
        print('[retry] %s 首次未过 ⇒ 已重试一次' % name, flush=True)
    if p is None:
        results.append((name, 'TIMEOUT', '-', baseline))
    else:
        tag = '%sP/%sF' % (np_, nf)
        results.append((name, 'OK' if p.returncode == 0 else 'RC=%s' % p.returncode,
                        tag, baseline))
        if p.returncode != 0 or nf not in ('0',):
            with open(os.path.join(TMP, '_regress_fail_%s.log' % name), 'w',
                      encoding='utf-8') as f:
                f.write(out)
    print('[done] %-10s %-10s %-10s (base %s) %.0fs'
          % (name, results[-1][1], results[-1][2], baseline, time.time() - t0),
          flush=True)

print('\n===== 补跑 SUMMARY =====')
bad = 0
for name, rc, tag, baseline in results:
    flag = ''
    if rc != 'OK':
        met = False
        if baseline and tag != '-':
            try:
                met = int(tag.split('P')[0]) >= int(baseline)
            except Exception:
                met = False
        flag = ('  <<< RC NONZERO（通过数已达基线，既有欠账）' if met
                else '  <<< RC NONZERO')
        if not met:
            bad += 1
    elif baseline and tag != '-':
        try:
            if int(tag.split('P')[0]) != int(baseline):
                flag = '  <<< BASE MISMATCH (base %s)' % baseline
                bad += 1
        except Exception:
            pass
    print('%-14s rc=%-9s %-9s base=%-5s%s' % (name, rc, tag, baseline, flag))
print('\n补跑段 BAD=%d' % bad)
sys.exit(1 if bad else 0)
