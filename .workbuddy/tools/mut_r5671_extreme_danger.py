# -*- coding: utf-8 -*-
"""r56.71 变异测试:每个突变都必须被探针杀掉。

纪律:
  · 变异必须**复刻真凶的确切缩进**(8/12/16/32 空格),否则改的是另一处;
  · 先 py_compile 确认突变体语法合法,避免"探针因为语法错而挂"的假通过;
  · 记录被杀掉的断言名,确认是**预期的那条**断言在起作用(而不是别的
    断言顺带崩了)。
"""
import io
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(HERE, 'probe_r5671_extreme_danger.py')
PY = r'C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe'
# ⚠️ 变异体必须写在**源码同目录**:源码 `import majsoul_interceptor` 这类
# 兄弟模块是按"文件所在目录"解析的,写到 .workbuddy/tmp 会 ImportError,
# 而 rc=1 + 空 stdout 看起来像"探针挂了",极易误判成"突变被杀了"。
TMPDIR = ROOT
PREFIX = '_mut_r5671_'

# (编号, 说明, 旧串, 新串, 预期被杀的断言关键字)
MUTS = [
    ('M1', '去掉 r56.71 收窄(退回一刀切:全极端也拦)',
     "                    _keep2_safe = [r for r in _keep2 if id(r) not in _ext_ids]\n"
     "                    if _keep2_safe:\n",
     "                    _keep2_safe = [r for r in _keep2 if id(r) not in _ext_ids]\n"
     "                    if True:\n",
     'C3'),
    ('M2', '阈值 9 → 8(off-by-one)',
     "    _EXTREME_DANGER = 9",
     "    _EXTREME_DANGER = 8",
     'D1'),
    ('M3', '压到队尾的次序写反(_ex + _nx)',
     "                            results[:] = _nx + _ex",
     "                            results[:] = _ex + _nx",
     'B1'),
    ('M4', '去掉"确实发生了抬回"前提(if _lifted and _ext_ids → if _ext_ids)',
     "                if _lifted and _ext_ids:",
     "                if _ext_ids:",
     'G2'),
    ('M5', '去掉否决诊断(改文案 ⇒ 不再带"否决保向听重分区")',
     "'极端危险档(%s, 危险度>=%d)否决保向听重分区 ⇒ 压到'",
     "'极端危险档(%s, 危险度>=%d)提示 ⇒ 压到'",
     'B1c'),
    ('M6', '口径漂移:用 danger_score 取代 _danger_of_result',
     "                    if (CompleteMahjongRecordEnhancedGUI\n"
     "                            ._danger_of_result(_r, riichi_now) >= _ext_thr):",
     "                    if (int(_r.get('danger_score', 0) or 0) >= _ext_thr):",
     'F1'),
    ('M7', '豁免判据取反(改成"keep2 里有极端才拦")',
     "                    _keep2_safe = [r for r in _keep2 if id(r) not in _ext_ids]",
     "                    _keep2_safe = [r for r in _keep2 if id(r) in _ext_ids]",
     'C3'),
    ('M8', '拆掉 MC 可用性闸门(启发式兜底的 9/10 也当极端档)',
     "            if _mc_live:\n"
     "                _ext_thr = CompleteMahjongRecordEnhancedGUI._EXTREME_DANGER",
     "            if True:\n"
     "                _ext_thr = CompleteMahjongRecordEnhancedGUI._EXTREME_DANGER",
     'J MC'),
]


def run_probe(path):
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    p = subprocess.run([PY, '-u', PROBE, path], capture_output=True,
                       env=env, timeout=180)
    out = (p.stdout or b'').decode('utf-8', 'replace')
    err = (p.stderr or b'').decode('utf-8', 'replace')
    return p.returncode, out, err


def fails_of(out):
    return [m.group(1).strip() for m in
            re.finditer(r'^\s*FAIL (.+)$', out, re.M)]


def main():
    src = io.open(SRC, encoding='utf-8').read()
    print('== 基线(未变异) ==')
    rc, out, err = run_probe(SRC)
    base_lines = [l for l in out.splitlines() if l.startswith('结果:')]
    print('   基线:', base_lines[-1] if base_lines else '(无结果行)', 'rc=%d' % rc)
    if rc != 0 or not base_lines or 'FAIL=0' not in base_lines[-1]:
        print('   基线不干净,终止')
        print('   stderr:', err.strip()[-600:])
        return 2

    bad = 0
    made = []
    try:
        for tag, desc, old, new, _exp in MUTS:
            n = src.count(old)
            if n != 1:
                print('%-3s 定位失败(命中 %d 次): %s' % (tag, n, desc))
                bad += 1
                continue
            mut = src.replace(old, new, 1)
            tmp = os.path.join(TMPDIR, '%s%s.py' % (PREFIX, tag))
            io.open(tmp, 'w', encoding='utf-8').write(mut)
            made.append(tmp)
            pc = subprocess.run([PY, '-m', 'py_compile', tmp],
                                capture_output=True)
            if pc.returncode != 0:
                print('%-3s 突变体语法不合法(变异无效,不计分): %s'
                      % (tag, desc))
                bad += 1
                continue
            rc, out, err = run_probe(tmp)
            fl = fails_of(out)
            killed = rc != 0 and bool(fl)
            res_line = [l for l in out.splitlines() if l.startswith('结果:')]
            print('%-3s %-44s ⇒ %s  %s'
                  % (tag, desc, 'KILLED' if killed else '**存活**',
                     (res_line[-1] if res_line else '')))
            if killed:
                print('      被杀断言: %s' % ', '.join(fl))
            else:
                tail = out.strip().splitlines()[-3:]
                print('      rc=%d | stdout尾: %s | stderr尾: %s'
                      % (rc, ' || '.join(tail), err.strip()[-300:]))
                bad += 1
    finally:
        for p in made:
            try:
                os.remove(p)
            except OSError:
                pass
    print('变异结果: %d/%d 被杀' % (len(MUTS) - bad, len(MUTS)))
    return 0 if bad == 0 else 1


if __name__ == '__main__':
    sys.exit(main())