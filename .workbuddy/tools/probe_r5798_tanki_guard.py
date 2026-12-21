# -*- coding: utf-8 -*-
"""r57.98 探针：单骑/双碰的愚形门槛 4 → 3

背景（读代码读出来的口径冲突，不是调参）：
  · r57.53 让 ⑨ 对「待牌种数 <=1」用 `wc <= 4` 判愚形（和率表对单骑失真）；
  · r57.54 给 ⑩ 定「≤3 拦住、**4 枚放行**」，并写明 4 枚和率 20%+、
    立直仍有价值，是护栏 30 局配对仿真真正在救的那一档；
  · r57.86 为修 AE3（`wc=3` 的单骑被 ⑨ 判 bad_shape 后又被 ⑩ 抬回 ✅）
    把 ⑩ 的单骑门槛设成 **4** —— 但 AE3 只要求拦 `wc=3`，
    设 4 等于把 `wc=4` 也一起拦了，**与 r57.54 的立论直接冲突**。

实盘影响（全量日志 22 条带和率的愚形判定）：wc=4 共 9 条，和率 37×6 / 42×2
—— 全部被判 ⚠️，约占谨慎立直的 1/3。

★为什么没有 A/B★：仿真 14 局 31 条立直裁决里 wc=4 只有 2 条（6%），
  80 seeds 也翻不动 Δ（`_riichi_wc_hist.py` 实测）⇒ **测不出来 ≠ 没效果**。
  本条依据是"恢复被后续补丁覆盖掉的原始立论"，不是调参。

断言：
  A 常量默认 3、钳位 [1,6]
  B 单骑 wc=4 ⇒ ✅推荐立直（旧口径是 ⚠️）
  C 单骑 wc=3 ⇒ 仍 ⚠️谨慎立直（AE3 不许回退）
  D 单骑 wc=2 ⇒ 仍 ⚠️
  E 两侧读同一个常量（源码里 ⑨ 与 ⑩ 都不再写死 4）
  F 环境变量 `ZSMJ_TANKI_GUARD_MIN=4` 能回到旧口径
"""
import os
import subprocess
import sys
import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.chdir(PROJ)
sys.stdout.reconfigure(encoding='utf-8')
os.environ['ZSMJ_NO_LOCK'] = '1'

import bb_sim2  # noqa: E402

MOD = bb_sim2.load_mod(None)
T = MOD.MahjongTile
SRC = os.path.join(PROJ, '日麻记牌器增强版.py')

FAILS = []


def ck(name, cond, detail=''):
    print('  %s %s %s' % ('✅' if cond else '❌', name, detail))
    if not cond:
        FAILS.append(name)


# ── 夹具：搭一个能直接调 `_evaluate_riichi` 的实例 ──────────────
# 复用 probe_r5688 的 build_instance（它有 __main__ 守卫，import 安全）
spec = importlib.util.spec_from_file_location(
    'p5688', os.path.join(HERE, 'probe_r5688_riichi_gates.py'))
p5688 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p5688)


print('=' * 74)
print('r57.98 探针：单骑愚形门槛 4 → 3')
print('=' * 74)

# ── A 常量 ─────────────────────────────────────────────────────
print('\nA 常量与钳位')
ck('A1 默认 RIICHI_TANKI_GUARD_MIN == 3（实得 %r）'
   % MOD.RIICHI_TANKI_GUARD_MIN, MOD.RIICHI_TANKI_GUARD_MIN == 3)

_SNIP = ('import importlib.util,sys\n'
         'spec=importlib.util.spec_from_file_location("z", %r)\n'
         'm=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n'
         'print(m.RIICHI_TANKI_GUARD_MIN)\n' % SRC)


def thr_env(val):
    env = dict(os.environ)
    env['ZSMJ_TANKI_GUARD_MIN'] = str(val)
    p = subprocess.run([sys.executable, '-c', _SNIP], env=env,
                       capture_output=True, text=True, timeout=300)
    try:
        return int((p.stdout or '').strip().splitlines()[-1])
    except Exception:
        return None


ck('A2 ZSMJ_TANKI_GUARD_MIN=4 ⇒ 4（可回旧口径）', thr_env(4) == 4)
ck('A3 ZSMJ_TANKI_GUARD_MIN=0 ⇒ 钳到 1', thr_env(0) == 1)
ck('A4 ZSMJ_TANKI_GUARD_MIN=99 ⇒ 钳到 6', thr_env(99) == 6)

