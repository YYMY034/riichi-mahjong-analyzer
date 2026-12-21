# -*- coding: utf-8 -*-
"""【r57.77 变异测试】证明两处新改动对观测"有牙齿"：
M1: UKEIRE_NOYAKU_W_OPEN 0.1→1.0 ⇒ 开手无役折价关闭，
    [B1] 断幺案退回"丢宝牌打5s"（探针 [B1] FAIL）；
M2: DEFENSE_BIG_HAN_POT 6.5→None ⇒ 大番豁免关闭，
    [A3] 大番手+立直 退回 folding=True（探针 [A3] FAIL）。
每个变异：改文件 → 跑探针 → 还原 → 校验。
"""
import sys, os, io, subprocess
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

def run_probe():
    r = subprocess.run([PY, os.path.join(HERE, '_probe_r5777.py')],
                       capture_output=True, timeout=300, env=ENV, cwd=ROOT)
    return r.returncode, (r.stdout or b'').decode('utf-8', 'replace')

orig = open(SRC, 'r', encoding='utf-8').read()
import os
open(BAK, 'w', encoding='utf-8').write(orig)
fails = []
try:
    # ---- M1: 折价关闭 ----
    mut = orig.replace('UKEIRE_NOYAKU_W_OPEN = 0.1',
                       'UKEIRE_NOYAKU_W_OPEN = 1.0')
    assert mut != orig, 'M1 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe()
    bad = ('[B1] *** FAIL' in out)
    print('[M1] W_OPEN→1.0: [B1] 抓到退行 ?', bad, '（期望 True）')
    if not bad:
        fails.append('M1')
    # ---- M2: 大番豁免关闭 ----
    mut = orig.replace('DEFENSE_BIG_HAN_POT = 6.5',
                       'DEFENSE_BIG_HAN_POT = None')
    assert mut != orig, 'M2 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe()
    bad = ('[A3] *** FAIL' in out)
    print('[M2] BIG_HAN_POT→None: [A3] 抓到退行 ?', bad, '（期望 True）')
    if not bad:
        fails.append('M2')
finally:
    open(SRC, 'w', encoding='utf-8').write(orig)
    if open(SRC, 'r', encoding='utf-8').read() != orig:
        print('*** 还原失败 ***'); fails.append('RESTORE')
    else:
        try:
            os.remove(BAK)
        except OSError:
            pass

print('MUT_RESULT:', 'ALL_KILLED' if not fails else 'SURVIVED=%s' % fails)
sys.exit(0 if not fails else 1)
