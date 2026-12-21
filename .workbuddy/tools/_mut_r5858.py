#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.58 变异测试 —— 役牌对子保护。

M1 单对役牌不返回 9（退回旧的"一律 6"）
M2 客风返回 6（失去"更该拆"的档位）
M3 权重退回 1.5
M4 单对分支不读风位（风牌全当普通对子）
M5 三元牌判定去掉

运行：python -X utf8 .workbuddy/tools/_mut_r5858.py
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
PROBE = os.path.join(HERE, 'probe_r5858_yakuhai_pair.py')

MUTS = [
    ('M1 单对役牌退回 6',
     "                if _hn in (_pw, _rw) or tile.value in (5, 6, 7):\n"
     "                    return 9",
     "                if _hn in (_pw, _rw) or tile.value in (5, 6, 7):\n"
     "                    return 6"),
    ('M2 客风退回 6',
     "                return 4\n            return 6",
     "                return 6\n            return 6"),
    ('M3 权重退回 1.5',
     "                'pair': pair_struct * 3.0,                       # 对子结构",
     "                'pair': pair_struct * 1.5,                       # 对子结构"),
    ('M4 不读风位',
     "                try:\n"
     "                    _pw = self.turn_manager.wind_names.get(\n"
     "                        self.turn_manager.get_my_position(), '')\n"
     "                    _rw = self.round_wind_var.get()\n"
     "                except Exception:\n"
     "                    _pw, _rw = '', ''",
     "                _pw, _rw = '', ''"),
    ('M5 三元判定去掉',
     "                if _hn in (_pw, _rw) or tile.value in (5, 6, 7):",
     "                if _hn in (_pw, _rw):"),
]

src = io.open(SRC, encoding='utf-8').read()
killed, survived = 0, []

for name, old, new in MUTS:
    if src.count(old) != 1:
        print('  SKIP  %-20s 锚点命中 %d' % (name, src.count(old)))
        survived.append(name + '(anchor)')
        continue
    tmpdir = tempfile.mkdtemp(prefix='_mut5858_')
    try:
        io.open(os.path.join(tmpdir, '日麻记牌器增强版.py'), 'w',
                encoding='utf-8').write(src.replace(old, new, 1))
        probe_src = io.open(PROBE, encoding='utf-8').read()
        _old_root = ("ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))")
        assert _old_root in probe_src, '探针 ROOT 锚点未命中'
        probe_src = probe_src.replace(_old_root, "ROOT = %r" % tmpdir)
        probe_src = probe_src.replace(
            "sys.path.insert(0, HERE)", "sys.path.insert(0, %r)"
            % os.path.join(ROOT, '.workbuddy', 'tools'))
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
            continue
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

print()
print('=' * 60)
print('变异结果: %d/%d KILLED' % (killed, len(MUTS)))
print('=' * 60)
_now = io.open(SRC, encoding='utf-8').read()
assert _now == src, '产品文件在运行期间被改动！'
print('产品文件未改动 ✓')
if survived:
    for s in survived:
        print('  SURVIVED:', s)
    sys.exit(1)
sys.exit(0)