# ── B/C/D 行为：直接测 ⑩ `_riichi_tenpai_guard` ────────────────
#
# ★为什么不走 `_evaluate_riichi` 端到端★
#   夹具试过三种牌型（单骑 5s / 抄实盘的嵌张 8条 / 断幺九嵌张 7条），
#   引擎的评分器每次都会**重新分解手牌**，把「3 组 + 一对 + 68条」
#   拆成别的好形（实测 `wait_kinds=2 / wait_count=8`），拿不到
#   `kinds=1 & wc=4` 的样本 ⇒ 端到端夹具测的不是被测分支。
#   ⑩ 是纯函数（只读写 out 字典 + 读模块常量），直接喂 out 最可靠。
#   ⑨ 那一行用源码断言（E 组）兜住。
def guard_out(wc, kinds):
    return {'state': 'bad_shape', 'verdict': '⚠️谨慎立直',
            'wait_count': wc, 'wait_kinds': kinds, 'wait_furiten': False,
            'reasons': []}


def run_guard(wc, kinds, min_override=None):
    inst = p5688.build_instance(MOD)
    if min_override is not None:
        MOD.RIICHI_TANKI_GUARD_MIN = min_override
    try:
        out = guard_out(wc, kinds)
        return inst._riichi_tenpai_guard(out)
    finally:
        if min_override is not None:
            MOD.RIICHI_TANKI_GUARD_MIN = 3


print('\nB 种数<=1、活张 4 ⇒ 应被抬成 ✅（旧口径拦住）')
o4 = run_guard(4, 1)
ck('B1 裁决变成 ✅推荐立直', '✅' in (o4.get('verdict') or ''),
   'verdict=%r state=%r' % (o4.get('verdict'), o4.get('state')))
ck('B2 留下 guard_from=bad_shape 痕迹（能复盘"这次是护栏抬的"）',
   o4.get('guard_from') == 'bad_shape', 'guard_from=%r' % (o4.get('guard_from'),))

print('\nC 种数<=1、活张 3 ⇒ 仍 ⚠️（AE3 不许回退）')
o3 = run_guard(3, 1)
ck('C1 裁决仍是 ⚠️谨慎立直', '⚠️' in (o3.get('verdict') or ''),
   'verdict=%r' % (o3.get('verdict'),))
ck('C2 state 未被改写', o3.get('state') == 'bad_shape',
   'state=%r' % (o3.get('state'),))

print('\nD 种数<=1、活张 2 ⇒ 仍 ⚠️')
o2 = run_guard(2, 1)
ck('D1 裁决仍是 ⚠️', '⚠️' in (o2.get('verdict') or ''),
   'verdict=%r' % (o2.get('verdict'),))

print('\nD2 多种待牌形走另一条门槛（KINGDOM_BAD_SHAPE_MIN_WAITS=2），本改动不碰它')
o22 = run_guard(2, 2)
ck('D2a 多种待牌形、活张 2 ⇒ 仍 ⚠️（2 <= 2 被拦）',
   '⚠️' in (o22.get('verdict') or ''), 'verdict=%r' % (o22.get('verdict'),))
o23 = run_guard(3, 2)
ck('D2b 多种待牌形、活张 3 ⇒ ✅（r57.78 把这条线放宽到 2，属既有口径）',
   '✅' in (o23.get('verdict') or ''), 'verdict=%r' % (o23.get('verdict'),))
o24 = run_guard(4, 2)
ck('D2c 多种待牌形、活张 4 ⇒ ✅（r57.54 原有口径）',
   '✅' in (o24.get('verdict') or ''), 'verdict=%r' % (o24.get('verdict'),))

# ── E 源码同源 ─────────────────────────────────────────────────
print('\nE 两侧读同一个常量')
src = open(SRC, encoding='utf-8').read()
ck('E1 ⑨ 用 `wc <= RIICHI_TANKI_GUARD_MIN`',
   '_bad_shape = (wc <= RIICHI_TANKI_GUARD_MIN)' in src)
ck('E2 ⑩ 用 `_guard_min = RIICHI_TANKI_GUARD_MIN`',
   '_guard_min = RIICHI_TANKI_GUARD_MIN' in src)
ck('E3 源码里不再有写死的 `_guard_min = 4`', '_guard_min = 4' not in src)

# ── F 旧口径可回 ───────────────────────────────────────────────
print('\nF 门槛=4 时 wc=4 必须回到 ⚠️')
o4b = run_guard(4, 1, min_override=4)
ck('F1 旧口径下 wc=4 ⇒ ⚠️', '⚠️' in (o4b.get('verdict') or ''),
   'verdict=%r state=%r' % (o4b.get('verdict'), o4b.get('state')))

print('\n' + '=' * 74)
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
