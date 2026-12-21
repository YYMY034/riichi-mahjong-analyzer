# -*- coding: utf-8 -*-
"""r58.35 变异器 —— 证明探针有牙齿

  M1 CAP 改成 99（不封顶）        → A4 必红（每种 3 张应仍为 1.0）
  M2 自家河也算进去                → B1 必红
  M3 cover 分母用 1 而不是 CAP*种类 → A2/A3 必红
  M4 rbon 恒 1.0（等于没加权）      → E5 必红
  M5 加成上限改 0.0                → F1 必红
  M6 加成上限改 0.9（过强）         → C1 必红
  M7 只取待牌第 1 种               → A2 必红（2 种只算 1 种）
  M8 加成不进 _wait_adj            → D2 必红
  M9 默认关闭                      → C3 必红
  M10 加成不进排序键               → D3 必红

用法：python -X utf8 .workbuddy/tools/_mut_r5835.py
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
          ('probe_r5835_wait_river.py', 'probe_r5835_e2e.py')]

MUTS = [
    ('M1 CAP 不封顶',
     "    WAIT_RIVER_BONUS_CAP = 2", "    WAIT_RIVER_BONUS_CAP = 99"),
    ('M2 自家河也算',
     "                if _p == my_pos:\n                    continue\n                for _d in (_ds or []):",
     "                for _d in (_ds or []):"),
    ('M3 分母用 1',
     "            return _tot / float(_cap * len(_kinds))",
     "            return _tot / 1.0"),
    ('M4 rbon 恒 1.0',
     "                        _rbon = 1.0 + float(self.WAIT_RIVER_BONUS_MAX) * _cover",
     "                        _rbon = 1.0"),
    ('M5 上限 0.0',
     "    WAIT_RIVER_BONUS_MAX = 0.18", "    WAIT_RIVER_BONUS_MAX = 0.0"),
    ('M6 上限 0.9（过强）',
     "    WAIT_RIVER_BONUS_MAX = 0.18", "    WAIT_RIVER_BONUS_MAX = 0.9"),
    ('M7 只取第 1 种待牌',
     "            _tot = sum(min(_rc.get(_k, 0), _cap) for _k in _kinds)",
     "            _tot = min(_rc.get(sorted(_kinds)[0], 0), _cap)"),
    ('M8 加成不进 _wait_adj',
     "                        _adj = _adj * _rbon", "                        pass"),
    ('M9 默认关闭',
     "    WAIT_RIVER_BONUS_ON = os.environ.get('ZSMJ_WAIT_RIVER_BONUS', '1') != '0'",
     "    WAIT_RIVER_BONUS_ON = os.environ.get('ZSMJ_WAIT_RIVER_BONUS', '0') != '0'"),
    ('M10 不进排序键',
     "_rows.append((_i, _r, _rate, len(_w), _adj, _ycls))",
     "_rows.append((_i, _r, _rate, len(_w), _rate, _ycls))"),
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
    print('-' * 68)
    print('KILLED %d / %d' % (len(killed), len(MUTS)))
    if survived:
        print('存活：' + ' / '.join(survived))
    sys.exit(0 if not survived else 1)


if __name__ == '__main__':
    main()
