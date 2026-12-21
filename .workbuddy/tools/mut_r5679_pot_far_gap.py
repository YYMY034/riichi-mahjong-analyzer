# -*- coding: utf-8 -*-
"""r56.79 · #85 变异测试：证明 probe_r5679_pot_far_gap 的断言有真实杀伤力。

变异体：
  M1 动态计算丢失，退化回写死"差2张"（复刻旧代码硬编码）
  M2 废立直文案退化回写死"差≥2张"
  M3 _pot_far_gap 步数识别失灵（恒为 None）
"""
import os
import shutil
import subprocess
import sys
import py_compile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5679_pot_far_gap.py')
PY = sys.executable

MUTS = [
    ('M1 终盘文案退化回硬编码',
     '_egap = (\'差%d张\' % _eg[2]) if _eg else \'差若干张\'\n'
     '                        tips.append(\n'
     '                            f"⚠️ 终盘（牌山剩 {getattr(self, \'tiles_left\', 0)} 张）"\n'
     '                            f"还没有成立役，远景{_egap}基本悬空到流局")',
     'tips.append(\n'
     '                            f"⚠️ 终盘（牌山剩 {getattr(self, \'tiles_left\', 0)} 张）"\n'
     '                            f"还没有成立役，远景差 2 张基本悬空到流局")'),

    ('M2 废立直文案退化回硬编码',
     '_rgap = (\'差%d张\' % _rg[2]) if _rg else \'差若干张\'\n'
     '                        tips.append(\n'
     '                            f"⚠️ 役只能靠{_rgap}的远景、这一碰又废掉了立直、"\n'
     '                            f"也没有第二条役路 —— 只提醒不自动{_verb}")',
     'tips.append(\n'
     '                            f"⚠️ 役只能靠差≥2张的远景、这一碰又废掉了立直、"\n'
     '                            f"也没有第二条役路 —— 只提醒不自动{_verb}")'),

    ('M3 _pot_far_gap 解析恒为空',
     '        for _n, _d in (potential or []):\n'
     '            _d = str(_d or \'\')',
     '        return None\n'
     '        for _n, _d in (potential or []):\n'
     '            _d = str(_d or \'\')'),
]

with open(SRC, encoding='utf-8') as f:
    orig_src = f.read()

total_muts = len(MUTS)
killed_count = 0

print('=' * 66)
print(' 变异杀伤力测试开始')
print('=' * 66)

for idx, (name, target, replacement) in enumerate(MUTS, 1):
    if target not in orig_src:
        print(f'[{idx}/{total_muts}] [ERROR] 目标片段未在源码中找到: {name}')
        sys.exit(1)

    mut_src = orig_src.replace(target, replacement, 1)
    mut_file = os.path.join(ROOT, f'_mut_temp_{idx}.py')
    with open(mut_file, 'w', encoding='utf-8') as f:
        f.write(mut_src)

    try:
        py_compile.compile(mut_file, doraise=True)
    except Exception as e:
        print(f'[{idx}/{total_muts}] [ERROR] 变异体语法编译失败: {name} {e}')
        os.remove(mut_file)
        sys.exit(1)

    res = subprocess.run([PY, PROBE, mut_file], capture_output=True, text=True)
    stdout = res.stdout

    if res.returncode != 0 and 'FAIL' in stdout:
        killed_count += 1
        print(f'[{idx}/{total_muts}] [KILLED] {name}')
    else:
        print(f'[{idx}/{total_muts}] [SURVIVED] {name}')
        print('  stdout:', stdout[-300:])

    if os.path.exists(mut_file):
        os.remove(mut_file)

print('=' * 66)
print(f'变异测试总结: 共 {total_muts} 个变异体，成功击杀 {killed_count} 个')
if killed_count == total_muts:
    print('ALL MUTANTS KILLED - 探针断言完全有效')
    sys.exit(0)
else:
    print('存在存活变异体，请检查探针断言敏感度')
    sys.exit(1)
