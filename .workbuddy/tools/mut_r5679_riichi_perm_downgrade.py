"""【r56.79 #84 变异测试】验证 probe_r5679_riichi_perm_downgrade.py 杀伤力

变异体设计：
M1: 摸牌收到 7 时不记录权限锁 ⇒ A2/A4 必 FAIL
M2: 降级消息送来时不补回 7 ⇒ A5 必 FAIL
M3: _riichi_perm_ok 删掉防降级检查 ⇒ A4 必 FAIL
M4: _auto_bump_epoch 推进时不清理权限锁 ⇒ B1/B2 必 FAIL
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5679_riichi_perm_downgrade.py')

with open(SRC, encoding='utf-8') as f:
    ORIG_SRC = f.read()

MUTANTS = [
    ('M1 摸牌收到 7 时不记录权限锁',
     'if 7 in _op_types:\n                self._turn_riichi_allowed = True',
     'if 7 in _op_types:\n                pass'),
    ('M2 降级消息送来时不补回 7',
     'if \'types\' in op and 7 not in op[\'types\']:\n                    op[\'types\'].append(7)',
     'pass'),
    ('M3 _riichi_perm_ok 删掉防降级检查',
     'if (getattr(self, \'_turn_riichi_allowed\', False)\n                and getattr(self, \'_turn_riichi_epoch\', -1) == getattr(self, \'_auto_epoch\', 0)):\n            return True',
     'pass'),
    ('M4 _auto_bump_epoch 推进时不清理权限锁',
     'self._turn_riichi_allowed = False',
     'pass'),
]

KILLED = 0
TOTAL = len(MUTANTS)

for name, old_s, new_s in MUTANTS:
    if old_s not in ORIG_SRC:
        print(f'[ERROR] 变异目标字符串未在源码中找到: {name}')
        sys.exit(2)
    mut_text = ORIG_SRC.replace(old_s, new_s, 1)
    mut_path = os.path.join(ROOT, '_test_mut_ri.py')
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
