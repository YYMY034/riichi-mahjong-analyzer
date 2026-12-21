"""【r56.79 #81 变异测试】验证 probe_r5679_chi_near_route.py 的杀伤力

变异体设计：
M1: 近路判断被短路（强制合并 tier 失效）⇒ A1/A2/B2 必 FAIL
M2: 落后追分不升 ✅推荐（改判 ⚠️谨慎）⇒ A1/A2 必 FAIL
M3: 领先保分错误升 ✅推荐（不降 ⚠️）⇒ B1/B2 必 FAIL
M4: 远景牌型误放行（不进 ❌）⇒ C1/C2 必 FAIL

【r56.89 锚点更新】吃硬门槛已合并为
`elif ((_pot_near or _pot_ty_live) and _sh_a <= 1 and _speed_gain >= 1):`
（断幺九"打掉即成"potential 与 _pot_near 同档，向听放宽到 1），
✅ 行改为 f"...近路{_tp_txt} —— 落后追分，"。
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5679_chi_near_route.py')

with open(SRC, encoding='utf-8') as f:
    ORIG_SRC = f.read()

MUTANTS = [
    ('M1 近路条件强制失效',
     'elif ((_pot_near or _pot_ty_live)',
     'elif (False and (_pot_near or _pot_ty_live)'),
    ('M2 落后追分不升推荐',
     'f"✅ 吃后打掉即成近路{_tp_txt} —— 落后追分，"',
     'f"⚠️ 吃后打掉即成近路{_tp_txt} —— 落后追分，"'),
    ('M3 领先保分错误升推荐',
     'f"保分场景谨慎吃）"',
     'f"保分场景提速放行（确定成立）"'),
    ('M4 远景牌型误放行',
     'tips.append(f"❌ 吃后没有**成立**役路（上面都是远景）—— "\n'
     '                                        f"吃一定要能有役，这手不吃")',
     'pass'),
]

KILLED = 0
TOTAL = len(MUTANTS)

for name, old_s, new_s in MUTANTS:
    if old_s not in ORIG_SRC:
        print(f'[ERROR] 变异目标字符串未在源码中找到: {name}')
        sys.exit(2)
    mut_text = ORIG_SRC.replace(old_s, new_s, 1)
    mut_path = os.path.join(ROOT, '_test_mut_chi.py')
    try:
        with open(mut_path, 'w', encoding='utf-8') as f:
            f.write(mut_text)
        res = subprocess.run([sys.executable, PROBE, mut_path],
                             capture_output=True, text=True)
        # 变异必须被探针捕获（rc != 0 且 stdout 含 FAIL）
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
