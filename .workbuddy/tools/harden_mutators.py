# -*- coding: utf-8 -*-
"""r58.68：给「原地改写产品文件」的变异器加进程级兜底恢复。

今天产品文件被清空过 3 次（每次 0 字节）。根因：旧变异器用

    orig = open(SRC).read()
    try:
        open(SRC, 'w').write(orig.replace(old, new, 1))   # 原地改写
        run_probe()
    finally:
        open(SRC, 'w').write(orig)                        # 靠 finally 恢复

进程被强杀时 `finally` 不执行，而 `open(SRC,'w')` 已截断文件 ⇒ 0 字节。

## 插入位置（关键）

**必须插在文件顶层**，即 `SRC = ...` 之后、第一个 `def` 之前。
第一版插在 `orig = ...` 之后 —— 那在很多脚本里位于 `def main()` 内部，
插入的 `try:` 块会把后面的代码顶出函数体，直接语法错误。

顶层版本的守卫**自己读一次 SRC** 做快照，不依赖任何局部变量。

用法：
    python -X utf8 .workbuddy/tools/harden_mutators.py            # dry-run
    python -X utf8 .workbuddy/tools/harden_mutators.py --apply
"""
import glob
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
TOOLS = os.path.join(ROOT, '.workbuddy', 'tools')
MARK = 'r58.68-process-guard'

GUARD = '''# ══════════════════════════════════════════════════════════════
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
                        '[r58.68] 已恢复产品文件（%d 字节）\\n' % len(_snap))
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

'''

RE_SRC = re.compile("^SRC\s*=\s*.*$", re.M)
RE_HASWRITE = re.compile(r"(?:io\.)?open\(SRC,\s*'w'")


def find_targets():
    out = []
    for f in sorted(glob.glob(os.path.join(TOOLS, '_mut_*.py'))):
        try:
            s = io.open(f, encoding='utf-8', errors='replace').read()
        except Exception:
            continue
        if MARK in s or 'mkdtemp' in s:
            continue
        if RE_SRC.search(s) and RE_HASWRITE.search(s):
            out.append(f)
    return out


def apply_one(path, dry=False):
    s = io.open(path, encoding='utf-8', errors='replace').read()
    m = RE_SRC.search(s)
    if not m:
        return False, 'no SRC anchor'
    ins = m.end()
    head = s[:ins]
    add = ''
    if not re.search(r'^import os\b', head, re.M):
        add += 'import os\n'
    if not re.search(r'^import sys\b', head, re.M):
        add += 'import sys\n'
    new = head + add + GUARD + s[ins:]
    if not dry:
        try:
            compile(new, path, 'exec')
        except SyntaxError as e:
            return False, 'SyntaxError: %s' % e
        io.open(path, 'w', encoding='utf-8').write(new)
    return True, 'ok'


def main():
    dry = '--apply' not in sys.argv
    targets = find_targets()
    print('=' * 66)
    print('待加固：%d 个%s' % (len(targets), '（dry-run）' if dry else ''))
    print('=' * 66)
    ok = 0
    for f in targets:
        good, why = apply_one(f, dry=dry)
        print('  %-48s %s' % (os.path.basename(f), why))
        if good:
            ok += 1
    print()
    print('可加固 %d 个' % ok)
    if dry:
        print('加 --apply 真正写入')


if __name__ == '__main__':
    main()
