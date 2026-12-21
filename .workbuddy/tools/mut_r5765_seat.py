# -*- coding: utf-8 -*-
"""mut_r5765_seat.py —— 对 `result_metrics.resolve_seats` 做变异测试

为什么必须做
------------
`probe_r5765_seat` 已经 23/23 全绿。**没做变异测试的断言等于没写**：
如果探针里的断言只是"跑完不崩"，那么把座位逻辑删空它也会绿。

本文件逐个把关键机制改坏，要求探针**报 FAIL**。
判"被杀"的标准是探针退出码非 0 **且** 输出里有 FAIL 行（不接受 Traceback 式假杀）。

变异体落在 `.workbuddy/tools/`（与被测文件同目录）。探针用 `importlib`
按绝对路径加载，不走包解析，因此不存在 ModuleNotFoundError 假杀风险。

用法：python mut_r5765_seat.py
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(HERE, 'result_metrics.py')
PROBE = os.path.join(HERE, 'probe_r5765_seat.py')
PY = sys.executable

ORIG = open(SRC, encoding='utf-8').read()

# (名字, 说明, 原串, 新串)
MUTS = [
    ('M1', '锚点只要 1 票就采信（门槛 3 → 1）',
     "    if n < 3 or n < 0.6 * tot:",
     "    if n < 1 or n < 0.6 * tot:"),
    ('M2', '锚点 50% 就算多数（0.6 → 0.5）',
     "    if n < 3 or n < 0.6 * tot:",
     "    if n < 3 or n < 0.5 * tot:"),
    ('M3', '优先级颠倒：lock 压过 anchor',
     "            if a is not None:\n                k['my_seat'], k['seat_src'] = a, 'anchor'\n            elif lk is not None:",
     "            if lk is not None:\n                k['my_seat'], k['seat_src'] = lk, 'lock'\n            elif a is not None:\n                k['my_seat'], k['seat_src'] = a, 'anchor'\n            elif False:"),
    ('M4', 'seat_changed 恒为 False（真 bug 不再留痕）',
     "            k['seat_changed'] = bool(st is not None and k['my_seat'] != st)",
     "            k['seat_changed'] = False"),
    ('M5', 'armed 不消费（一次摸牌给后面所有出牌投票）',
     "                cur_k['anchor_armed'] = False",
     "                cur_k['anchor_armed'] = True"),
    ('M6', '只认「摸牌」，不认「手牌14张」',
     "        if RE_DRAW_ME.search(m) or RE_HAND14.search(m):",
     "        if RE_DRAW_ME.search(m):"),
    ('M7', 'seat_fixed 恒为 False（待定不再标记）',
     "            k['seat_fixed'] = bool(k['seat_pending'] or st is None)",
     "            k['seat_fixed'] = False"),
    ('M8', '出牌不计 armed（锚点永远 0 票）',
     "            if cur_k['anchor_armed']:\n                cur_k['anchor_votes'][int(md.group(1))] += 1",
     "            if False:\n                cur_k['anchor_votes'][int(md.group(1))] += 1"),
]


def run_probe(path):
    p = subprocess.run([PY, PROBE, path], cwd=ROOT, capture_output=True,
                       text=True, encoding='utf-8', errors='replace', timeout=300)
    out = (p.stdout or '') + (p.stderr or '')
    nfail = len(re.findall(r'^[ \t]*FAIL\b', out, re.M))
    traceback = 'Traceback (most recent call last)' in out
    return p.returncode, nfail, traceback, out


print('=' * 80)
print('mut_r5765_seat —— 变异测试（要求全部被杀）')
print('=' * 80)

rc0, nf0, tb0, out0 = run_probe(SRC)
print('\n[基线] 原文件: rc=%d FAIL=%d %s' % (rc0, nf0, '（有 Traceback!）' if tb0 else ''))
if rc0 != 0 or nf0 != 0:
    print(out0[-2000:])
    print('★基线不绿，变异测试无意义★')
    sys.exit(2)

killed = survived = fake = 0
# ★不删临时文件★ 本环境有「安全删除」闸门（同一回合删满 50 个就拦），
# 一次删 8 个变异体 + 探针自己的夹具会把脚本中途打死。
# 改成固定路径 `_mut_r5765_tmp.py` 反复覆盖 ⇒ 零删除。
MUT_PATH = os.path.join(HERE, '_mut_r5765_tmp.py')
for name, desc, old, new in MUTS:
    if old not in ORIG:
        print('  %s  %-42s  变异点未命中原文（改了代码记得同步）' % (name, desc))
        fake += 1
        continue
    body = ORIG.replace(old, new, 1)
    with open(MUT_PATH, 'w', encoding='utf-8') as fh:
        fh.write(body)
    rc, nf, tb, out = run_probe(MUT_PATH)
    if tb:
        print('  %s  %-42s  ★假杀★（Traceback，不算杀掉）' % (name, desc))
        fake += 1
    elif rc != 0 and nf > 0:
        print('  %s  %-42s  被杀（FAIL=%d）' % (name, desc, nf))
        killed += 1
    else:
        print('  %s  %-42s  ✗ 存活（rc=%d FAIL=%d）' % (name, desc, rc, nf))
        survived += 1

print('\n汇总: %d/%d PASS（被杀 %d，存活 %d，假杀 %d）'
      % (killed, len(MUTS), killed, survived, fake))
sys.exit(0 if (survived == 0 and fake == 0) else 1)
