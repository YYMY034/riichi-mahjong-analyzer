# -*- coding: utf-8 -*-
"""【r57.83 变异测试】证明分级防守的三处改动对观测"有牙齿"。

M1: FOLD_WARN_TP 70→999 ⇒ 预警档失效（70~85% 区间不再垫后）
    ⇒ r5752 探针的"收紧到 7"断言翻转 + r5783 探针 T2.3 翻转。
M2: 预警档收紧线 7→8（即预警档无效）⇒ 同上被抓住。
M3: 85% 档收紧 6→7 ⇒ r5752 T1.5 翻转（96% 应为 6）。
M4: 有立直侧残局门槛失效（RFW 判断去掉）⇒ r5783 T3.1/T3.2 翻转
    （中盘有立直+向听2 又变回整手交枪 = 退回 r57.82 旧口径）。
M5: 无立直侧残局门槛失效（向听>=3 无条件弃和）⇒ r5783 T3.11/T3.12 翻转。

每个变异：改文件 → 跑探针 → 还原 → 校验。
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


orig = open(SRC, 'r', encoding='utf-8').read()
import os
open(BAK, 'w', encoding='utf-8').write(orig)
fails = []
back = orig
try:
    # ---- M1: FOLD_WARN_TP 70 → 999（预警档失效）----
    mut = orig.replace('FOLD_WARN_TP = 70', 'FOLD_WARN_TP = 999')
    assert mut != orig, 'M1 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe('_probe_r5783.py')
    bad = ('T2.3 70.0% 预警档' in out and '[FAIL]' in out
           and 'T2.3 70.0% 预警档 ⇒ 收紧到 7（部分防守）' in out
           and out.count('[FAIL]') >= 1)
    print('[M1] 预警档 70→999: r5783 抓到预警档失效 ?', bad, '（期望 True）')
    if not bad:
        fails.append('M1')
    rc2, out2 = run_probe('probe_r5752_highrisk_thr.py')
    bad2 = ('T1.3 听牌率 70.0% 预警档' in out2 and '[FAIL]' in out2)
    print('[M1b] 同变异下 r5752 也抓到 ?', bad2, '（期望 True）')
    if not bad2:
        fails.append('M1b')

    # ---- M2: 预警档收紧线 7 → 8（预警档形同无效）----
    mut = orig.replace('threshold = min(threshold, 7)\n                    if _otp >= 85.0:',
                        'threshold = min(threshold, 8)\n                    if _otp >= 85.0:')
    assert mut != orig, 'M2 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe('_probe_r5783.py')
    bad = ('T2.3 70.0% 预警档' in out and '[FAIL]' in out)
    print('[M2] 预警档收紧 7→8: r5783 抓到 ?', bad, '（期望 True）')
    if not bad:
        fails.append('M2')

    # ---- M3: 85% 档收紧 6 → 7 ----
    mut = orig.replace('if _otp >= 85.0:\n                        threshold = min(threshold, 6)',
                        'if _otp >= 85.0:\n                        threshold = min(threshold, 7)')
    assert mut != orig, 'M3 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe('probe_r5752_highrisk_thr.py')
    bad = ('T1.5 听牌率 85% ⇒ 收紧到 6' in out and '[FAIL]' in out)
    print('[M3] 85% 档收紧 6→7: r5752 抓到 ?', bad, '（期望 True）')
    if not bad:
        fails.append('M3')

    # ---- M4: 有立直侧残局门槛失效（退回"有立直即交枪"）----
    mut = orig.replace(
        'if (_riichi_fold_wall is None\n                        or not _tl_fold\n                        or (0 < _tl_fold <= _riichi_fold_wall)):',
        'if True:')
    assert mut != orig, 'M4 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe('_probe_r5783.py')
    bad = ('T3.1 有立直+向听2+牌山剩30 ⇒ 不交枪（部分防守）' in out
           and '[FAIL]' in out)
    print('[M4] 有立直残局门槛失效: r5783 抓到中盘又交枪 ?', bad,
          '（期望 True）')
    if not bad:
        fails.append('M4')

    # ---- M5: 无立直侧残局门槛失效（向听>=3 无条件弃和）----
    mut = orig.replace(
        '                _no_riichi_fold = (0 < _tl_fold <= _fold_wall)',
        '                _no_riichi_fold = (shanten >= 3 or 0 < _tl_fold <= _fold_wall)')
    assert mut != orig, 'M5 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe('_probe_r5783.py')
    bad = ('T3.11 无立直+98%+向听3+剩41 ⇒ 不交枪（r57.83 放开）' in out
           and '[FAIL]' in out)
    print('[M5] 无立直向听3无条件弃和: r5783 抓到 ?', bad, '（期望 True）')
    if not bad:
        fails.append('M5')

    # ---- M6: 牌山未知时的保守档失效（向听>=3 也不交枪）----
    mut = orig.replace('                _no_riichi_fold = (shanten >= 3)',
                        '                _no_riichi_fold = (shanten >= 99)')
    assert mut != orig, 'M6 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe('_probe_r5783.py')
    bad = ('T3.17 无立直+98%+向听3+牌山未知 ⇒ 保守交枪' in out
           and '[FAIL]' in out)
    print('[M6] 牌山未知保守档失效: r5783 抓到 ?', bad, '（期望 True）')
    if not bad:
        fails.append('M6')
finally:
    restore = shutil.copyfile(BAK, SRC)
    back = open(SRC, 'r', encoding='utf-8').read()
    print('[R] 源码已还原, 与原始一致:', back == orig)
    try:
        os.remove(BAK)
    except OSError:
        pass

print('MUTATION_RESULT:', 'ALL_OK' if (not fails and back == orig)
      else 'FAIL:%s' % fails)
sys.exit(0 if (not fails and back == orig) else 1)
