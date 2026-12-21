#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.65 变异测试 —— 里宝期望 + 日志字段 + 立直折价。

M1 _ura_dora_expect 恒返回 0（等于没有）
M2 去掉 [0,2] 裁剪（可能给出荒谬值）
M3 立直决策去掉里宝折价
M4 把里宝加进 _estimate_han_potential（重犯 BAD 12→30 那个错）
M5 SNAP 去掉宝牌字段
M6 LAYOUT 去掉舍牌明细

运行：python -X utf8 .workbuddy/tools/_mut_r5865.py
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
PROBE = os.path.join(HERE, 'probe_r5865_ura_dora.py')

MUTS = [
    ('M1 里宝恒 0',
     "            return max(0.0, min(2.0, _exp))",
     "            return 0.0"),
    ('M2 去掉裁剪',
     "            return max(0.0, min(2.0, _exp))",
     "            return _exp"),
    ('M3 去掉立直折价',
     "        if _ura > 0:\n"
     "            _pot = max(0.0, float(_pot) - _ura)",
     "        if False:\n"
     "            _pot = max(0.0, float(_pot) - _ura)"),
    ('M4 里宝加进共用基线',
     "        han = 0.0\n        parts = []",
     "        han = 0.0\n"
     "        parts = []\n"
     "        try:\n"
     "            han += self._ura_dora_expect(tiles)\n"
     "        except Exception:\n"
     "            pass"),
    ('M5 SNAP 去掉宝牌',
     "'阈值%s 剩%s张 分差%s 宝[%s] 示[%s] ⇒ Top1=%s'",
     "'阈值%s 剩%s张 分差%s ⇒ Top1=%s'"),
    ('M6 LAYOUT 去掉河明细',
     "                _disc_txt = ''\n"
     "                try:\n"
     "                    _dl = list(",
     "                _disc_txt = ''\n"
     "                try:\n"
     "                    _dl = []  #"),
]

src = io.open(SRC, encoding='utf-8').read()
killed, survived = 0, []

for name, old, new in MUTS:
    if src.count(old) != 1:
        print('  SKIP  %-24s anchor %d' % (name, src.count(old)))
        survived.append(name + '(anchor)')
        continue
    tmpdir = tempfile.mkdtemp(prefix='_mut5865_')
    try:
        io.open(os.path.join(tmpdir, '日麻记牌器增强版.py'), 'w',
                encoding='utf-8').write(src.replace(old, new, 1))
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
        if 'ModuleNotFoundError' in out or 'SyntaxError' in out:
            print('  ENVERR %-24s' % name)
            survived.append(name + '(enverr)')
            continue
        if r.returncode != 0:
            killed += 1
            m = re.search(r'RESULT: (\d+) PASS / (\d+) FAIL', out)
            print('  KILLED   %-24s %s'
                  % (name, m.group(0) if m else 'exit!=0'))
        else:
            survived.append(name)
            print('  SURVIVED %-24s' % name)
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
