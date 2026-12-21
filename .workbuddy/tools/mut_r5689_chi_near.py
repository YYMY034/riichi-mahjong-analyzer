"""【r56.89 变异测试】验证 probe_r5689_chi_near.py 的杀伤力

变异体设计（每个只回退一处，必须被探针断言 FAIL 击杀）：
M1: 吃门槛退回旧口径（只认 _pot_near + 已听牌，删 _pot_ty_live/提速/向听放宽）
    ⇒ A1~A6 必 FAIL（00:58:55 同型回到 ❌），B 段不回退（证明只杀新路）
M2: _pot_ty_live 恒 False ⇒ A1~A6 必 FAIL，B 段不回退（证明 _pot_ty_live 独立生效）
M3: 删提速>=1 前提 ⇒ C1 必 FAIL（提速不足案被误放行成 ✅）
M4: ❌ 分型回退"（上面都是远景）" ⇒ C2/C3 必 FAIL（文案重新说谎）

纪律：变异体写在源码同目录（主程序 import mahjong_analyzer_complete）；
"被杀"= rc!=0 且 stdout 含 [FAIL]（裸崩溃不算）。
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5689_chi_near.py')

with open(SRC, encoding='utf-8') as f:
    ORIG_SRC = f.read()

MUTANTS = [
    ('M1 门槛退回旧口径（只认 _pot_near+已听牌）',
     '                    elif ((_pot_near or _pot_ty_live)\n'
     '                          and _sh_a is not None and _sh_a <= 1\n'
     '                          and _speed_gain is not None and _speed_gain >= 1):',
     '                    elif _pot_near and _sh_a is not None and _sh_a <= 0:'),
    ('M2 _pot_ty_live 恒 False',
     '_pot_ty_live = any(',
     '_pot_ty_live = False and any('),
    ('M3 删提速>=1 前提',
     '                          and _speed_gain is not None and _speed_gain >= 1):',
     '                          and True):'),
    ('M4 ❌ 分型回退"上面都是远景"',
     '                                f"❌ 吃后没有**成立**役路（虽有近路，但{_why_txt}）—— "',
     '                                f"❌ 吃后没有**成立**役路（上面都是远景）—— "'),
]

KILLED = 0
TOTAL = len(MUTANTS)

for name, old_s, new_s in MUTANTS:
    if old_s not in ORIG_SRC:
        print(f'[ERROR] 变异目标字符串未在源码中找到: {name}')
        sys.exit(2)
    if ORIG_SRC.count(old_s) != 1:
        print(f'[ERROR] 变异目标字符串不唯一({ORIG_SRC.count(old_s)} 次): {name}')
        sys.exit(2)
    mut_text = ORIG_SRC.replace(old_s, new_s, 1)
    if mut_text == ORIG_SRC:
        print(f'[ERROR] 变异无变化: {name}')
        sys.exit(2)
    mut_path = os.path.join(ROOT, '_test_mut_r5689.py')
    try:
        with open(mut_path, 'w', encoding='utf-8') as f:
            f.write(mut_text)
        res = subprocess.run([sys.executable, PROBE, mut_path],
                             capture_output=True, text=True)
        # 变异必须被探针捕获（rc != 0 且 stdout 含 FAIL）
        if res.returncode != 0 and '[FAIL]' in res.stdout:
            KILLED += 1
            fails = [l.strip() for l in res.stdout.split('\n') if '[FAIL]' in l]
            print(f'  [KILL] {name} 成功被探针击杀 (rc={res.returncode})')
            for l in fails:
                print(f'         {l[:110]}')
        else:
            print(f'  [SURVIVE] {name} 幸存! rc={res.returncode}')
            print('--- STDOUT ---')
            print(res.stdout[:800])
    finally:
        if os.path.exists(mut_path):
            os.remove(mut_path)

print('=' * 66)
print(f' 变异汇总: 击杀 {KILLED}/{TOTAL}')
print('=' * 66)
if KILLED == TOTAL:
    print('ALL MUTANTS KILLED')
    sys.exit(0)
sys.exit(1)
