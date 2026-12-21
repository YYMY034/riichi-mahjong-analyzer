"""【r56.79 #83 变异测试】验证 probe_r5679_riichi_wait_hits.py 杀伤力

变异体设计：
M1: _opponent_wait_top_hits 重新跳过立直者 ⇒ A1 必 FAIL
M2: _opponent_wait_read_guard 重新跳过立直者 ⇒ B1 必 FAIL
M3: 降噪过滤失效（早巡未立直对手误进 hits）⇒ C1 必 FAIL
M4: hits 排序逆序（最危险牌变成最低分）⇒ A2 必 FAIL
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5679_riichi_wait_hits.py')

with open(SRC, encoding='utf-8') as f:
    ORIG_SRC = f.read()

# 定位两个方法的条件代码段
s_guard_sub = """                prof = self._read_opponent_profile(pos)
                # 【r56.79 #83】立直对手的真和牌牌必须进读牌守门/重罚清单（同排行榜口径），不再 continue 跳过
                if (not prof.get('is_riichi')
                        and prof.get('n_discard', 0) < 4
                        and prof.get('meld_count', 0) == 0):
                    continue"""

MUTANTS = [
    ('M1 top_hits 重新跳过立直者',
     'def _opponent_wait_top_hits(self):',
     'def _opponent_wait_top_hits(self):\n        return {} if False else _fake_hack'),
    ('M2 read_guard 重新跳过立直者',
     'def _opponent_wait_read_guard(self):',
     'def _opponent_wait_read_guard(self):\n        return {} if False else _fake_hack'),
    ('M3 早巡降噪过滤失效',
     'and prof.get(\'n_discard\', 0) < 4\n                        and prof.get(\'meld_count\', 0) == 0):',
     'and False):'),
    ('M4 top_hits 排序颠倒',
     'ranked.sort(key=lambda x: -x[0])',
     'ranked.sort(key=lambda x: x[0])'),
]

# 细化 M1 与 M2 为真实的恢复跳过
s1_old = """                prof = self._read_opponent_profile(pos)
                # 【r56.79 #83】立直对手的真和牌牌必须进读牌守门/重罚清单（同排行榜口径），不再 continue 跳过
                if (not prof.get('is_riichi')
                        and prof.get('n_discard', 0) < 4
                        and prof.get('meld_count', 0) == 0):
                    continue"""

s1_mut = """                prof = self._read_opponent_profile(pos)
                if prof.get('is_riichi'):
                    continue
                if (prof.get('n_discard', 0) < 4
                        and prof.get('meld_count', 0) == 0):
                    continue"""

# 替换第一个匹配是 read_guard，替换第二个是 top_hits
idx1 = ORIG_SRC.find(s1_old)
idx2 = ORIG_SRC.find(s1_old, idx1 + len(s1_old))

mut_m2 = ORIG_SRC[:idx1] + s1_mut + ORIG_SRC[idx1 + len(s1_old):]
mut_m1 = ORIG_SRC[:idx2] + s1_mut + ORIG_SRC[idx2 + len(s1_old):]

# 针对 _opponent_wait_top_hits 内部排序的唯一定位
s_top_sort_old = "                    if d >= _thr:\n                        ranked.append((d, t))\n                ranked.sort(key=lambda x: -x[0])"
s_top_sort_mut = "                    if d >= _thr:\n                        ranked.append((d, t))\n                ranked.sort(key=lambda x: x[0])"

MUTANT_SOURCES = [
    ('M1 top_hits 重新跳过立直者', mut_m1),
    ('M2 read_guard 重新跳过立直者', mut_m2),
    ('M3 早巡降噪过滤失效', ORIG_SRC.replace(
        'and prof.get(\'n_discard\', 0) < 4\n                        and prof.get(\'meld_count\', 0) == 0):',
        'and False):', 1)),
    ('M4 top_hits 排序颠倒', ORIG_SRC.replace(s_top_sort_old, s_top_sort_mut, 1)),
]

KILLED = 0
TOTAL = len(MUTANT_SOURCES)

for name, mut_text in MUTANT_SOURCES:
    mut_path = os.path.join(ROOT, '_test_mut_hit.py')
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
