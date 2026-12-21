# -*- coding: utf-8 -*-
"""r58.37 变异器

  M1 关掉禁推（恒 False，不动分数）      → E6 必红
  M2 惩罚分 0（罚了等于没罚）            → E8 必红（Top1 仍是危险牌）
  M3 惩罚分 1（太小，赢不过向听 50 分）  → E8 必红
  M4 家数门槛 1（1 家也禁推）            → E4/C2 必红（误伤）
  M5 危险门槛 99（永不触发）             → E6 必红
  M6 去掉"只罚不退向听"过滤              → 会连退向听候选一起罚 ⇒ E8 仍绿但语义错，
                                          由 E8 之外的结构断言兜（见 H）
  M7 护栏跨线守门换成 False              → E9 或 E8 必红
  M8 惩罚分 200（过强）                  → 由 A/H 常数断言兜
  M9 禁推块挪到守门之后（回到死代码）    → E6 必红（本次真实踩的坑）

用法：python -X utf8 .workbuddy/tools/_mut_r5837.py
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

PY = sys.executable
PROBES = [os.path.join(ROOT, '.workbuddy', 'tools', n) for n in
          ('probe_r5837_riichi_stack.py', 'probe_r5837_e2e.py')]

MUTS = [
    ('M1 恒不触发',
     "        if (RIICHI_STACK_GUARD and _rs_n >= int(RIICHI_STACK_MIN)",
     "        if False and (RIICHI_STACK_GUARD and _rs_n >= int(RIICHI_STACK_MIN)"),
    ('M2 惩罚 0',
     "    os.environ.get('ZSMJ_RIICHI_STACK_PENALTY', '60'))",
     "    os.environ.get('ZSMJ_RIICHI_STACK_PENALTY', '0'))"),
    ('M3 惩罚 1（赢不过向听 50）',
     "    os.environ.get('ZSMJ_RIICHI_STACK_PENALTY', '60'))",
     "    os.environ.get('ZSMJ_RIICHI_STACK_PENALTY', '1'))"),
    ('M4 家数门槛 1（误伤单家）',
     "RIICHI_STACK_MIN = int(os.environ.get('ZSMJ_RIICHI_STACK_MIN', '2'))",
     "RIICHI_STACK_MIN = 1"),
    ('M5 危险门槛 99',
     "RIICHI_STACK_DANGER = int(os.environ.get('ZSMJ_RIICHI_STACK_DANGER', '8'))",
     "RIICHI_STACK_DANGER = 99"),
    ('M7 护栏跨线守门关掉',
     "                                        and _d_old < int(RIICHI_STACK_DANGER)):",
     "                                        and False):"),
]


def run_all():
    rc_all = 0
    reds = []
    for p in PROBES:
        pr = subprocess.run([PY, '-X', 'utf8', p], cwd=ROOT,
                            capture_output=True, text=True, encoding='utf-8',
                            errors='replace', timeout=900)
        out = (pr.stdout or '') + (pr.stderr or '')
        reds += [l.strip() for l in out.splitlines() if '[FAIL]' in l]
        if pr.returncode != 0:
            rc_all = 1
    return rc_all, reds


def main():
    orig = io.open(SRC, encoding='utf-8').read()
    print('基线…')
    rc0, r0 = run_all()
    print('  基线 rc=%d 红=%d' % (rc0, len(r0)))
    killed, survived = [], []
    try:
        for name, old, new in MUTS:
            if old not in orig:
                print('  [SKIP] %s —— 锚点未命中' % name)
                survived.append(name)
                continue
            io.open(SRC, 'w', encoding='utf-8').write(orig.replace(old, new, 1))
            rc, reds = run_all()
            if rc != 0 and reds:
                print('  [KILLED] %s → 红 %d 项：%s'
                      % (name, len(reds), reds[0][:52]))
                killed.append(name)
            else:
                print('  [SURVIVED] %s' % name)
                survived.append(name)
    finally:
        io.open(SRC, 'w', encoding='utf-8').write(orig)
    print('-' * 66)
    print('KILLED %d / %d' % (len(killed), len(MUTS)))
    if survived:
        print('存活：' + ' / '.join(survived))
    sys.exit(0 if not survived else 1)


if __name__ == '__main__':
    main()
