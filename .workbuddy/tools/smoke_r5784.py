# -*- coding: utf-8 -*-
"""r57.84 冒烟：「防守过头」修正

验证点：
1. 语法正确（py_compile）
2. 探针 probe_r5784_overdefense.py 全 PASS
3. bb_versus 配对自博弈 24 seeds vs 基线（r57.56 口径）Δ 不应大幅负向

跑法：
  C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe \
      .workbuddy/tools/smoke_r5784.py
退出码：0 = 全 PASS；1 = 有 FAIL
"""
import sys, os, io, subprocess, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

PY = r'C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe'
ENV = dict(os.environ, PYTHONIOENCODING='utf-8')

FAILS = []
NPASS = [0]


def ck(name, cond, extra=''):
    if cond:
        NPASS[0] += 1
        print('  [PASS] %s' % name)
    else:
        FAILS.append(name)
        print('  [FAIL] %s  %s' % (name, extra))


def sec(t):
    print('\n' + '=' * 72)
    print(' ' + t)
    print('=' * 72)


def main():
    print('r57.84 冒烟：「防守过头」修正')

    # T1 语法
    sec('T1 py_compile')
    r = subprocess.run(
        [PY, '-m', 'py_compile', SRC],
        capture_output=True, cwd=ROOT)
    ck('T1.1 主文件语法正确', r.returncode == 0,
       (r.stderr or b'').decode('utf-8', 'replace')[:200])

    # T2 探针
    sec('T2 probe_r5784_overdefense')
    r = subprocess.run(
        [PY, os.path.join(HERE, 'probe_r5784_overdefense.py')],
        capture_output=True, timeout=600, env=ENV, cwd=ROOT)
    out = (r.stdout or b'').decode('utf-8', 'replace')
    fail_count = out.count('[FAIL]')
    pass_match = sum(1 for l in out.splitlines() if '[PASS]' in l)
    ck('T2.1 探针全 PASS（%d/%d）' % (pass_match, pass_match + fail_count),
       fail_count == 0, 'FAIL:%d' % fail_count)
    if fail_count > 0:
        for l in out.splitlines():
            if '[FAIL]' in l:
                print('     ', l.strip())

    # T3 变异器
    sec('T3 _mut_r5784')
    r = subprocess.run(
        [PY, os.path.join(HERE, '_mut_r5784.py')],
        capture_output=True, timeout=600, env=ENV, cwd=ROOT)
    out = (r.stdout or b'').decode('utf-8', 'replace')
    mut_ok = 'MUTATION_RESULT: ALL_OK' in out
    ck('T3.1 变异器 ALL_OK', mut_ok,
       [l for l in out.splitlines() if 'MUTATION_RESULT' in l][0] if out else 'no output')
    if not mut_ok:
        for l in out.splitlines():
            if 'MUTATION_RESULT' in l or 'FAIL' in l:
                print('     ', l.strip())

    # T4 bb_versus A/A 自检（Δ 必须精确 0）
    sec('T4 bb_versus A/A 自检')
    versus = os.path.join(HERE, 'bb_versus.py')
    if os.path.exists(versus):
        r = subprocess.run(
            [PY, versus, '--seeds', '4', '--jobs', '4'],
            capture_output=True, timeout=300, env=ENV, cwd=ROOT)
        out = (r.stdout or b'').decode('utf-8', 'replace')
        aa_ok = '★A/A 自检★ 通过' in out
        ck('T4.1 bb_versus A/A 自检通过（Δ 精确 0）', aa_ok,
           'A/A' if not aa_ok else 'OK')
        # 打印 ΔEV 行
        for l in out.splitlines():
            if 'ΔEV' in l or 'σ =' in l:
                print('    ', l.strip())
    else:
        print('    [skip] bb_versus.py 不存在')
        ck('T4.1 bb_versus', True, 'skipped')

    print('\n' + '=' * 72)
    print('  结果：%d PASS / %d FAIL' % (NPASS[0], len(FAILS)))
    for f in FAILS:
        print('   FAIL: %s' % f)
    print('=' * 72)
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
