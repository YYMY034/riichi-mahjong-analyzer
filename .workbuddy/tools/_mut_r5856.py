#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.56 变异测试 —— 确认探针能杀掉"改回旧行为"的变异体。

M1: FOLD_LAG_ENDGAME_WALL 改回 99（残局门槛失效）
M2: 威胁判据改回听牌率估计
M3: 进张护栏去掉 2 倍断层豁免
M4: 弃和牌效闸门改成恒不触发
M5: 残局门槛改成 0（永远不交枪）

每个变异体在临时副本上跑探针，必须 FAIL。

运行：python .workbuddy/tools/_mut_r5856.py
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
PROBE = os.path.join(HERE, 'probe_r5856_fold_sanity.py')

MUTS = [
    ('M1 wall=99',
     "FOLD_LAG_ENDGAME_WALL = int(os.environ.get(\n    'ZSMJ_FOLD_LAG_WALL', '18'))",
     "FOLD_LAG_ENDGAME_WALL = int(os.environ.get(\n    'ZSMJ_FOLD_LAG_WALL', '99'))"),
    ('M2 threat=tp',
     "                        _threat = bool(riichi_pos)",
     "                        _threat = bool(riichi_pos)\n"
     "                        if (not _threat and _tac_tp is not None):\n"
     "                            _threat = float(_tac_tp) >= float(FOLD_WARN_TP)"),
    ('M3 guard always',
     "                                if riichi_now:" + chr(10) +
     "                                    _g_crossed = True",
     "                                if True:" + chr(10) +
     "                                    _g_crossed = True"),
    ('M4 fz never fires',
     "                            and _fz_head_uk * 2 <= _fz_best_uk):",
     "                            and _fz_head_uk * 2 <= -1):"),
    ('M5 wall=0',
     "FOLD_LAG_ENDGAME_WALL = int(os.environ.get(\n    'ZSMJ_FOLD_LAG_WALL', '18'))",
     "FOLD_LAG_ENDGAME_WALL = int(os.environ.get(\n    'ZSMJ_FOLD_LAG_WALL', '0'))"),
]

src = open(SRC, encoding='utf-8').read()
killed = 0
survived = []

for name, old, new in MUTS:
    if src.count(old) != 1:
        print('  SKIP  %-18s 锚点不唯一 (n=%d)' % (name, src.count(old)))
        survived.append(name + '(anchor)')
        continue
    tmpdir = tempfile.mkdtemp(prefix='_mut5856_')
    tgt = os.path.join(tmpdir, '日麻记牌器增强版.py')
    open(tgt, 'w', encoding='utf-8').write(src.replace(old, new))
    # 探针用相对 ROOT 找产品文件，所以把探针也复制进去并改成同目录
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
        print('  KILLED  %-18s %s' % (name, m.group(0) if m else 'exit!=0'))
    else:
        survived.append(name)
        print('  SURVIVED %-18s ← 探针抓不到这个变异' % name)
    shutil.rmtree(tmpdir, ignore_errors=True)

total = len(MUTS)
print()
print('=' * 60)
print('变异结果: %d/%d KILLED' % (killed, total))
print('=' * 60)
if survived:
    for s in survived:
        print('  SURVIVED:', s)
    sys.exit(1)
sys.exit(0)
