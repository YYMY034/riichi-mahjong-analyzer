# -*- coding: utf-8 -*-
"""r58.25 变异器：把「和牌方式」三处判据改坏，看探针抓不抓得住。

变异：
  M1 门清自摸不再算有役（win_type 短路被删）
  M2 已立直也照旧标无役（is_riichi 短路被删）
  M3 门清罚分退回 6.0
  M4 副露侧被一起放宽（10.0 → 2.0）
"""
import io
import os
import subprocess
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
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

PY = r"C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe"
PROBE = os.path.join(ROOT, '.workbuddy', 'tools',
                     'probe_r5825_yaku_context.py')

MUTS = [
    ('M1 门清自摸不再算有役',
     "        if win_type == 'tsumo' and not is_open:\n            return True",
     "        if win_type == 'tsumo' and not is_open:\n            return False"),
    ('M2 已立直也照旧标无役',
     "        if is_riichi:\n            return wts, list(wts), []",
     "        if False and is_riichi:\n            return wts, list(wts), []"),
    ('M3 门清罚分退回 6.0',
     "ZSMJ_NOYAKU_RON_GUARD', '2.0'",
     "ZSMJ_NOYAKU_RON_GUARD', '6.0'"),
    ('M4 副露侧被一起放宽',
     '10.0 if is_open_hand',
     '2.0 if is_open_hand'),
]


def run_probe():
    env = dict(os.environ)
    env['ZSMJ_NO_LOCK'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    env.pop('ZSMJ_NOYAKU_RON_GUARD', None)
    p = subprocess.run([PY, PROBE], capture_output=True, env=env,
                       cwd=ROOT, timeout=600)
    return p.returncode, (p.stdout or b'').decode('utf-8', 'replace')


def main():
    src0 = io.open(SRC, encoding='utf-8').read()
    rc, out = run_probe()
    print('[基线] rc=%d  %s' % (rc, out.strip().splitlines()[-1]))
    if rc != 0:
        print('!! 基线不绿')
        return 1
    survived = []
    try:
        for name, old, new in MUTS:
            n = src0.count(old)
            if n != 1:
                print('!! %s 锚点命中 %d 次' % (name, n))
                survived.append(name + '(锚点失效)')
                continue
            io.open(SRC, 'w', encoding='utf-8').write(src0.replace(old, new, 1))
            rc2, out2 = run_probe()
            killed = rc2 != 0
            fails = [l.strip() for l in out2.splitlines() if 'FAIL]' in l][:2]
            print('[%s] %s  %s' % ('KILLED' if killed else 'SURVIVED', name,
                                   ' / '.join(fails)))
            if not killed:
                survived.append(name)
    finally:
        io.open(SRC, 'w', encoding='utf-8').write(src0)
    rc3, _ = run_probe()
    same = io.open(SRC, encoding='utf-8').read() == src0
    print('[还原] 字节一致=%s  探针 rc=%d' % (same, rc3))
    if survived or rc3 != 0 or not same:
        print('!! 存活：%s' % survived)
        return 1
    print('全部 %d 个变异被杀死' % len(MUTS))
    return 0


if __name__ == '__main__':
    sys.exit(main())
