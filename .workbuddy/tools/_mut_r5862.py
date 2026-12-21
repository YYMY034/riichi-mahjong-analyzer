#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.62 变异测试 —— 牌谱入库管道。

M1 _norm_tile 改成"猜"（乱码返回原值）→ 违反"不许编造"
M2 tehais 套两层 → 结构错
M3 feed 不判 None → 崩
M4 拦截器接线去掉

运行：python -X utf8 .workbuddy/tools/_mut_r5862.py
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
LOG = os.path.join(ROOT, 'majsoul_replay_logger.py')
INTER = os.path.join(ROOT, 'majsoul_interceptor.py')
PROBE = os.path.join(HERE, 'probe_r5862_replay_log.py')

MUTS = [
    ('M1 norm 改成猜',
     "    if len(t) == 2 and t[1] in _SUIT2M and t[0].isdigit():\n"
     "        return t\n"
     "    return '?'",
     "    return t"),
    ('M2 tehais 套两层',
     "            'tehais': list(tiles),",
     "            'tehais': [[tz] for tz in tiles],"),
    ('M3 feed 不判空',
     "        if not REPLAY_ON or not isinstance(gd, dict):\n            return",
     "        if not REPLAY_ON:\n            return"),
]

ISRC_MUTS = [
    ('M4 接线去掉',
     "                    _rl = getattr(self, '_replay_rec', None)\n"
     "                    if _rl is not None:\n"
     "                        _rl.feed(game_data)",
     "                    pass"),
]

src = io.open(LOG, encoding='utf-8').read()
isrc = io.open(INTER, encoding='utf-8').read()
killed, survived = 0, []
total = 0


def run_case(name, mut_log, mut_inter):
    global killed
    tmpdir = tempfile.mkdtemp(prefix='_mut5862_')
    try:
        io.open(os.path.join(tmpdir, 'majsoul_replay_logger.py'), 'w',
                encoding='utf-8').write(mut_log)
        io.open(os.path.join(tmpdir, 'majsoul_interceptor.py'), 'w',
                encoding='utf-8').write(mut_inter)
        probe_src = io.open(PROBE, encoding='utf-8').read()
        _old = ("ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))")
        assert _old in probe_src
        probe_src = probe_src.replace(_old, "ROOT = %r" % tmpdir)
        pfile = os.path.join(tmpdir, 'probe.py')
        io.open(pfile, 'w', encoding='utf-8').write(probe_src)
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join([tmpdir, ROOT])
        r = subprocess.run([sys.executable, '-X', 'utf8', pfile],
                           cwd=tmpdir, env=env, capture_output=True,
                           text=True, timeout=300)
        out = (r.stdout or '') + (r.stderr or '')
        if 'ModuleNotFoundError' in out:
            print('  ENVERR %-20s' % name)
            survived.append(name + '(enverr)')
            return
        if r.returncode != 0:
            killed += 1
            m = re.search(r'RESULT: (\d+) PASS / (\d+) FAIL', out)
            print('  KILLED   %-20s %s' % (name, m.group(0) if m else 'exit!=0'))
        else:
            survived.append(name)
            print('  SURVIVED %-20s' % name)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


for name, old, new in MUTS:
    total += 1
    if src.count(old) != 1:
        print('  SKIP  %-20s anchor %d' % (name, src.count(old)))
        survived.append(name + '(anchor)')
        continue
    run_case(name, src.replace(old, new, 1), isrc)

for name, old, new in ISRC_MUTS:
    total += 1
    if isrc.count(old) != 1:
        print('  SKIP  %-20s anchor %d' % (name, isrc.count(old)))
        survived.append(name + '(anchor)')
        continue
    run_case(name, src, isrc.replace(old, new, 1))

print()
print('=' * 60)
print('变异结果: %d/%d KILLED' % (killed, total))
print('=' * 60)
assert io.open(LOG, encoding='utf-8').read() == src, 'logger 被改'
assert io.open(INTER, encoding='utf-8').read() == isrc, 'interceptor 被改'
print('产品文件未改动 ✓')
if survived:
    for s in survived:
        print('  SURVIVED:', s)
    sys.exit(1)
sys.exit(0)
