# -*- coding: utf-8 -*-
"""r57.61 变异测试：`_tanyao_plan_term` / `_yaochu_drop_cheapness`。

纪律（踩过十一次，逐条照做）
----------------------------
  ① 变异体落**项目根**（否则 import 失败 = ModuleNotFoundError = 假杀）
  ② 「被杀」必须是 **exit!=0 + 输出里没有 Traceback + 有 FAIL 行**
     —— 异常也是 exit!=0，但那说明变异体自己崩了，不是断言抓到
  ③ 每个 old 串必须**恰好出现一次**，否则变异打在别处
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
PY = sys.executable
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(HERE, 'probe_r5761_tanyao_plan.py')

MUTANTS = [
    # ---- 守卫 ----
    ('M01 去掉 is_open_hand 守卫（副露手也吃这一层）',
     "        if not on:\n            return 0.0\n        if is_open_hand:\n            return 0.0",
     "        if not on:\n            return 0.0\n        if False:\n            return 0.0"),

    ('M02 无视总开关（关不掉）',
     "        if not on:\n            return 0.0",
     "        if False:\n            return 0.0"),

    ('M03 档位表加 5/6 档（幺九>=5 张也硬做）',
     "_base = {1: 9.0, 2: 7.0, 3: 5.5, 4: 4.0}.get(_n_yao)",
     "_base = {1: 9.0, 2: 7.0, 3: 5.5, 4: 4.0, 5: 2.0, 6: 1.0}.get(_n_yao)"),

    ('M04 役牌对子豁免失效（有白白也硬做断幺九）',
     "if _t.suit == 'honor' and _c >= 2 and _t.value in yakuhai_vals:",
     "if _t.suit == 'honor' and _c >= 2 and False:"),

    ('M05 七对子豁免失效',
     "        if sum(1 for c in tile_counts.values() if c >= 2) >= 5:\n"
     "            return 0.0                                    # 七对子",
     "        if False:\n"
     "            return 0.0                                    # 七对子"),

    ('M06 混一色豁免失效',
     "        if _suit_cnt and max(_suit_cnt.values()) >= 9:",
     "        if _suit_cnt and max(_suit_cnt.values()) >= 99:"),

    ('M07 暗杠幺九守卫失效（杠了也硬做）',
     "                if callable(_isy) and _isy():",
     "                if False and callable(_isy) and _isy():"),

    ('M08 候选非幺九也奖励（打中张也加分）',
     "        if not tile.is_yaochu():\n            return 0.0\n        _base = ",
     "        if False:\n            return 0.0\n        _base = "),

    # ---- 代价系数 ----
    ('M09 完整顺子 0.12 → 1.00（拆 123 去凑断幺九）',
     "                return 0.12",
     "                return 1.0"),

    ('M10 幺九刻子 0.0 → 0.45（拆暗刻）',
     "        if _c >= 3:\n            return 0.0\n        _v, _s = tile.value, tile.suit",
     "        if _c >= 3:\n            return 0.45\n        _v, _s = tile.value, tile.suit"),

    ('M11 数牌对子 0.45 → 1.00（拆对子）',
     "        if _c == 2:\n            return 0.45",
     "        if _c == 2:\n            return 1.0"),

    ('M12 边张/坎张 0.70 → 1.00（拆搭子）',
     "                return 0.70",
     "                return 1.0"),

    # ---- 强度与接线 ----
    ('M13 幺九张数档位全平（最后一击不再最重）',
     "_base = {1: 9.0, 2: 7.0, 3: 5.5, 4: 4.0}.get(_n_yao)",
     "_base = {1: 9.0, 2: 9.0, 3: 9.0, 4: 9.0}.get(_n_yao)"),

    ('M14 符号反了（奖励打幺九变成惩罚）',
     "        return -_base * _ch",
     "        return _base * _ch"),

    ('M15 phi 字典里没有这个键（算了但没用上）',
     "                'tanyao_plan': tanyao_plan_term,                 # 【r57.61】构造期断幺九承诺",
     "                'tanyao_plan_x': tanyao_plan_term,               # 【r57.61】构造期断幺九承诺"),
]


def main():
    with open(SRC, 'r', encoding='utf-8') as f:
        base_src = f.read()

    print('=' * 78)
    print('r57.61 变异测试 —— %d 个变异体' % len(MUTANTS))
    print('=' * 78)

    killed, survived, broken = [], [], []
    for name, old, new in MUTANTS:
        _n = base_src.count(old)
        if _n != 1:
            print('  [SKIP] %s —— old 串出现 %d 次（必须恰好 1 次）' % (name, _n))
            broken.append(name + ' (old 串不唯一)')
            continue

        mut_path = os.path.join(ROOT, '_mut_r5761_tmp.py')
        with open(mut_path, 'w', encoding='utf-8') as f:
            f.write(base_src.replace(old, new))

        try:
            r = subprocess.run(
                [PY, PROBE, '_mut_r5761_tmp.py'],
                cwd=ROOT, capture_output=True, text=True,
                encoding='utf-8', errors='replace', timeout=600,
                env=dict(os.environ, PYTHONIOENCODING='utf-8'))
            out = (r.stdout or '') + (r.stderr or '')
            rc = r.returncode
        except subprocess.TimeoutExpired:
            killed.append(name + ' (超时)')
            print('  [KILL] %s —— 超时（也算被杀，但需人工确认）' % name)
            continue
        finally:
            try:
                os.remove(mut_path)
            except OSError:
                pass

        has_tb = 'Traceback' in out
        fails = re.findall(r'^\s*FAIL\s+(\S+)', out, re.M)
        if has_tb:
            broken.append(name + ' (Traceback — 变异体自己崩了，不算真杀)')
            print('  FAIL %s —— 出现 Traceback，判定无效' % name)
            for ln in out.splitlines():
                if 'Error' in ln or 'error' in ln:
                    print('         %s' % ln.strip()[:110])
                    break
        elif rc != 0 and fails:
            killed.append(name)
            print('  PASS %s —— 被 %d 条断言抓住（%s）'
                  % (name, len(fails), ', '.join(fails[:4])))
        elif rc != 0 and not fails:
            broken.append(name + ' (exit!=0 但无 FAIL 行)')
            print('  FAIL %s —— exit=%d 但没有 FAIL 行' % (name, rc))
        else:
            survived.append(name)
            print('  FAIL %s —— ★没杀掉，探针有洞★' % name)

    print('\n' + '=' * 78)
    print('KILL %d / ALIVE %d / BAD %d   (共 %d)'
          % (len(killed), len(survived), len(broken), len(MUTANTS)))
    if survived:
        print('\n存活（必须补断言）：')
        for s in survived:
            print('  · %s' % s)
    if broken:
        print('\n无效（需人工看）：')
        for b in broken:
            print('  · %s' % b)
    print('=' * 78)

    if survived or broken:
        sys.exit(1)


if __name__ == '__main__':
    main()
