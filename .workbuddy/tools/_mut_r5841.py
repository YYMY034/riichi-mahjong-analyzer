# -*- coding: utf-8 -*-
"""r58.41 变异器：证明埋点探针真能杀掉"日志查不出凶手"这一族回归。

用法：python -X utf8 _mut_r5841.py
"""
import io
import os
import re
import subprocess
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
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

PROBE = os.path.join(HERE, 'probe_r5841_decide_trace.py')

MUTS = [
    ('M1', '删掉 [FINAL] 终局汇总',
     "                auto_diag(\n"
     "                    '[FINAL] 最终出牌 %s｜危险 %d（本巡最低 %d）｜向听%s｜'\n",
     "                auto_diag(\n"
     "                    '最终出牌 %s｜危险 %d（本巡最低 %d）｜向听%s｜'\n"),
    ('M2', '去掉「⚠被改回」标记（语法安全版）',
     "('｜⚠被改回：' + '/'.join(_rev)) if _rev else ''",
     "''"),
    ('M3', '退向听闸门的 _trace_mark 删掉',
     "_trace_mark('退向听闸门')", "pass"),
    ('M4', '死待闸门的 _trace_mark 删掉',
     "_trace_mark('死待闸门')", "pass"),
    ('M5', '_trace_mark 里不再调用 _trace_diag',
     "                if _prev is not None:\n"
     "                    _trace_diag(_stage, _prev)",
     "                if False:\n"
     "                    _trace_diag(_stage, _prev)"),
    ('M6', '[DECIDE] 行去掉 dried 字段',
     "'fold=%s apply=%s dried=%s 立直%d家'",
     "'fold=%s apply=%s 立直%d家'"),
    ('M7', '[DECIDE] 行去掉旧牌危险度（只留新牌）',
     "%s(危%s) → %s(危%d)",
     "%s(?) → %s(危%d)"),
]


def run_probe():
    env = dict(os.environ)
    env['ZSMJ_NO_LOCK'] = '1'
    r = subprocess.run([sys.executable, '-X', 'utf8', PROBE],
                       capture_output=True, text=True, encoding='utf-8',
                       errors='replace', env=env, cwd=ROOT, timeout=120)
    out = (r.stdout or '') + (r.stderr or '')
    return r.returncode, len(re.findall(r'\[FAIL\]', out)), out


def main():
    rc, n, _ = run_probe()
    print('基线：rc=%d FAIL=%d（应为 0/0）' % (rc, n))
    if n:
        print('★探针在基线上就红 —— 先修探针★')
        return 1
    orig = open(SRC, encoding='utf-8').read()
    killed = 0
    total = 0
    try:
        for name, desc, old, new in MUTS:
            if old not in orig:
                print('  [SKIP] %s %s —— 锚点不存在' % (name, desc))
                continue
            total += 1
            with open(SRC, 'w', encoding='utf-8') as f:
                f.write(orig.replace(old, new, 1))
            try:
                rc2, n2, out2 = run_probe()
                # ★语法错误不算"被杀"★ —— 那是变异本身写坏了，不是探针的功劳
                if 'SyntaxError' in out2 or 'was never closed' in out2:
                    print('  [INVALID] %s %s —— 变异导致语法错误，不计入'
                          % (name, desc))
                    continue
                ok = (rc2 != 0) or (n2 > 0)
                print('  [%s] %s %s（rc=%d FAIL=%d）'
                      % ('KILLED' if ok else 'SURVIVED', name, desc, rc2, n2))
                # 回归脚本按 [PASS] 计数 ⇒ 一个变异被杀也要记一条
                print('  [%s] %s' % ('PASS' if ok else 'FAIL', name))
                if ok:
                    killed += 1
            finally:
                with open(SRC, 'w', encoding='utf-8') as f:
                    f.write(orig)
    finally:
        with open(SRC, 'w', encoding='utf-8') as f:
            f.write(orig)
    print('\n%d/%d KILLED' % (killed, total))
    print('%d/%d 通过（变异全部被杀）' % (killed, total))
    return 0 if killed == total else 1


if __name__ == '__main__':
    sys.exit(main())
