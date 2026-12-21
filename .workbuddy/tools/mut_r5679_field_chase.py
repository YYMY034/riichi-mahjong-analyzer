"""【r56.79 #82 变异测试】验证 probe_r5679_field_chase.py 的杀伤力

变异体设计：
M1: 中盘小分差条件失效（短路 0 < _gap1 <= 3000）⇒ A1/A2/A3 必 FAIL
M2: 门清专役不降格为 📌 ⇒ A3 必 FAIL
M3: 场况提速放行行被短路 ⇒ A4 必 FAIL
M4: 役判断守门失效（去掉 not after['dead'] 允许死手放行）⇒ C1 必 FAIL
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5679_field_chase.py')

with open(SRC, encoding='utf-8') as f:
    ORIG_SRC = f.read()

MUTANTS = [
    ('M1 中盘小分差追分条件失效',
     'elif _rk >= 2 and 0 < _gap1 <= 3000:',
     'elif False and _rk >= 2 and 0 < _gap1 <= 3000:'),
    ('M2 门清专役未降格',
     't.replace(\'⚠️\', \'📌\') + "（落后追分速度优先，不固守门清）"',
     't'),
    ('M3 场况提速放行行未生成',
     '                    tips.append(\n                        f"✅ 场况提速：落后追分（差1位{_fmt(_gap1)}点），"\n                        f"副露提速优先（确定成立）")',
     '                    pass'),
    ('M4 追分闸门常开污染领先场景',
     '_is_chase_state = (\n                (_rk >= 3 and (_gap1 >= 10000 or _gapL >= 15000))\n                or (_rk >= 2 and 0 < _gap1 <= 3000)\n                or (_end and _rk >= 2 and 0 <= _gap1 <= 3000)\n            )',
     '_is_chase_state = True'),
]

KILLED = 0
TOTAL = len(MUTANTS)

for name, old_s, new_s in MUTANTS:
    if old_s not in ORIG_SRC:
        print(f'[ERROR] 变异目标字符串未在源码中找到: {name}')
        sys.exit(2)
    mut_text = ORIG_SRC.replace(old_s, new_s, 1)
    mut_path = os.path.join(ROOT, '_test_mut_fc.py')
    try:
        with open(mut_path, 'w', encoding='utf-8') as f:
            f.write(mut_text)
        res = subprocess.run([sys.executable, PROBE, mut_path],
                             capture_output=True, text=True)
        if res.returncode != 0 and '[FAIL]' in res.stdout:
            KILLED += 1
            print(f'  [KILL] {name} 成功被探针击杀 (rc={res.returncode})')
        else:
            print(f'  [SURVIVE] {name} 幸存! rc={res.returncode}')
            print('--- STDOUT ---')
            print(res.stdout[:500])
    finally:
        if os.path.exists(mut_path):
            os.remove(mut_path)

print('=' * 66)
print(f' 变异汇总: 击杀 {KILLED}/{TOTAL}')
print('=' * 66)
if KILLED == TOTAL:
    print('ALL MUTANTS KILLED')
    sys.exit(0)
else:
    sys.exit(1)
