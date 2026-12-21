# -*- coding: utf-8 -*-
"""r58.36 变异器：把帧重放的目标房间选择改坏。"""
import io, os, subprocess, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
IC = os.path.join(ROOT, 'majsoul_interceptor.py')
PY = r"C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe"
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5836_rematch_mode.py')

MUTS = [
    ('M1 归档删除（_match_frames_by_mode 永远空）',
     "            try:\n                self._match_frames_by_mode[int(rec['match_mode'])] = rec\n            except Exception:\n                pass",
     "            pass"),
    ('M2 目标默认改银间（违背"回退铜间"）',
     "os.environ.get('ZSMJ_AUTO_REMATCH_MODE', '2')",
     "os.environ.get('ZSMJ_AUTO_REMATCH_MODE', '5')"),
    ('M3 重放永远取最近帧（不看归档）',
     "        rec_m = self._match_frames_by_mode.get(target_mode)\n        if rec_m and rec_m.get('hex'):",
     "        rec_m = None\n        if False:"),
    ('M4 归档键不区分房间（互相覆盖）',
     "                self._match_frames_by_mode[int(rec['match_mode'])] = rec",
     "                self._match_frames_by_mode[0] = rec"),
]

def run():
    env = dict(os.environ); env['ZSMJ_NO_LOCK']='1'; env['PYTHONIOENCODING']='utf-8'
    env.pop('ZSMJ_AUTO_REMATCH_MODE', None)
    p = subprocess.run([PY, PROBE], capture_output=True, env=env, cwd=ROOT, timeout=600)
    return p.returncode, (p.stdout or b'').decode('utf-8','replace')

src0 = io.open(IC, encoding='utf-8').read()
rc, out = run()
print('[基线] rc=%d  %s' % (rc, out.strip().splitlines()[-1]))
if rc != 0:
    sys.exit(1)
surv = []
try:
    for name, old, new in MUTS:
        n = src0.count(old)
        if n != 1:
            print('!! %s 锚点命中 %d 次' % (name, n)); surv.append(name+'(锚点)'); continue
        io.open(IC,'w',encoding='utf-8').write(src0.replace(old,new,1))
        rc2, out2 = run()
        killed = rc2 != 0
        fails = [l.strip() for l in out2.splitlines() if 'FAIL]' in l][:2]
        print('[%s] %s  %s' % ('KILLED' if killed else 'SURVIVED', name, ' / '.join(fails)))
        if not killed: surv.append(name)
finally:
    io.open(IC,'w',encoding='utf-8').write(src0)
rc3, _ = run()
same = io.open(IC,encoding='utf-8').read() == src0
print('[还原] 字节一致=%s  探针 rc=%d' % (same, rc3))
if surv or rc3 or not same:
    print('!! 存活：%s' % surv); sys.exit(1)
print('全部 %d 个变异被杀死' % len(MUTS))
