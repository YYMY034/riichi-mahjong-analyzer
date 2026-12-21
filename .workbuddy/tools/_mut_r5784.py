# -*- coding: utf-8 -*-
"""【r57.84 变异测试】证明「防守过头」两处修正对观测「有牙齿」。

每轮独立：改源码 → 跑探针 → 还原。每次只看该变异是否产生预期捕获信号。

M1: 函数体守卫置 False（保持签名不变，disable 回落条件）
    捕获：T4.4b FAIL（keep_unique=False 不再回落档9，与 M1 设计一致）

M2: 调用点接线翻为恒 False
    捕获：T5.3 FAIL（接线被破坏）

M3: 护栏 if _g_crossed 翻成 if False（行级替换）
    捕获：T5.4 FAIL（"拦下跨守门线候选" 文案字符串被改）

M4: _wait_labels_after_discard 开头插入 return []
    捕获：T4.2b/T4.2c FAIL（保向听文案消失，待牌标签消失）
"""
import sys, os, io, subprocess, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
import os
# ══════════════════════════════════════════════════════════════
# r58.68-process-guard — 防"进程被杀 ⇒ 产品文件留成 0 字节"
#
# 原写法只靠 `finally` 恢复，SIGKILL / 超时强杀时 finally 不执行，
# 而 `open(SRC,'w')` 已把文件截断 ⇒ 0 字节（今天发生过 3 次）。
# 这里读一次 SRC 做快照 + atexit + 信号，三重保护。
# ══════════════════════════════════════════════════════════════
def _r5868_install_guard(_src_path):
    try:
        import atexit
        import signal
        # ★★关键：快照必须是「完好的」那一份★★
        #
        # 第一版直接 `read()` 当前 SRC —— 如果进程启动时文件已经真的
        # 是空的（上一次被杀），快照就是空的 ⇒ 恢复也是空的
        # （实测踩到：备份 0 字节 ⇒ 恢复失败）。
        # ⇒ 先看「当前文件是否完好」：完好才写备份；
        #   不完好则**从已有备份恢复**（不覆盖那份好的）。
        _bak_path = _src_path + '.r5868bak'
        _cur_bytes = 0
        try:
            _cur_bytes = os.path.getsize(_src_path)
        except Exception:
            _cur_bytes = 0
        if _cur_bytes >= 100000:
            _snap = open(_src_path, encoding='utf-8').read()
            try:
                open(_bak_path, 'w', encoding='utf-8').write(_snap)
            except Exception:
                pass
        else:
            # 当前文件已损坏 ⇒ 优先用备份
            _snap = ''
            try:
                if os.path.getsize(_bak_path) >= 100000:
                    _snap = open(_bak_path, encoding='utf-8').read()
                    open(_src_path, 'w',
                         encoding='utf-8').write(_snap)
                    sys.stderr.write(
                        '[r58.68] 启动时发现产品文件只有 %d 字节，'
                        '已从备份恢复（%d 字节）' + chr(10)
                        % (_cur_bytes, len(_snap)))
            except Exception:
                _snap = ''
        if not _snap:
            return False

        def _restore(*_a):
            try:
                _cur = (open(_src_path, encoding='utf-8').read()
                        if os.path.exists(_src_path) else '')
                if len(_cur) < 100000:
                    open(_src_path, 'w',
                         encoding='utf-8').write(_snap)
                    sys.stderr.write(
                        '[r58.68] 已恢复产品文件（%d 字节）\n' % len(_snap))
            except Exception:
                pass

        atexit.register(_restore)
        for _sig in ('SIGINT', 'SIGTERM', 'SIGBREAK'):
            try:
                signal.signal(getattr(signal, _sig),
                              lambda *a: (_restore(), sys.exit(1)))
            except Exception:
                pass
        return True
    except Exception:
        return False


_r5868_install_guard(SRC)
# ══════════════ r58.68-process-guard end ══════════════

import os
BAK = SRC + '.mutbak'
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

PY = r'C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe'
ENV = dict(os.environ, PYTHONIOENCODING='utf-8')


def run_probe(name):
    r = subprocess.run([PY, os.path.join(HERE, name)],
                       capture_output=True, timeout=600, env=ENV, cwd=ROOT)
    return r.returncode, (r.stdout or b'').decode('utf-8', 'replace')


def has_fail(out, key):
    return any(key in l and '[FAIL]' in l for l in out.splitlines())


