#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.59 变异测试 —— 起手不判枯竭 + 国士路线提示 + 回退告警。

M1  DRIED_OPEN_TURNS 改 0（起手豁免失效）
M2  起手豁免不看巡目（_dry_early 恒 False）
M3  起手豁免恒 True（永远不判枯竭）
M4  国士 viable 门槛改 99（永不提示）
M5  kok_viable 时不再置 kokushi_route
M6  回退告警去掉

运行：python -X utf8 .workbuddy/tools/_mut_r5859.py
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
INTER = os.path.join(ROOT, 'majsoul_interceptor.py')
PROBE = os.path.join(HERE, 'probe_r5859_open_guard.py')

MUTS = [
    ('M1 OPEN_TURNS=0',
     "DRIED_OPEN_TURNS = int(os.environ.get('ZSMJ_DRIED_OPEN_TURNS', '6'))",
     "DRIED_OPEN_TURNS = 0"),
    ('M2 early 恒 False',
     "            _dry_early = (_dry_turns < int(DRIED_OPEN_TURNS))",
     "            _dry_early = False"),
    ('M3 early 恒 True',
     "            _dry_early = (_dry_turns < int(DRIED_OPEN_TURNS))",
     "            _dry_early = True"),
    ('M4 viable 门槛 99',
     "            _kv = bool(kinds >= 7 and kok is not None and std is not None",
     "            _kv = bool(kinds >= 99 and kok is not None and std is not None"),
    ('M5 route 不认 viable',
     "        if _kv and not eligible:\n"
     "            info['kokushi_route'] = True",
     "        if False:\n"
     "            info['kokushi_route'] = True"),
]

INTER_MUTS = [
    ('M6 回退告警去掉',
     "            if (_want_name and _mf_path == MATCH_FLOW_FILE):",
     "            if False:"),
]

src = io.open(SRC, encoding='utf-8').read()
isrc = io.open(INTER, encoding='utf-8').read()
killed, survived = 0, []
total = 0


def run_case(name, mut_src, mut_isrc):
    global killed
    tmpdir = tempfile.mkdtemp(prefix='_mut5859_')
    try:
        io.open(os.path.join(tmpdir, '日麻记牌器增强版.py'), 'w',
                encoding='utf-8').write(mut_src)
        io.open(os.path.join(tmpdir, 'majsoul_interceptor.py'), 'w',
                encoding='utf-8').write(mut_isrc)
        probe_src = io.open(PROBE, encoding='utf-8').read()
        _old = ("ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))")
        assert _old in probe_src, '探针 ROOT 锚点未命中'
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
        out = (r.stdout or '') + (r.stderr or '')
        if 'ModuleNotFoundError' in out or 'ImportError' in out:
            print('  ENVERR %-20s 依赖缺失' % name)
            survived.append(name + '(enverr)')
            return
        if r.returncode != 0:
            killed += 1
            m = re.search(r'RESULT: (\d+) PASS / (\d+) FAIL', out)
            print('  KILLED   %-20s %s'
                  % (name, m.group(0) if m else 'exit!=0'))
        else:
            survived.append(name)
            print('  SURVIVED %-20s ← 探针抓不到' % name)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


for name, old, new in MUTS:
    total += 1
    if src.count(old) != 1:
        print('  SKIP  %-20s 锚点 %d' % (name, src.count(old)))
        survived.append(name + '(anchor)')
        continue
    run_case(name, src.replace(old, new, 1), isrc)

for name, old, new in INTER_MUTS:
    total += 1
    if isrc.count(old) != 1:
        print('  SKIP  %-20s 锚点 %d' % (name, isrc.count(old)))
        survived.append(name + '(anchor)')
        continue
    run_case(name, src, isrc.replace(old, new, 1))

print()
print('=' * 60)
print('变异结果: %d/%d KILLED' % (killed, total))
print('=' * 60)
assert io.open(SRC, encoding='utf-8').read() == src, '产品文件被改动！'
assert io.open(INTER, encoding='utf-8').read() == isrc, '拦截器文件被改动！'
print('产品文件未改动 ✓')
if survived:
    for s in survived:
        print('  SURVIVED:', s)
    sys.exit(1)
sys.exit(0)
