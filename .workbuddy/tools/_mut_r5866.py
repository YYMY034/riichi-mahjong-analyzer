#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.66 变异测试 —— 守门重分区组内排序。

四个变异都锚定**完整代码块**（不用短串，避免 `if riichi_now:` 这种
8 处同形的宽泛匹配）。

M1 第一段改回原序（等于没修）
M2 组内排序改成降序（反了）
M3 第二段改回原序
M4 第一段把 drop2 排到前面（破坏保向听优先）

运行：python -X utf8 .workbuddy/tools/_mut_r5866.py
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
PROBE = os.path.join(HERE, 'probe_r5866_guard_repartition.py')

NL = chr(10)


def blk(indent, riichi_kw='riichi_now', swap=False):
    """构造某缩进下的 results[:] = sorted(...) + sorted(...) 块文本。"""
    p = ' ' * indent
    k = 'sorted(_drop2' if swap else 'sorted(_keep2'
    d = 'sorted(_keep2' if swap else 'sorted(_drop2'
    return (
        p + "results[:] = (" + NL
        + p + "    " + k + ", key=lambda r: (" + NL
        + p + "        self._danger_of_result(r, " + riichi_kw + ")," + NL
        + p + "        -float(r.get('total_score', 0.0) or 0.0)))" + NL
        + p + "    + " + d + ", key=lambda r: (" + NL
        + p + "        self._danger_of_result(r, " + riichi_kw + ")," + NL
        + p + "        -float(r.get('total_score', 0.0) or 0.0))))")


# 第一段（缩进 32）
B1 = blk(32)
# 第二段（缩进 24）
B2 = blk(24)
# 降序版（缩进 32，keep2 的 key 取负）
B1_DESC = (
    ' ' * 32 + "results[:] = (" + NL
    + ' ' * 36 + "sorted(_keep2, key=lambda r: (" + NL
    + ' ' * 40 + "-self._danger_of_result(r, riichi_now)," + NL
    + ' ' * 40 + "-float(r.get('total_score', 0.0) or 0.0)))" + NL
    + ' ' * 36 + "+ sorted(_drop2, key=lambda r: (" + NL
    + ' ' * 40 + "self._danger_of_result(r, riichi_now)," + NL
    + ' ' * 40 + "-float(r.get('total_score', 0.0) or 0.0))))")

MUTS = [
    ('M1 第一段原序',
     B1,
     ' ' * 32 + "results[:] = _keep2 + _drop2"),
    ('M2 组内降序',
     B1,
     B1_DESC),
    ('M3 第二段原序',
     B2,
     ' ' * 24 + "results[:] = _keep2 + _drop2"),
    ('M4 drop 排前',
     B1,
     blk(32, swap=True)),
]

src = io.open(SRC, encoding='utf-8').read()
killed, survived = 0, []

for name, old, new in MUTS:
    n = src.count(old)
    if n != 1:
        print('  SKIP  %-18s anchor %d' % (name, n))
        survived.append(name + '(anchor)')
        continue
    tmpdir = tempfile.mkdtemp(prefix='_mut5866_')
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
            print('  ENVERR %-18s' % name)
            survived.append(name + '(enverr)')
            continue
        if r.returncode != 0:
            killed += 1
            m = re.search(r'RESULT: (\d+) PASS / (\d+) FAIL', out)
            print('  KILLED   %-18s %s'
                  % (name, m.group(0) if m else 'exit!=0'))
        else:
            survived.append(name)
            print('  SURVIVED %-18s' % name)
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
