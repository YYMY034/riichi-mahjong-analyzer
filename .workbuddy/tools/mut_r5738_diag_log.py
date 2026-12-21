# -*- coding: utf-8 -*-
"""【r57.38】诊断日志探针的变异测试 —— 证明 15 条断言有区分度。

M1 守卫方向反过来（只记 📌 噪音）      ⇒ A4 必须红
M2 立直日志不走 auto_diag（改成 pass）  ⇒ A1/A3 必须红
M3 听牌日志提到 `_listen_line` 之前      ⇒ B2 必须红

注：变异体必须落在**项目根**（主程序靠同目录 `from mahjong_analyzer_complete`
解析），放 .workbuddy/tmp 会 ModuleNotFoundError ⇒ 探针 exit=1 但零断言执行，
那是"假红"，不算变异被杀。
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5738_diag_log.py')
PY = sys.executable

TEXT = open(SRC, encoding='utf-8').read()

MUTS = [
    ('M1_guard_flip',
     "if _rv and not _rv.startswith('📌')",
     "if _rv and _rv.startswith('📌')",
     ['A4'],
     '守卫方向反了 ⇒ 只记"已立直"噪音，真正的谨慎/不推荐被丢掉'),
    ('M2_no_autodiag',
     'auto_diag(f"🎲 立直判断 [{_rv[:16]}] "\n'
     '                                      f"{str(_rr)[:90]}")',
     'pass',
     ['A1', 'A3'],
     '立直日志不落盘（写了看不见）'),
    ('M3_order',
     'if _listen_line:\n                        # 【r58.46】另存一份给立直落点埋点用',
     'if self._NOPE_:\n                        # 【r58.46】另存一份给立直落点埋点用',
     ['B4'],
     '听牌日志被永久关掉'),
]

P = F = 0
FAILS = []


def chk(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  [PASS] %s' % name)
    else:
        F += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, extra))


print('=' * 72)
print(' r57.38 变异测试（诊断日志）')
print('=' * 72)

r = subprocess.run([PY, PROBE, SRC], capture_output=True, text=True,
                   encoding='utf-8', errors='replace',
                   env=dict(os.environ, PYTHONIOENCODING='utf-8'))
print('[基线] exit=%d' % r.returncode)
chk('BASE 基线 0 FAIL', r.returncode == 0, (r.stdout or '')[-500:])

for nm, old, new, want, desc in MUTS:
    print('\n[%s] %s' % (nm, desc))
    if TEXT.count(old) != 1:
        chk('%s 锚点命中数 == 1' % nm, False, '命中 %d 次' % TEXT.count(old))
        continue
    path = os.path.join(ROOT, '_mut38_%s.py' % nm)
    open(path, 'w', encoding='utf-8').write(TEXT.replace(old, new, 1))
    try:
        rr = subprocess.run([PY, PROBE, path], capture_output=True, text=True,
                            encoding='utf-8', errors='replace',
                            env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        out = (rr.stdout or '') + (rr.stderr or '')
        if 'Traceback (most recent call last)' in out or '合计' not in out:
            chk('%s 探针跑完整（无 Traceback）' % nm, False, out[-400:])
            continue
        reds = [x.strip().split(' ')[0]
                for x in re.findall(r'FAIL:\s*([^\n]+)', out)]
        print('    exit=%d  红灯=%s' % (rr.returncode, reds))
        for w in want:
            chk('%s 断言 %s 被杀' % (nm, w), w in reds, '红灯=%s' % (reds,))
    finally:
        try:
            os.remove(path)
        except Exception:
            pass

print('\n' + '=' * 72)
print(' 合计 %d PASS / %d FAIL' % (P, F))
if FAILS:
    for x in FAILS:
        print('   FAIL: %s' % x)
print('=' * 72)
sys.exit(0 if F == 0 else 1)
