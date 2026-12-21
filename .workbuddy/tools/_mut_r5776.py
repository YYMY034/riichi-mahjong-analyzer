# -*- coding: utf-8 -*-
"""【r57.76 变异测试 v2】证明三处改动对观测"有牙齿"：
M1: FOLD_NO_RIICHI_WALL_MAX 15→999 ⇒ 中盘向听2 变"弃"（真值表翻转）；
M2: 15→None ⇒ 完全退回旧口径（真值表 None 分支翻转）；
M3: 禁用 thin 闸门（`== 1` 支路短路）⇒ 端到端 [4b] 从 ⚠️谨慎 变 ✅推荐
    （真实 _meld_yaku_tips + _meld_verdict 调用，探针有牙齿）。
【r57.82】锚串 30→15（残局门槛收窄）；M4：恢复"向听1无役全弃"旧分支
⇒ 探针 [5] 静态断言抓到（防口径回退）。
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

def run_probe():
    r = subprocess.run([PY, os.path.join(HERE, '_probe_r5776_fixes.py')],
                       capture_output=True, timeout=300, env=ENV, cwd=ROOT)
    return r.returncode, (r.stdout or b'').decode('utf-8', 'replace')

orig = open(SRC, 'r', encoding='utf-8').read()
import os
open(BAK, 'w', encoding='utf-8').write(orig)
fails = []
back = orig
try:
    # ---- M1: 15 → 999 ----
    mut = orig.replace('FOLD_NO_RIICHI_WALL_MAX = 15',
                       'FOLD_NO_RIICHI_WALL_MAX = 999')
    assert mut != orig, 'M1 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe()
    bad = ('[3] shanten=2 tl=25 FW=999 → folding=True 期望=False' in out
           or '[3] shanten=2 tl=25 FW=999 → folding=True' in out)
    print('[M1] 15→999: 残局门槛失效 ?', bad, '（期望 True）')
    if not bad:
        fails.append('M1')
    # ---- M2: 15 → None ----
    mut = orig.replace('FOLD_NO_RIICHI_WALL_MAX = 15',
                       'FOLD_NO_RIICHI_WALL_MAX = None')
    assert mut != orig, 'M2 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe()
    bad = ('[3] shanten=2 tl=40 FW=None → folding=True' in out)
    print('[M2] 15→None: 全退旧口径 ?', bad, '（期望 True）')
    if not bad:
        fails.append('M2')
    # ---- M3: 禁用 thin 闸门 ----
    mut = orig.replace(
        'if _near_yakuhai_ok and _near_yakuhai_live == 1:',
        'if False and _near_yakuhai_ok and _near_yakuhai_live == 1:')
    assert mut != orig, 'M3 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe()
    bad = ('[4b] *** FAIL ***' in out)
    print('[M3] thin 闸门禁用: 端到端抓到 ?', bad, '（期望 True）')
    if not bad:
        fails.append('M3')
    # ---- M4【r57.82】: 恢复"向听1无役全弃"旧分支 ⇒ [5] 抓到 ----
    mut = orig.replace(
        'if not _def_big_han and shanten >= 2:\n                folding = True',
        'if not _def_big_han and (shanten >= 2\n'
        '                                     or shanten >= 1):\n'
        '                folding = True')
    assert mut != orig, 'M4 变异未命中'
    open(SRC, 'w', encoding='utf-8').write(mut)
    rc, out = run_probe()
    bad = ('[5b] *** FAIL ***' in out)
    print('[M4] 恢复向听1全弃: [5b] 抓到 ?', bad, '（期望 True）')
    if not bad:
        fails.append('M4')
finally:
    restore = shutil.copyfile(BAK, SRC)
    back = open(SRC, 'r', encoding='utf-8').read()
    print('[R] 源码已还原, 与原始一致:', back == orig)
    try:
        os.remove(BAK)
    except OSError:
        pass

print('MUTATION_RESULT:', 'ALL_OK' if (not fails and back == orig) else f'FAIL:{fails}')
sys.exit(0 if (not fails and back == orig) else 1)
