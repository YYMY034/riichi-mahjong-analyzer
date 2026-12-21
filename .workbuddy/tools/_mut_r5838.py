# -*- coding: utf-8 -*-
"""r58.38 变异器

  M1 起手档恒 None（等于没做）            → A1/E1 必红
  M2 SPRINT 边界 3→0（永不进 sprint）     → A2/C1 必红
  M3 CHASE 边界 5→4                       → A4/E7 必红
  M4 abandon 门槛 8→0（随便就搏）         → D1 必红
  M5 搅局去掉"巡目"限制                   → E2/E5 必红
  M6 搅局去掉"有立直"限制                 → E3/E7 必红
  M7 搅局去掉"向听>=2"限制                → E4 必红
  M8 搅局去掉"必须提速"限制               → E5/E6 必红
  M9 搅局分支不 return（会继续走 ❌）      → E1/E2 必红
  M10 放行文案删掉"放弃和牌"              → E3 必红
  M11 abandon 也允许搅局                  → E7 必红

用法：python -X utf8 .workbuddy/tools/_mut_r5838.py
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
          ('probe_r5838_start_tier.py', 'probe_r5838_e2e.py')]

MUTS = [
    # 【r58.7x 锚点修正】产品 START_TIER_ON 已由 env 版改为写死 False（政策位），
    # 旧 M1 锚点失配。换成“三档判断整体短路成恒 sprint”——A4/A5/A6 必红。
    ('M1 三档判断短路恒 sprint',
     "            if s0 <= int(START_TIER_SPRINT_MAX):\n                return 'sprint'\n            if s0 <= int(START_TIER_CHASE_MAX):\n                return 'chase'\n            return 'abandon'",
     "            return 'sprint'"),
    ('M2 SPRINT 边界 0',
     "    os.environ.get('ZSMJ_START_TIER_SPRINT_MAX', '3'))",
     "    os.environ.get('ZSMJ_START_TIER_SPRINT_MAX', '0'))"),
    ('M3 CHASE 边界 4',
     "    os.environ.get('ZSMJ_START_TIER_CHASE_MAX', '5'))",
     "    os.environ.get('ZSMJ_START_TIER_CHASE_MAX', '4'))"),
    ('M4 abandon 门槛 0',
     "            if potential < 8.0:", "            if potential < 0.0:"),
    ('M5 去掉巡目限制',
     "            if _t < int(CHAOS_MIN_TURN):\n                return False",
     "            if False:\n                return False"),
    ('M6 去掉立直限制',
     "            if _r:\n                return False",
     "            if False:\n                return False"),
    ('M7 去掉向听>=2 限制',
     "            if int(shanten_now) < int(CHAOS_MIN_SHANTEN):\n                return False",
     "            if False:\n                return False"),
    ('M8 去掉必须提速限制',
     "            if int(shanten_after) >= int(shanten_now):\n                return False",
     "            if False:\n                return False"),
    ('M9 放行不 return',
     "                    \"打安全牌。目标是拖到流局，不是胡牌。\")\n                return tips",
     "                    \"打安全牌。目标是拖到流局，不是胡牌。\")"),
    ('M10 删掉"放弃和牌"',
     "\"⚠️ 但要清楚：**这手放弃和牌** —— 无役副露荣和、自摸\"",
     "\"⚠️ 但要清楚：**这手还行** —— 无役副露荣和、自摸\""),
    ('M11 abandon 也允许搅局',
     "            if tier not in ('sprint', 'chase'):",
     "            if tier not in ('sprint', 'chase', 'abandon'):"),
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
                      % (name, len(reds), reds[0][:50]))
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
