# -*- coding: utf-8 -*-
"""r57.1 变异测试 —— 证明探针断言真有区分度

每个变异体都必须让探针产生 FAIL（被杀）；SURVIVED = 断言没测到真东西。
用法：python mut_r571_three_fixes.py
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r571_three_fixes.py')
PY = sys.executable

ORIG = io.open(SRC, encoding='utf-8').read()

MUTS = [
    ('M1 释放方法变成空操作（问题1 修复被撤）',
     "            if _inj.get(kind) is not None and _inj.get(kind) == _cur:\n"
     "                _inj.pop(kind, None)",
     "            if False:\n"
     "                _inj.pop(kind, None)"),

    ('M2 释放时忽略 epoch 守卫（会误撤别动作的标记）',
     "            if _inj.get(kind) is not None and _inj.get(kind) == _cur:",
     "            if True:"),

    ('M3 落地核对的释放调用删掉',
     "                    if kind == 'meld':\n"
     "                        self._auto_release_injected('meld')",
     "                    if False:\n"
     "                        self._auto_release_injected('meld')"),

    ('M4 死形：待牌判据反过来（有活张才判死）',
     "                if all(_left(_m) <= 0\n"
     "                       for _cs in _compl_sets for _m in _cs):",
     "                if all(_left(_m) > 0\n"
     "                       for _cs in _compl_sets for _m in _cs):"),

    ('M5 死形：对子路线漏掉（只算顺子）',
     "                if c >= 2:\n"
     "                    _compl_sets.append([t])          # 对子 → 等第 3 张",
     "                if False:\n"
     "                    _compl_sets.append([t])"),

    ('M6 死形惩罚不进总分',
     "                dead_shape_pen +                   # 【r57.1】死形构件：搭子待牌已全绝 ⇒ 该拆（负值）",
     "                0 * dead_shape_pen +"),

    ('M7 死形惩罚量级改 0（等于没罚）',
     "dead_shape_pen = -9.0 * len(_ds_hit)",
     "dead_shape_pen = 0.0 * len(_ds_hit)"),

    ('M8 死形检测把孤张也算搭子（过度判定）',
     "                if not _compl_sets:\n"
     "                    continue          # 纯孤张浮牌：不是搭子，不判死",
     "                if not _compl_sets:\n"
     "                    _compl_sets = [[t]]"),

    ('M9 概率分档阈值抬到 16%（13% 回落 7）',
     "if _wl_p is not None and float(_wl_p) * 100.0 >= 12.0:",
     "if _wl_p is not None and float(_wl_p) * 100.0 >= 16.0:"),

    ('M10 概率分档整个删掉（回到恒 7）',
     "                    _wl_d = 7\n"
     "                    try:\n"
     "                        _wl_p = _wl[3] if len(_wl) > 3 else None\n"
     "                        if _wl_p is not None and float(_wl_p) * 100.0 >= 12.0:\n"
     "                            _wl_d = 8\n"
     "                    except Exception:\n"
     "                        _wl_d = 7",
     "                    _wl_d = 7"),

    ('M11 top_hits 不返回 prob（回到 3 元组）',
     "out[_t] = (_rank, pos, _d, _p)",
     "out[_t] = (_rank, pos, _d)"),

    ('M12 评分端按概率加罚删掉',
     "                        if _wp_pct >= 16.0:\n"
     "                            wait_hit += 12.0\n"
     "                        elif _wp_pct >= 12.0:\n"
     "                            wait_hit += 7.0",
     "                        pass"),
]

TMP = tempfile.mkdtemp(prefix='mut571_')
ok = killed = survived = 0
try:
    for i, (name, old, new) in enumerate(MUTS, 1):
        if old not in ORIG:
            print('  [SKIP] %s —— 锚点没找到（源码已变）' % name)
            continue
        ok += 1
        d = os.path.join(TMP, 'm%d' % i)
        os.makedirs(d, exist_ok=True)
        mp = os.path.join(d, '日麻记牌器增强版.py')
        io.open(mp, 'w', encoding='utf-8').write(ORIG.replace(old, new, 1))
        try:
            r = subprocess.run([PY, PROBE, mp], capture_output=True,
                               timeout=180, cwd=ROOT)
            out = (r.stdout or b'').decode('utf-8', 'replace')
            err = (r.stderr or b'').decode('utf-8', 'replace')
        except subprocess.TimeoutExpired:
            out, err, r = '', 'TIMEOUT', None
        if r is not None and r.returncode != 0:
            killed += 1
            fails = [ln.strip() for ln in out.splitlines() if 'FAIL' in ln]
            print('  [KILLED] %s' % name)
            for ln in fails[:3]:
                print('           %s' % ln)
        else:
            survived += 1
            print('  [SURVIVED] %s  ← 断言没测到！' % name)
            if err.strip():
                print('           stderr: %s' % err.strip()[:200])
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print()
print('变异结果：%d 个 / KILLED=%d SURVIVED=%d' % (ok, killed, survived))
sys.exit(0 if survived == 0 and ok > 0 else 1)
