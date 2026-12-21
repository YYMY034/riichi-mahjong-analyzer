# -*- coding: utf-8 -*-
"""r58.18 变异器：故意改坏「退向听兜底」的三处判据，看探针抓不抓得住。

纪律 #30③ / #16：探针全绿只说明"被测函数按现在的写法输出"，不说明
它**真在起作用**。变异器负责回答"如果这一行被写错/写死/关掉，探针会不会红"。

变异（每次只改一处，跑完还原）：
  M1 门槛 2 → 3   （11-03 那手差值正好 2，会因此放行 ⇒ 等于没修）
  M2 门槛 2 → 1   （危险只差 1 也换 ⇒ 会为了 1 档拆听牌）
  M3 `_s2 > _sht + 1` → `_s2 > _sht`  （退回"不许退向听"= r57.96 老口径）
  M4 把 SAFETY_GATE_DROP_TENPAI 的默认值写成恒 False（静默关死）

判法：每个变异后，探针**必须**至少红一条；还原后必须重新全绿。
用法：python _mut_r5818_safety_drop_tenpai.py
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
                     'probe_r5818_safety_drop_tenpai.py')

MUTS = [
    ('M1 门槛 2→3（放行 11-03 那手）',
     'SAFETY_GATE_DROP_GAP = 2',
     'SAFETY_GATE_DROP_GAP = 3'),
    ('M2 门槛 2→1（为 1 档拆听牌）',
     'SAFETY_GATE_DROP_GAP = 2',
     'SAFETY_GATE_DROP_GAP = 1'),
    ('M3 退回"不许退向听"（r57.96 老口径）',
     'if s is None or s > _sh_top + 1:',
     'if s is None or s > _sh_top:'),
    ('M4 默认值被改回「开」（r58.24 关掉它是有实测依据的）',
     "'ZSMJ_SAFETY_GATE_DROP_TENPAI', '0') != '0'",
     "'ZSMJ_SAFETY_GATE_DROP_TENPAI', '1') != '0'"),
    # ---- r58.21 新增：证据门槛 ----
    ('M5 证据门槛失效（退回"只比差值"= 16:52:53 那个 bug）',
     'if not _safe and int(d) > int(SAFETY_GATE_SAFE_MAX):',
     'if False and int(d) > int(SAFETY_GATE_SAFE_MAX):'),
    ('M6 现物不再算证据（只认危险度档）',
     "_safe = bool(genbutsu_of(r.get('tile')))",
     "_safe = False"),
    ('M7 基本安全档放宽到 10（等于取消证据门槛）',
     "SAFETY_GATE_SAFE_MAX = int(os.environ.get('ZSMJ_SAFETY_GATE_SAFE_MAX', '3'))",
     "SAFETY_GATE_SAFE_MAX = int(os.environ.get('ZSMJ_SAFETY_GATE_SAFE_MAX', '10'))"),
    ('M8 证据门槛错误地也套到不退向听上（过度收紧）',
     'if s > _sh_top:',
     'if s >= _sh_top:'),
]


def run_probe():
    env = dict(os.environ)
    env['ZSMJ_NO_LOCK'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    p = subprocess.run([PY, PROBE], capture_output=True, env=env,
                       cwd=ROOT, timeout=600)
    out = (p.stdout or b'').decode('utf-8', 'replace')
    return p.returncode, out


def main():
    src0 = io.open(SRC, encoding='utf-8').read()
    rc, out = run_probe()
    print('[基线] rc=%d  %s' % (rc, out.strip().splitlines()[-1]))
    if rc != 0:
        print('!! 基线就不绿，先修探针再谈变异')
        return 1
    survived = []
    try:
        for name, old, new in MUTS:
            n = src0.count(old)
            if n != 1:
                print('!! %s 锚点命中 %d 次（应为 1）—— 锚点失效，不是"存活"' % (name, n))
                survived.append(name + '(锚点失效)')
                continue
            io.open(SRC, 'w', encoding='utf-8').write(src0.replace(old, new, 1))
            rc2, out2 = run_probe()
            killed = rc2 != 0
            fails = [l.strip() for l in out2.splitlines()
                     if l.strip().startswith('- ') or 'FAIL]' in l][:2]
            print('[%s] %s  %s' % ('KILLED' if killed else 'SURVIVED', name,
                                   ' / '.join(fails)))
            if not killed:
                survived.append(name)
    finally:
        io.open(SRC, 'w', encoding='utf-8').write(src0)
    rc3, _ = run_probe()
    print('[还原] 字节一致=%s  探针 rc=%d'
          % (io.open(SRC, encoding='utf-8').read() == src0, rc3))
    if survived or rc3 != 0:
        print('!! 存活 %d 个：%s' % (len(survived), survived))
        return 1
    print('全部 %d 个变异被杀死' % len(MUTS))
    return 0


if __name__ == '__main__':
    sys.exit(main())
