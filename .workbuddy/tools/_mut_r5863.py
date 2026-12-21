#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.63 变异测试 —— 大番路线看花色 + 看宝牌。

M1 染手分支改回 `== 2`（三门主导漏掉）
M2 分级表退化成单一 4.5
M3 dora 参数去掉（签名回到旧版）
M4 宝牌交互去掉
M5 宝牌流去掉
M6 调用点不传 dora

运行：python -X utf8 .workbuddy/tools/_mut_r5863.py
"""

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(HERE, 'probe_r5863_big_yaku_dora.py')

MUTS = [
    ('M1 染手改回 ==2',
     "        elif len(suit_tiles) >= 2:",
     "        elif len(suit_tiles) == 2:"),
    ('M2 分级表退化',
     "                _tier = {9: 7.0, 8: 6.0, 7: 5.0, 6: 3.5, 5: 2.0}\n"
     "                base = _tier.get(9 if main_n >= 9 else main_n, 2.0)",
     "                base = 4.5"),
    ('M3 去掉 dora 参数',
     "                                    known_used=None, dora_tiles=None):",
     "                                    known_used=None):"),
    ('M4 宝牌交互去掉',
     "                    if dora_tiles:\n"
     "                        try:\n"
     "                            _main_dora = sum(",
     "                    if False:\n"
     "                        try:\n"
     "                            _main_dora = sum("),
    ('M5 宝牌流去掉',
     "                if _n_dora >= 2:",
     "                if _n_dora >= 99:"),
    ('M6 调用点不传 dora',
     "                known_used=known_used, dora_tiles=_dora_b)",
     "                known_used=known_used)"),
]

src = io.open(SRC, encoding='utf-8').read()
killed, survived = 0, []


def run_in_tmp(mut_src):
    tmpdir = tempfile.mkdtemp(prefix='_mut5863_')
    try:
        io.open(os.path.join(tmpdir, '日麻记牌器增强版.py'), 'w',
                encoding='utf-8').write(mut_src)
        probe_src = io.open(PROBE, encoding='utf-8').read()
        _old = ("ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))")
        assert _old in probe_src
        probe_src = probe_src.replace(_old, "ROOT = %r" % tmpdir)
        probe_src = probe_src.replace(
            "sys.path.insert(0, HERE)",
            "sys.path.insert(0, %r)" % os.path.join(ROOT, '.workbuddy', 'tools'))
        pfile = os.path.join(tmpdir, 'probe.py')
        io.open(pfile, 'w', encoding='utf-8').write(probe_src)
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(
            [tmpdir, ROOT, os.path.join(ROOT, '.workbuddy', 'tools')]
            + ([env['PYTHONPATH']] if env.get('PYTHONPATH') else []))
        r = subprocess.run([sys.executable, '-X', 'utf8', pfile],
                           cwd=tmpdir, env=env, capture_output=True,
                           text=True, timeout=300)
        return r.returncode, (r.stdout or '') + (r.stderr or '')
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


for name, old, new in MUTS:
    if src.count(old) != 1:
        print('  SKIP  %-20s anchor %d' % (name, src.count(old)))
        survived.append(name + '(anchor)')
        continue
    rc, out = run_in_tmp(src.replace(old, new, 1))
    if 'ModuleNotFoundError' in out:
        print('  ENVERR %-20s' % name)
        survived.append(name + '(enverr)')
        continue
    if rc != 0:
        killed += 1
        m = re.search(r'RESULT: (\d+) PASS / (\d+) FAIL', out)
        print('  KILLED   %-20s %s' % (name, m.group(0) if m else 'exit!=0'))
    else:
        survived.append(name)
        print('  SURVIVED %-20s' % name)

print()
print('=' * 60)
print('变异结果: %d/%d KILLED' % (killed, len(MUTS)))
print('=' * 60)
assert io.open(SRC, encoding='utf-8').read() == src, '产品文件被改动'
print('产品文件未改动 ✓')
if survived:
    for s in survived:
        print('  SURVIVED:', s)
    sys.exit(1)
sys.exit(0)
