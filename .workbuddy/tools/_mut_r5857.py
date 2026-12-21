#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.57 变异测试 —— 确认探针能杀掉"改回旧行为"的变异体。

M1  SAFE_REL_GAP 改回 1（等于旧 `_d_new > _d_old`）
M2  立直时不再无条件拦（退回"看落差"）
M3  EXTREME_VETO_WALL 改 999（残局条件失效）
M4  _vt_ok 恒真（局面闸门失效）
M5  DRIED 表改回旧 p25~28（6/15/27/34）
M6  弃和排序键改回纯危险度
M7  _fz_sh 恒返回 99（向听键失效）

运行：python -X utf8 .workbuddy/tools/_mut_r5857.py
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
PROBE = os.path.join(HERE, 'probe_r5857_gate_matrix.py')

MUTS = [
    ('M1 gap=1',
     "SAFE_REL_GAP = int(os.environ.get('ZSMJ_SAFE_REL_GAP', '3'))",
     "SAFE_REL_GAP = int(os.environ.get('ZSMJ_SAFE_REL_GAP', '1'))"),
    ('M2 立直不拦',
     '                                if riichi_now:\n                                    _g_crossed = True',
     '                                if False:\n                                    _g_crossed = True'),
    ('M3 wall=999',
     "EXTREME_VETO_WALL = int(os.environ.get('ZSMJ_EXTREME_WALL', '15'))",
     "EXTREME_VETO_WALL = int(os.environ.get('ZSMJ_EXTREME_WALL', '999'))"),
    ('M4 vt_ok always',
     "            _vt_ok = False",
     "            _vt_ok = True"),
    ('M5 dried p25',
     "    1: int(os.environ.get('ZSMJ_DRIED_S1', '7')),\n"
     "    2: int(os.environ.get('ZSMJ_DRIED_S2', '12')),\n"
     "    3: int(os.environ.get('ZSMJ_DRIED_S3', '20')),\n"
     "    4: int(os.environ.get('ZSMJ_DRIED_S4', '29')),\n"
     "    5: int(os.environ.get('ZSMJ_DRIED_S5', '74')),",
     "    1: int(os.environ.get('ZSMJ_DRIED_S1', '6')),\n"
     "    2: int(os.environ.get('ZSMJ_DRIED_S2', '15')),\n"
     "    3: int(os.environ.get('ZSMJ_DRIED_S3', '27')),\n"
     "    4: int(os.environ.get('ZSMJ_DRIED_S4', '34')),"),
    ('M6 排序键纯危险度',
     '                    key=lambda r: (\n                        _fz_tier(r),\n                        _fz_sh(r),\n                        self._danger_of_result(r, riichi_now),',
     '                    key=lambda r: (\n                        self._danger_of_result(r, riichi_now),'),
    ('M7 安全层级失效',
     '                    return 0 if (_d - _fz_dmin) <= int(SAFE_REL_GAP) else 1',
     '                    return 0'),
    ('M8 _fz_sh 恒 99',
     '                _fz_rank = sorted(\n                    results,\n                    key=lambda r: (\n                        _fz_tier(r),\n                        _fz_sh(r),',
     '                _fz_sh0 = _fz_sh\n                _fz_sh = lambda _r: 99\n                _fz_rank = sorted(\n                    results,\n                    key=lambda r: (\n                        _fz_tier(r),\n                        _fz_sh(r),'),
]

src = open(SRC, encoding='utf-8').read()
killed, survived = 0, []

for name, old, new in MUTS:
    if src.count(old) != 1:
        print('  SKIP  %-20s 锚点不唯一 (n=%d)' % (name, src.count(old)))
        survived.append(name + '(anchor)')
        continue
    tmpdir = tempfile.mkdtemp(prefix='_mut5857_')
    open(os.path.join(tmpdir, '日麻记牌器增强版.py'), 'w',
         encoding='utf-8').write(src.replace(old, new, 1))
    probe_src = open(PROBE, encoding='utf-8').read()
    probe_src = probe_src.replace(
        "ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))",
        "ROOT = HERE")
    pfile = os.path.join(tmpdir, 'probe.py')
    open(pfile, 'w', encoding='utf-8').write(probe_src)
    r = subprocess.run([sys.executable, '-X', 'utf8', pfile],
                       capture_output=True, text=True, timeout=300)
    out = (r.stdout or '') + (r.stderr or '')
    if r.returncode != 0:
        killed += 1
        m = re.search(r'RESULT: (\d+) PASS / (\d+) FAIL', out)
        print('  KILLED   %-20s %s' % (name, m.group(0) if m else 'exit!=0'))
    else:
        survived.append(name)
        print('  SURVIVED %-20s ← 探针抓不到' % name)
    shutil.rmtree(tmpdir, ignore_errors=True)

print()
print('=' * 60)
print('变异结果: %d/%d KILLED' % (killed, len(MUTS)))
print('=' * 60)
if survived:
    for s in survived:
        print('  SURVIVED:', s)
    sys.exit(1)
sys.exit(0)
