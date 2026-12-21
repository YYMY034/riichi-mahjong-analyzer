#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.64 变异测试 —— 实测先验接线。

M1 _bayes_shape_prior 恒返回硬编码（表形同虚设）
M2 表存在也不读（只认默认）
M3 去掉 0.01 地板（0 类永久瞎）
M4 不归一化（先验和不为 1）
M5 消费点不用 _PRIOR（仍读类常量）

运行：python -X utf8 .workbuddy/tools/_mut_r5864.py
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
PROBE = os.path.join(HERE, 'probe_r5864_wait_table.py')
TABLE = os.path.join(ROOT, 'logs', 'wait_shape_table.json')

MUTS = [
    ('M1 恒返回硬编码',
     "        cls._BAYES_SHAPE_PRIOR_CACHE = (\n"
     "            _prior if _prior else cls._BAYES_SHAPE_PRIOR_DEFAULT)",
     "        cls._BAYES_SHAPE_PRIOR_CACHE = cls._BAYES_SHAPE_PRIOR_DEFAULT"),
    ('M2 表存在也不读',
     "                _sp = (_d or {}).get('shape_prior')",
     "                _sp = None"),
    ('M3 去掉地板',
     "                        _v = max(0.01, _v)",
     "                        _v = max(0.0, _v)"),
    ('M4 不归一化',
     "                        _prior = tuple((_k, _v / _tot)\n"
     "                                       for _k, _v in _vals)",
     "                        _prior = tuple(_vals)"),
    ('M5 消费点仍读类常量',
     "        _PRIOR = cls._bayes_shape_prior()      # 【r58.64】可配置先验",
     "        _PRIOR = cls._BAYES_SHAPE_PRIOR_DEFAULT"),
]

src = io.open(SRC, encoding='utf-8').read()
table_txt = io.open(TABLE, encoding='utf-8').read() \
    if os.path.exists(TABLE) else None
killed, survived = 0, []

for name, old, new in MUTS:
    if src.count(old) != 1:
        print('  SKIP  %-22s anchor %d' % (name, src.count(old)))
        survived.append(name + '(anchor)')
        continue
    tmpdir = tempfile.mkdtemp(prefix='_mut5864_')
    try:
        io.open(os.path.join(tmpdir, '日麻记牌器增强版.py'), 'w',
                encoding='utf-8').write(src.replace(old, new, 1))
        os.makedirs(os.path.join(tmpdir, 'logs'), exist_ok=True)
        if table_txt:
            io.open(os.path.join(tmpdir, 'logs', 'wait_shape_table.json'),
                    'w', encoding='utf-8').write(table_txt)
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
            [tmpdir, ROOT, os.path.join(ROOT, '.workbuddy', 'tools')])
        r = subprocess.run([sys.executable, '-X', 'utf8', pfile],
                           cwd=tmpdir, env=env, capture_output=True,
                           text=True, timeout=300)
        out = (r.stdout or '') + (r.stderr or '')
        if 'ModuleNotFoundError' in out:
            print('  ENVERR %-22s' % name)
            survived.append(name + '(enverr)')
            continue
        if r.returncode != 0:
            killed += 1
            m = re.search(r'RESULT: (\d+) PASS / (\d+) FAIL', out)
            print('  KILLED   %-22s %s'
                  % (name, m.group(0) if m else 'exit!=0'))
        else:
            survived.append(name)
            print('  SURVIVED %-22s' % name)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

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