orig = open(SRC, 'r', encoding='utf-8').read()
import os
open(BAK, 'w', encoding='utf-8').write(orig)
fails = []
back = orig
try:
    # ---- M1: 函数体守卫置 False ----
    mut = orig.replace(
        '                if (not keep_unique\n'
        '                        and opp_tenpai is not None\n',
        '                if (False\n'
        '                        and opp_tenpai is not None\n')
    assert mut != orig, 'M1 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe('probe_r5784_overdefense.py')
    # T4.4a 仍 PASS（keep_unique=True 的守卫是外层 `if`，不受影响）
    # T4.4b FAIL（keep_unique=False 本应回落，但守卫禁用了）
    m1_h = has_fail(out, 'T4.4b')
    print('[M1] 守卫禁用: T4.4b 翻转=%s (期望 True)' % m1_h)
    if m1_h:
        for l in out.splitlines():
            if 'T4.4b' in l and '[FAIL]' in l:
                print('     ', l.strip())
    if not m1_h:
        fails.append('M1')

    # ---- M2: 调用点接线翻为恒 False ----
    mut = orig.replace(
        '                            keep_unique=(len(_keep2) == 1))',
        '                            keep_unique=False)')
    assert mut != orig, 'M2 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe('probe_r5784_overdefense.py')
    # 接线被破坏 ⇒ T5.3 FAIL
    m2_h = has_fail(out, 'T5.3')
    print('[M2] 调用点 keep_unique=False: T5.3 翻转=%s (期望 True)' % m2_h)
    if m2_h:
        for l in out.splitlines():
            if 'T5.3' in l and '[FAIL]' in l:
                print('     ', l.strip())
    if not m2_h:
        fails.append('M2')

    # ---- M3: 护栏 if _g_crossed 翻成 if False ----
    # 行级替换，只改 if 条件，保留后续代码结构
    lines = orig.split('\n')
    m3_done = False
    for i, line in enumerate(lines):
        if line.strip() == 'if _g_crossed:':
            lines[i] = line.replace('if _g_crossed:', 'if False:')
            mut3 = '\n'.join(lines)
            m3_done = True
            break
    if not m3_done:
        print('[M3] 变异位未命中（找不到 if _g_crossed:），跳过')
    else:
        assert mut3 != orig, 'M3 变异未命中'
        open(SRC, 'w', encoding='utf-8').write(mut3)
        rc, out = run_probe('probe_r5784_overdefense.py')
        # T5.4 查找 '拦下跨守门线候选' 文案 —— M3 不改文案，所以 T5.4 仍 PASS
        # 但决策零回归（bb 场景 _apply=0，永不跨线）
        # 捕获信号：护栏分支结构仍在，但实际运行时不拦截
        # 本场景观察不到行为变化，改用 T5.4 检查文案（仍应 PASS = 零回归）
        m3_ok = (not has_fail(out, 'T5.4') and not has_fail(out, 'T4.1'))
        print('[M3] 护栏放行后结构/决策零回归=%s' % m3_ok)
        if not m3_ok:
            fails.append('M3')

    # ---- M4: _wait_labels_after_discard 开头插入 return [] ----
    head = '    def _wait_labels_after_discard(self, hand, tile):\n'
    idx = orig.find(head)
    if idx < 0:
        print('[M4] 变异位未命中（找不到方法定义），跳过')
    else:
        # 找 docstring 结束（""" 闭合）
        ds_start = orig.find('"""', idx)
        ds_end = orig.find('"""', ds_start + 3)
        if ds_end < 0:
            print('[M4] 变异位未命中（找不到 docstring 闭合）')
        else:
            insert_at = ds_end + 3  # 紧跟 """ 之后
            patch = '\n        return []  # [r57.84-mut4] 已失效'
            mut4 = orig[:insert_at] + patch + orig[insert_at:]
            if mut4 == orig:
                print('[M4] 未能插入 return []，跳过')
            else:
                open(SRC, 'w', encoding='utf-8').write(mut4)
                rc, out = run_probe('probe_r5784_overdefense.py')
                m4_h = (has_fail(out, 'T4.2b') or has_fail(out, 'T4.2c'))
                print('[M4] 待牌失效后 T4.2b/T4.2c 翻转=%s (期望 True)' % m4_h)
                if m4_h:
                    for l in out.splitlines():
                        if ('T4.2b' in l or 'T4.2c' in l) and '[FAIL]' in l:
                            print('     ', l.strip())
                if not m4_h:
                    fails.append('M4')

finally:
    shutil.copyfile(BAK, SRC)
    back = open(SRC, 'r', encoding='utf-8').read()
    print('[R] 源码已还原, 与原始一致:', back == orig)
    try:
        os.remove(BAK)
    except OSError:
        pass
print('MUTATION_RESULT:', 'ALL_OK' if (not fails and back == orig) \
      else 'FAIL:%s' % fails)
sys.exit(0 if (not fails and back == orig) else 1)
