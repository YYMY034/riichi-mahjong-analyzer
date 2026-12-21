# -*- coding: utf-8 -*-
"""r57.60 变异测试：验证 `probe_r5760_yaku_shanten.py` 的断言真的能抓回归。

闸门（三条件同时满足才算"被杀"）：
  ① 探针 exit != 0
  ② 输出无 Traceback（"崩了"不算"断言红"）
  ③ 出现 FAIL 行且含 EXPECT 里的断言片段

变异体落**项目根**（主程序靠同目录 mahjong_analyzer_complete 解析）。
"""
import os
import re
import shutil
import subprocess
import sys

WORKDIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SRC = os.path.join(WORKDIR, '日麻记牌器增强版.py')
PROBE = os.path.join(WORKDIR, '.workbuddy', 'tools',
                     'probe_r5760_yaku_shanten.py')
PY = sys.executable

MUTANTS = [
    ('M1_no_reach_guard',
     "            if reach_before is None or int(reach_before) <= 0:\n"
     "                return None",
     "            if False:\n"
     "                return None",
     ['T2a', 'T2b', 'T3b']),

    ('M2_any_remote_counts',
     "            _bad = [r for r in results if _sc(r) > 0 and _ra(r) == 0]",
     "            _bad = [r for r in results if _sc(r) > 0 and _ra(r) is not None]",
     ['T2c']),

    ('M3_skip_keep_noyaku_check',
     "            if not _bad or not _keep_noyaku:\n"
     "                return None",
     "            if not _bad:\n"
     "                return None",
     ['T2e', 'T2f', 'T2i']),

    ('M4_default_off',
     "YAKU_OVER_SHANTEN = os.environ.get('ZSMJ_YAKU_OVER_SHANTEN', '1') != '0'",
     "YAKU_OVER_SHANTEN = os.environ.get('ZSMJ_YAKU_OVER_SHANTEN', '0') != '0'",
     ['T5a', 'T1a']),

    ('M5_ignore_switch',
     "            if not on:\n                return None",
     "            if False:\n                return None",
     ['T1h']),

    ('M6_wrong_tier_order',
     "            return (_t1, _t2, _t3, len(_bad))",
     "            return (_t2, _t1, _t3, len(_bad))",
     ['T1b', 'T1c', 'T1f']),
]


def run(cmd):
    p = subprocess.run(cmd, cwd=WORKDIR, capture_output=True, text=True,
                       encoding='utf-8', errors='replace',
                       env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def main():
    rc, out = run([PY, PROBE])
    base = [l for l in out.split('\n') if '汇总' in l]
    print('基线 rc=%d  %s' % (rc, base[:1]))
    if rc != 0:
        print('★基线非全绿 ⇒ 变异无意义★')
        print(out[-1500:])
        return 1

    killed, survived = 0, []
    for name, old, new, expect in MUTANTS:
        mp = os.path.join(WORKDIR, 'mut_r5760_%s.py' % name)
        shutil.copyfile(SRC, mp)
        txt = open(mp, 'r', encoding='utf-8').read()
        if old not in txt:
            print('  SKIP %-28s 锚点未命中' % name)
            survived.append(name + ' (anchor miss)')
            continue
        open(mp, 'w', encoding='utf-8').write(txt.replace(old, new, 1))

        rc, out = run([PY, PROBE, mp])
        tb = 'Traceback (most recent call last)' in out
        fails = [l for l in out.split('\n') if 'FAIL' in l]
        hit = [e for e in expect if any(e in l for l in fails)]
        kill = (rc != 0) and (not tb) and bool(hit)
        print('  %-4s %-28s rc=%d 无TB=%s 命中=%r'
              % ('KILL' if kill else 'SURV', name, rc, not tb, hit))
        if kill:
            killed += 1
        else:
            survived.append(name)
            if tb:
                for l in out.split('\n'):
                    if 'Error' in l or 'Traceback' in l:
                        print('       ↑TB:', l[:150])
                        break
            else:
                for l in fails[:5]:
                    print('       实得:', l[:150])
        try:
            os.remove(mp)
        except Exception:
            pass

    print('\n=== 变异汇总: %d 杀 / %d 存 ===' % (killed, len(survived)))
    print('ALL MUTANTS KILLED' if not survived else '存活：%r' % (survived,))
    return 0 if not survived else 1


if __name__ == '__main__':
    sys.exit(main())
