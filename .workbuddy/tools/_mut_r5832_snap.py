# -*- coding: utf-8 -*-
"""r58.34 SNAP 埋点变异器 —— 证明探针有牙齿

每个变异体把埋点的**一个字段**改成写死值或错值，探针必须变红；
全杀不掉说明那条断言只是在读字符串。

  M1 can_rec 写死 True            → C4（13张应 False）必红
  M2 fold 写死 False              → C2 必红
  M3 副露组数写死 0                → B4 必红
  M4 eff 写死 14                  → C5（13张应 13）必红
  M5 Top1 片段写死 —              → F2 必红
  M6 分差写死 0.0                 → F5 必红
  M7 手牌串打空                    → A2 必红
  M8 SNAP tag 改成 AUTO            → G5 必红（实盘按 tag 过滤）
  M9 埋点污染 results（插排序）     → G2 必红
  M10 只删"待摸牌"出口的 _snap      → A1 仍绿但出口覆盖缺一条（G6 守）

用法：python -X utf8 .workbuddy/tools/_mut_r5832_snap.py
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

PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5832_snap.py')
PY = sys.executable

MUTS = [
    ('M1 can_rec 写死 True',
     "bool(can_recommend), len(hand), _mn,",
     "True, len(hand), _mn,"),
    ('M2 fold 写死 False',
     "bool(fold_mode), _thr,",
     "False, _thr,"),
    ('M3 副露组数写死 0',
     "len(melds), '否' if is_open_hand else '是',",
     "0, '否' if is_open_hand else '是',"),
    ('M4 eff 写死 14',
     "len(riichi_now or ()), _eff_tiles,",
     "len(riichi_now or ()), 14,"),
    ('M5 Top1 写死 —',
     "                    if top_recommend:\n                        _r0 = top_recommend[0]",
     "                    if False:\n                        _r0 = top_recommend[0]"),
    ('M6 分差写死 0.0',
     "_gap = '—'\n                    if len(results) >= 2:",
     "_gap = '0.0'\n                    if False:"),
    ('M7 手牌串打空',
     "_h = ' '.join(str(t) for t in hand)",
     "_h = ''"),
    ('M8 SNAP tag 改成 AUTO（日志契约断）',
     "                        tag='SNAP')",
     "                        tag='AUTO')"),
    ('M9 埋点污染 results',
     "            def _snap(why):\n                try:",
     "            def _snap(why):\n                results[:] = sorted(results, key=lambda r: 0)\n                try:"),
    ('M10 删掉待摸牌出口的 _snap',
     "                _snap('待摸牌/无推荐')\n",
     ""),
]


def run_probe():
    p = subprocess.run([PY, '-X', 'utf8', PROBE], cwd=ROOT,
                       capture_output=True, text=True, encoding='utf-8',
                       errors='replace', timeout=900)
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def main():
    orig = io.open(SRC, encoding='utf-8').read()
    print('基线探针…')
    rc0, out0 = run_probe()
    print('  基线 rc=%d  %s' % (rc0, [l.strip() for l in out0.splitlines()
                                      if '失败项' in l][:1]))
    killed, survived = [], []
    try:
        for name, old, new in MUTS:
            if old not in orig:
                print('  [SKIP] %s —— 锚点未命中' % name)
                survived.append(name)
                continue
            io.open(SRC, 'w', encoding='utf-8').write(orig.replace(old, new, 1))
            rc, out = run_probe()
            reds = [l.strip() for l in out.splitlines() if '[FAIL]' in l]
            if rc != 0 and reds:
                print('  [KILLED] %s → 红 %d 项：%s'
                      % (name, len(reds), reds[0][:56]))
                killed.append(name)
            else:
                print('  [SURVIVED] %s' % name)
                survived.append(name)
    finally:
        io.open(SRC, 'w', encoding='utf-8').write(orig)
    print('-' * 68)
    print('KILLED %d / %d' % (len(killed), len(MUTS)))
    if survived:
        print('存活：' + ' / '.join(survived))
    sys.exit(0 if not survived else 1)


if __name__ == '__main__':
    main()
