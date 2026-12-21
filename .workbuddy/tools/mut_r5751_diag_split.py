# -*- coding: utf-8 -*-
"""r57.51 变异测试：证明 probe_r5751_diag_split 的断言真有杀伤力

三个变异体（都落**项目根**，主程序 `from ... import` 靠同目录解析）：
  M1  还原成「永远写 auto_debug」⇒ 期望 T1/T2 FAIL
  M2  把 `set_main_entered(True)` 挪到 `[START]` 那行 auto_diag 之后
      ⇒ 期望 T6c FAIL（main 自己的 START 会写进 tool_debug，
        `audit_log_pids.py` 会把实盘窗口误判成工装进程）
  M3  去掉保役豁免的两条分支（退回单条自相矛盾的文案）⇒ 期望 T7a/T7b FAIL

闸门：退出码=1 且**没有 Traceback**（有 Traceback 说明变异体没跑起来，
零断言执行 = 假「被杀」），并且期望的断言名出现在 FAIL 列表里。
用法：python mut_r5751_diag_split.py [--keep]
"""
import os
import re
import shutil
import subprocess
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PY = r'C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe'
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5751_diag_split.py')

MUT = os.path.join(ROOT, '日麻记牌器增强版_mut_r5751.py')


def run_probe(path):
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    env['ZSMJ_NO_LOCK'] = '1'
    env.pop('ZSMJ_DIAG_FORCE', None)
    p = subprocess.run([PY, PROBE, path], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', env=env, cwd=ROOT)
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def case(name, mutate, expect_fail):
    src = open(SRC, encoding='utf-8').read()
    new = mutate(src)
    assert new != src, '%s 没改动任何内容（变异无效）' % name
    open(MUT, 'w', encoding='utf-8').write(new)
    rc, out = run_probe(MUT)
    has_tb = 'Traceback (most recent call last)' in out
    failed = re.findall(r'^FAIL (\S+)', out, re.M)
    hit = all(any(f.startswith(e) for f in failed) for e in expect_fail)
    ok = (rc != 0) and (not has_tb) and hit
    print('%-4s %-34s rc=%d TB=%s FAIL=%s'
          % ('OK' if ok else 'BAD', name, rc, has_tb, failed or '-'))
    if not ok:
        print('     ↑ 期望 FAIL 含 %s；输出尾部：\n%s'
              % (expect_fail, '\n'.join(out.strip().split('\n')[-8:])))
    return ok


def m1(src):
    """永远写 auto_debug（去掉 _MAIN_ENTERED 闸门）"""
    return src.replace(
        "    _kind = 'auto_debug' if (_MAIN_ENTERED or _force) else 'tool_debug'",
        "    _kind = 'auto_debug'", 1)


def m2(src):
    """set_main_entered 挪到 `[START]` 那行 auto_diag **之后**"""
    s = src.replace("    set_main_entered(True)\n", "", 1)
    anchor = "    app = CompleteMahjongRecordEnhancedGUI()\n"
    assert anchor in s
    return s.replace(anchor, "    set_main_entered(True)\n" + anchor, 1)


def m3(src):
    """退回单条自相矛盾文案：清掉「真超线」判据 + 清掉「空操作」分支措辞

    ★别用正则跨大段匹配★：上一版拿 `_yk_d = max` 开头的 re.S 正则去匹配，
    贪婪吞掉了 module-level `def main()`，变异体直接 NameError ⇒
    探针零断言执行，闸门会把它当「假的被杀」。改成两处精确 replace。
    """
    s = src.replace('if _thr and _yk_d >= _thr:', 'if _thr:', 1)
    s = s.replace('本手为空操作', '空操作', 1)
    return s


def main():
    keep = '--keep' in sys.argv
    print('基线（原源码）：')
    rc0, out0 = run_probe(SRC)
    print('  rc=%d  %s' % (rc0, [l for l in out0.split('\n')
                                if l.startswith('汇总')]))
    if rc0 != 0:
        print('  ✗ 基线本身不通过，先修探针'); return 1

    print('\n变异体：')
    res = [
        case('M1 去掉_MAIN_ENTERED闸门', m1, ['T1', 'T2']),
        case('M2 set_main_entered挪到START后', m2, ['T6c']),
        case('M3 去掉保役豁免两分支', m3, ['T7a', 'T7b']),
    ]
    if not keep and os.path.exists(MUT):
        os.remove(MUT)
    print('\n结论：%d/%d 变异体被杀死' % (sum(res), len(res)))
    return 0 if all(res) else 1


if __name__ == '__main__':
    sys.exit(main())
