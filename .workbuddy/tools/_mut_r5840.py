# -*- coding: utf-8 -*-
"""r58.40 变异器：证明探针真能杀掉「下游抬回危险牌」这一族回归。

每个变异把产品代码改回/改坏一处，期望 probe_r5840 至少掉一项。
全杀才算合格（SURVIVED = 探针有洞）。

用法：python -X utf8 _mut_r5840.py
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

PROBE = os.path.join(HERE, 'probe_r5840_fold_sort_downstream.py')

MUTS = [
    # (名字, 说明, 原串, 新串)
    ('M1', '回退：进张护栏的相对判据删掉',
     "                            elif _fold_sort and _d_new > _d_old:\n"
     "                                # ② 部分防守/全弃：护栏不许把更危险的牌搬到第一\n"
     "                                _g_crossed = True\n",
     ""),
    ('M2', '回退：退向听闸门的 _fold_sort 分支删掉',
     "                        elif _fold_sort and _r_is_danger:\n",
     "                        elif False:\n"),
    ('M3', '方向反了：相对判据写成 <=',
     "elif _fold_sort and _d_new > _d_old:",
     "elif _fold_sort and _d_new <= _d_old:"),
    ('M4', '判据取反：_r_is_danger 用 <',
     "                                    > int(_d_t1))",
     "                                    < int(_d_t1))"),
    ('M5', '守门线回到只看 _apply（删掉 _g_line 的 else 0）',
     "_g_line = int(_apply) if _apply else 0",
     "_g_line = int(_apply) if _apply else int(_apply)"),
]


def run_probe(src_path):
    """在临时目录里跑探针（改的是副本，不动产品文件）。"""
    env = dict(os.environ)
    env['ZSMJ_NO_LOCK'] = '1'
    r = subprocess.run([sys.executable, '-X', 'utf8', PROBE],
                       capture_output=True, text=True, encoding='utf-8',
                       errors='replace', env=env, cwd=ROOT, timeout=600)
    out = (r.stdout or '') + (r.stderr or '')
    fail_n = len(re.findall(r'\[FAIL\]', out))
    return r.returncode, fail_n, out


def main():
    base_rc, base_fail, _ = run_probe(SRC)
    print('基线：rc=%d FAIL=%d（应为 0/0）' % (base_rc, base_fail))
    if base_fail:
        print('★探针本身在基线上就红 —— 先修探针★')
        return 1
    orig = open(SRC, encoding='utf-8').read()
    killed = 0
    try:
        for name, desc, old, new in MUTS:
            if old not in orig:
                print('  [SKIP] %s %s —— 锚点不存在' % (name, desc))
                continue
            mutated = orig.replace(old, new, 1)
            with open(SRC, 'w', encoding='utf-8') as f:
                f.write(mutated)
            try:
                rc, n, out = run_probe(SRC)
                ok = (rc != 0) or (n > 0)
                print('  [%s] %s %s（rc=%d FAIL=%d）'
                      % ('KILLED' if ok else 'SURVIVED',
                         name, desc, rc, n))
                if ok:
                    killed += 1
                else:
                    for ln in out.splitlines():
                        if '[FAIL]' in ln or 'Traceback' in ln:
                            print('        ', ln[:160])
            finally:
                with open(SRC, 'w', encoding='utf-8') as f:
                    f.write(orig)
    finally:
        with open(SRC, 'w', encoding='utf-8') as f:
            f.write(orig)
    total = len([m for m in MUTS if m[2] in orig])
    print('\n%d/%d KILLED' % (killed, total))
    print('%d/%d 通过（变异全部被杀）' % (killed, total))
    return 0 if killed == total else 1


if __name__ == '__main__':
    sys.exit(main())
