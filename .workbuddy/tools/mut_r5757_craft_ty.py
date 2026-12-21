# -*- coding: utf-8 -*-
"""r57.57 变异测试：验证 `probe_r5757_craft_ty.py` / `probe_r5757_structure.py`
真的能抓住回归（★"没做变异测试的断言等于没写"★）。

变异体一律生成在**项目根**（主程序靠同目录 `mahjong_analyzer_complete`
解析；生成到 .workbuddy/tmp/ 会 ModuleNotFoundError，探针 exit=1 但零断言
执行 = 假"被杀"）。

闸门（三条件同时满足才算"被杀"）：
  ① 探针 exit != 0
  ② 输出里**没有 Traceback**（防止"崩了"冒充"断言红了"）
  ③ 输出里出现 `FAIL` 且**至少一条 EXPECT 里的期望断言名**出现在 FAIL 行

用法：python mut_r5757_craft_ty.py
"""
import os
import re
import shutil
import subprocess
import sys

WORKDIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SRC = os.path.join(WORKDIR, '日麻记牌器增强版.py')
PROBE = os.path.join(WORKDIR, '.workbuddy', 'tools', 'probe_r5757_craft_ty.py')
PROBE_STRUCT = os.path.join(WORKDIR, '.workbuddy', 'tools',
                            'probe_r5757_structure.py')
PY = sys.executable

# (变异名, 探针, 原文, 替换文, 期望出现在 FAIL 行的断言片段)
MUTANTS = [
    ('M1_ty_unconditional',
     PROBE,
     "                    if self.RIICHI_CRAFT_TY:\n"
     "                        _kinds.append('ty')",
     "                    _kinds.append('ty')",
     ['A4', 'G1', 'G2', 'G3']),

    ('M2_default_on',
     PROBE,
     "RIICHI_CRAFT_TY = os.environ.get('ZSMJ_RIICHI_CRAFT_TY', '0') != '0'",
     "RIICHI_CRAFT_TY = os.environ.get('ZSMJ_RIICHI_CRAFT_TY', '1') != '0'",
     ['A5', 'A4', 'G1', 'G2']),

    ('M3_always_true',
     PROBE,
     "                    if self.RIICHI_CRAFT_TY:",
     "                    if True:",
     ['A4', 'G1', 'G2']),

    ('M4_attr_renamed',
     PROBE_STRUCT,
     "    RIICHI_CRAFT_TY = os.environ.get('ZSMJ_RIICHI_CRAFT_TY', '0') != '0'",
     "    RIICHI_CRAFT_TY_XXX = 0",
     ['② RIICHI_CRAFT_TY 是类体直接子节点']),

    ('M5_return_truncated',
     PROBE_STRUCT,
     "            return {'kinds': _kinds, 'yaochu': _yao,\n"
     "                    'ykuhai': _ykuhai, 'min_tiles': _min}",
     "            return {'kinds': _kinds, 'yaochu': _yao,\n"
     "                    'ykuhai': _ykuhai}",
     ['③ craft 函数体仍含 min_tiles']),
]


def run(cmd):
    p = subprocess.run(cmd, cwd=WORKDIR, capture_output=True, text=True,
                       encoding='utf-8', errors='replace',
                       env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def main():
    if not os.path.exists(SRC):
        print('主程序不存在:', SRC)
        return 1

    killed = 0
    survived = []

    # 基线：原程序必须全绿，否则变异结论无意义
    rc, out = run([PY, PROBE])
    print('基线 probe_craft_ty  rc=%d  %s' %
          (rc, [l for l in out.split('\n') if '汇总' in l][:1]))
    if rc != 0:
        print('★基线不是全绿 ⇒ 变异测试无意义，先修基线★')
        print(out[-2000:])
        return 1

    for name, probe, old, new, expect in MUTANTS:
        mpath = os.path.join(WORKDIR, 'mut_r5757_%s.py' % name)
        shutil.copyfile(SRC, mpath)
        with open(mpath, 'r', encoding='utf-8') as fh:
            txt = fh.read()
        if old not in txt:
            print('  SKIP %-26s 原文未命中（锚点漂移）' % name)
            survived.append(name + ' (anchor miss)')
            continue
        with open(mpath, 'w', encoding='utf-8') as fh:
            fh.write(txt.replace(old, new, 1))

        rc, out = run([PY, probe, mpath])

        has_tb = 'Traceback (most recent call last)' in out
        fail_lines = [l for l in out.split('\n') if 'FAIL' in l]
        hit = [e for e in expect
               if any(e in l for l in fail_lines)]
        ok_kill = (rc != 0) and (not has_tb) and bool(hit)

        print('  %-4s %-26s rc=%d  无Traceback=%s  命中=%r'
              % ('KILL' if ok_kill else 'SURV',
                 name, rc, not has_tb, hit))
        if ok_kill:
            killed += 1
        else:
            survived.append(name)
            if has_tb:
                print('       ↑ 有 Traceback ⇒ 不算被杀（崩 ≠ 断言红）')
                for l in out.split('\n'):
                    if 'Error' in l or 'Traceback' in l:
                        print('       ', l[:160])
                        break
            else:
                print('       期望 FAIL 片段: %r' % (expect,))
                for l in fail_lines[:6]:
                    print('       实得:', l[:150])
        try:
            os.remove(mpath)
        except Exception:
            pass

    print('\n=== 变异汇总: %d 杀 / %d 存 ===' % (killed, len(survived)))
    if survived:
        print('存活：', survived)
    else:
        print('ALL MUTANTS KILLED')
    return 0 if not survived else 1


if __name__ == '__main__':
    sys.exit(main())
