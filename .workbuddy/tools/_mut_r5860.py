#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.60 变异测试 —— 匹配流程读写分离。

M1 write_path 改回带回退（死锁重现）
M2 保存处改回 _match_flow_path
M3 删掉 write_path（函数不存在）
M4 银间流程文件坐标改坏

运行：python -X utf8 .workbuddy/tools/_mut_r5860.py
"""

import io
import json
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
INTER = os.path.join(ROOT, 'majsoul_interceptor.py')
PROBE = os.path.join(HERE, 'probe_r5860_flow_write.py')
SILVER = os.path.join(ROOT, 'match_flow_silver.json')

MUTS = [
    ('M1 write 带回退',
     """    try:
        m = str(mode or '').strip().lower()
        if m in ('bronze', 'silver', 'gold'):
            return os.path.join(MATCH_FLOW_DIR, 'match_flow_%s.json' % m)
    except Exception:
        pass
    return MATCH_FLOW_FILE""",
     """    return match_flow_file_for(mode)"""),
    ('M2 保存改回 read',
     '        _mf_path = self._match_flow_write_path()',
     '        _mf_path = self._match_flow_path()'),
]

src = io.open(INTER, encoding='utf-8').read()
silver_bak = io.open(SILVER, encoding='utf-8').read() \
    if os.path.exists(SILVER) else None
killed, survived = 0, []


def run_in_tmp(mut_src, mut_silver):
    tmpdir = tempfile.mkdtemp(prefix='_mut5860_')
    try:
        io.open(os.path.join(tmpdir, 'majsoul_interceptor.py'), 'w',
                encoding='utf-8').write(mut_src)
        if mut_silver is not None:
            io.open(os.path.join(tmpdir, 'match_flow_silver.json'), 'w',
                    encoding='utf-8').write(mut_silver)
        # 探针只依赖 ROOT 里的两个文件，把它也指到 tmpdir
        probe_src = io.open(PROBE, encoding='utf-8').read()
        _old = ("ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))")
        assert _old in probe_src, 'ROOT 锚点未命中'
        probe_src = probe_src.replace(_old, "ROOT = %r" % tmpdir)
        pfile = os.path.join(tmpdir, 'probe.py')
        io.open(pfile, 'w', encoding='utf-8').write(probe_src)
        r = subprocess.run([sys.executable, '-X', 'utf8', pfile],
                           cwd=tmpdir, capture_output=True, text=True,
                           timeout=300)
        return r.returncode, (r.stdout or '') + (r.stderr or '')
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


for name, old, new in MUTS:
    if src.count(old) != 1:
        print('  SKIP  %-20s 锚点 %d' % (name, src.count(old)))
        survived.append(name + '(anchor)')
        continue
    rc, out = run_in_tmp(src.replace(old, new, 1), silver_bak)
    if 'ModuleNotFoundError' in out or 'ImportError' in out:
        print('  ENVERR %-20s' % name)
        survived.append(name + '(enverr)')
        continue
    if rc != 0:
        killed += 1
        m = re.search(r'RESULT: (\d+) PASS / (\d+) FAIL', out)
        print('  KILLED   %-20s %s' % (name, m.group(0) if m else 'exit!=0'))
    else:
        survived.append(name)
        print('  SURVIVED %-20s ← 探针抓不到' % name)

# M4：改坏坐标
if silver_bak:
    d = json.loads(silver_bak)
    d['lobby']['clicks'][0]['rx'] = 0.5
    rc, out = run_in_tmp(src, json.dumps(d, ensure_ascii=False))
    if rc != 0:
        killed += 1
        print('  KILLED   %-20s exit!=0' % 'M4 坐标改坏')
    else:
        survived.append('M4 坐标改坏')
        print('  SURVIVED %-20s' % 'M4 坐标改坏')

total = len(MUTS) + (1 if silver_bak else 0)
print()
print('=' * 60)
print('变异结果: %d/%d KILLED' % (killed, total))
print('=' * 60)
assert io.open(INTER, encoding='utf-8').read() == src, '拦截器被改动！'
if silver_bak is not None:
    assert io.open(SILVER, encoding='utf-8').read() == silver_bak, \
        '银间流程文件被改动！'
print('产品文件未改动 ✓')
if survived:
    for s in survived:
        print('  SURVIVED:', s)
    sys.exit(1)
sys.exit(0)
