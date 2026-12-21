#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.36 变异器（r58.58 重构：产品文件全程只读）。

★2026-11-05★ 旧版 `io.open(SRC, 'w')` **原地改写产品文件**，靠 `finally`
恢复。进程一旦被打断（超时/异常退出）产品文件会留成残缺甚至 0 字节 ——
今天就这样清空过两次。现在把变异体与探针放进临时目录跑。

用法：python -X utf8 .workbuddy/tools/_mut_r5836.py
"""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools',
                     'probe_r5836_fold_lag.py')
PY = sys.executable

MUTS = [
    ('M1 恒不触发',
     "                            if _lag > float(FOLD_LAG_RATIO) and _endgame:",
     "                            if False:"),
    ('M2 去掉威胁条件',
     "                        if (not FOLD_LAG_NEEDS_THREAT) or _threat:",
     "                        if True:"),
    ('M3 RATIO 999',
     "FOLD_LAG_RATIO = float(os.environ.get('ZSMJ_FOLD_LAG_RATIO', '5.0'))",
     "FOLD_LAG_RATIO = 999.0"),
    ('M4 MIN_TURN 999',
     "FOLD_LAG_MIN_TURN = int(os.environ.get('ZSMJ_FOLD_LAG_MIN_TURN', '8'))",
     "FOLD_LAG_MIN_TURN = 999"),
    ('M4b 残局门槛恒真',
     '                            _endgame = (0 < _tl_lag\n'
     '                                        <= int(FOLD_LAG_ENDGAME_WALL))',
     '                            _endgame = True'),
    ('M6 Δ<=0 记 0.0',
     "                        _lag = (float(_t) / _d) if _d > 0 else 999.0",
     "                        _lag = (float(_t) / _d) if _d > 0 else 0.0"),
    ('M7 起手条件去掉未出过牌',
     "                    and int(getattr(self, '_round_my_discards', 0) or 0) == 0",
     "                    and True"),
    ('M8 巡目不取舍牌区',
     "                    if _riv_n > _turns:",
     "                    if False:"),
    ('M10 新局不重置起手向听',
     "            self._round_start_shanten = None\n"
     "            self._round_my_discards = 0",
     "            self._round_my_discards = 0"),
]

NL = chr(10)


def patch_probe_root(text, new_root):
    """把探针里的 ROOT 多行赋值整块换掉（不依赖转义）。"""
    out = []
    lines = text.split(NL)
    i = 0
    hit = False
    while i < len(lines):
        if lines[i].startswith('ROOT = os.path.dirname('):
            out.append('ROOT = ' + repr(new_root))
            i += 1
            while i < len(lines) and '__file__' not in lines[i]:
                i += 1
            if i < len(lines):
                i += 1          # 跳过含 __file__ 的收尾行
            hit = True
            continue
        out.append(lines[i])
        i += 1
    assert hit, '探针里没找到 ROOT 定义'
    return NL.join(out)


def run_in_tmp(mutated_src):
    tmpdir = tempfile.mkdtemp(prefix='_mut5836_')
    try:
        io.open(os.path.join(tmpdir, '日麻记牌器增强版.py'), 'w',
                encoding='utf-8').write(mutated_src)
        probe_src = io.open(PROBE, encoding='utf-8').read()
        probe_src = patch_probe_root(probe_src, tmpdir)
        pfile = os.path.join(tmpdir, 'probe.py')
        io.open(pfile, 'w', encoding='utf-8').write(probe_src)
        # 依赖模块（mahjong_analyzer_complete / bb_sim2）在项目根，
        # PYTHONPATH 必须带上，否则探针一启动就 ModuleNotFoundError，
        # rc=1 会被误判成 KILLED（假绿）。
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(
            [tmpdir, ROOT, os.path.join(ROOT, '.workbuddy', 'tools')]
            + ([env['PYTHONPATH']] if env.get('PYTHONPATH') else []))
        r = subprocess.run([PY, '-X', 'utf8', pfile], cwd=tmpdir,
                           env=env, capture_output=True, text=True,
                           timeout=300)
        out = (r.stdout or '') + (r.stderr or '')
        if 'ModuleNotFoundError' in out or 'ImportError' in out:
            return 3, out          # 3 = 环境错误，不算 KILLED
        return r.returncode, out
    finally:
        try:
            shutil.rmtree(tmpdir, ignore_errors=True)
        except Exception:
            pass   # 环境安全闸门可能拒绝清理（CHAT_REFERENCE_PROTECTED）；保留目录不影响判定


def run_probe():
    r = subprocess.run([PY, '-X', 'utf8', PROBE], cwd=ROOT,
                       capture_output=True, text=True, timeout=300)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def main():
    orig = io.open(SRC, encoding='utf-8').read()
    if len(orig) < 100000:
        print('!! 产品文件异常（长度 %d），中止' % len(orig))
        return 2
    print('基线…')
    rc0, out0 = run_probe()
    print('  基线 rc=%d %s' % (rc0, [l.strip() for l in out0.splitlines()
                                    if '失败项' in l][:1]))
    killed, survived = [], []
    for name, old, new in MUTS:
        if orig.count(old) != 1:
            print('  [SKIP] %s —— 锚点命中 %d' % (name, orig.count(old)))
            survived.append(name)
            continue
        rc, out = run_in_tmp(orig.replace(old, new, 1))
        reds = [l.strip() for l in out.splitlines() if '[FAIL]' in l]
        if rc == 3:
            print('  [ENVERR] %s —— 依赖缺失，跳过' % name)
            survived.append(name + '(enverr)')
        elif rc != 0 and reds:
            print('  [KILLED] %s → 红 %d 项：%s'
                  % (name, len(reds), reds[0][:60]))
            killed.append(name)
        else:
            print('  [SURVIVED] %s' % name)
            survived.append(name)
    print('-' * 66)
    print('KILLED %d / %d' % (len(killed), len(MUTS)))
    if survived:
        print('存活：' + ' / '.join(survived))
    now = io.open(SRC, encoding='utf-8').read()
    if now != orig:
        print('!! 警告：产品文件在运行期间被改动（%d -> %d）'
              % (len(orig), len(now)))
        return 2
    return 0 if not survived else 1


if __name__ == '__main__':
    sys.exit(main())
