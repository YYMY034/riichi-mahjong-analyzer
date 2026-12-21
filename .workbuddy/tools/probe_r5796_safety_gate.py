# -*- coding: utf-8 -*-
"""r57.96 探针：守门漏终局闸门

背景（`audit_danger_calibration.py` 全量 5016 手实盘出牌）：

    单张危险度标定（**实盘放铳率**，不是引擎自评）：
        档0~5   3875 手  放铳  9  → 0.23%
        档6      174 手  放铳  1  → 0.57%
        档7      393 手  放铳 10  → 2.54%   ← 阈值 8 把它当"安全"
        档8~10   574 手  放铳 30  → 5.23%
    ⇒ 区分度 22.5 倍，**公式本身很准，不要去动它**。

    但 Top1 落在档 >=8 的 427 手里：
        ① 桌上还有 <8 的候选却仍打 >=8   378 手，放铳 15  ← 守门漏 = 全部放铳的 30%
        ② 全部候选都 >=8                 49 手，放铳  3  ← 合理

    ⇒ 修法不是改公式，是补一道"守门判 dead 的牌不许当 Top1"的终局闸门。

断言：
  A `_safety_gate_pick` 的纯逻辑（7 条边界）
  B 端到端不干扰：r57.94 那手（全 dead）与 r57.95 那手（保听牌）都不许被本层改动
  C 开关默认必须是开的（否则整组是假绿灯）
"""
import io
import os
import sys
import importlib.util

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
GUI_FILE = os.environ.get('ZSMJ_GUI_FILE') or os.path.join(
    ROOT, '日麻记牌器增强版.py')

spec = importlib.util.spec_from_file_location('zsmj_r5796', GUI_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI

FAILS = []


def check(cond, msg):
    print(f"  [{'PASS' if cond else 'FAIL'}] {msg}")
    if not cond:
        FAILS.append(msg)


print('=' * 74)
print('r57.96 探针：守门漏终局闸门')
print('=' * 74)

pick = GUI._safety_gate_pick


def C(name, sh, danger=None):
    """造一个候选：只带闸门用得到的字段。"""
    d = {'tile': name, 'shanten_after': sh}
    if danger is not None:
        d['danger_score'] = danger
    return d


def sh_of(r):
    return r.get('shanten_after')


# ── A 纯逻辑 ──────────────────────────────────────────────────────────
print('\n--- A `_safety_gate_pick` 纯逻辑 ---')

# A1 Top1 是 dead，后面有非 dead 且同向听 ⇒ 换成它
a = C('危险张', 1)
b = C('安全张', 1)
res = [a, b]
r = pick(res, a, {id(a)}, sh_of)
check(r is b, 'A1 Top1 判 dead + 后面有同向听安全牌 ⇒ 换成它（实际 %r）'
      % (r.get('tile') if r else None,))

# A2 Top1 不 dead ⇒ 一律不动
res2 = [a, b]
r = pick(res2, a, {id(b)}, sh_of)
check(r is None, 'A2 Top1 不在 dead 集合里 ⇒ 不动（本层无权改正常决策）')

# A3 全候选都 dead ⇒ 不动（换汤不换药，交给 r56.94 那支）
res3 = [a, b]
r = pick(res3, a, {id(a), id(b)}, sh_of)
check(r is None, 'A3 全部候选都 dead ⇒ 不动（换成另一张危险牌没有增益）')

# A4 安全牌会退向听 ⇒ 不动（硬约束，不许推翻 r57.87/94b）
c = C('安全但退向听', 2)
res4 = [a, c]
r = pick(res4, a, {id(a)}, sh_of)
check(r is None, 'A4 唯一安全牌会退向听 ⇒ 不动（不退向听是硬约束）')

# A5 安全牌向听更好 ⇒ 也允许（<= 而非 ==）
d = C('安全且更好', 0)
res5 = [a, d]
r = pick(res5, a, {id(a)}, sh_of)
check(r is d, 'A5 安全牌向听更好（0 < 1）⇒ 也换')

# A6 多个安全牌 ⇒ 取 results 里**第一个**（不重新打分）
e1 = C('安全A', 1)
e2 = C('安全B', 1)
res6 = [a, e2, e1]
r = pick(res6, a, {id(a)}, sh_of)
check(r is e2, 'A6 多个安全牌 ⇒ 取 results 现有次序第一个（保住上层判断）')

# A7 边界：top=None / dead_ids 空 / 向听拿不到 ⇒ 都不动
check(pick([a, b], None, {id(a)}, sh_of) is None, 'A7a top=None ⇒ 不动')
check(pick([a, b], a, set(), sh_of) is None, 'A7b dead_ids 空 ⇒ 不动')
check(pick([a, b], a, {id(a)}, lambda x: None) is None,
      'A7c 向听拿不到 ⇒ 不动（宁可放过，不许瞎换）')

# ── B 端到端：不许干扰已经修好的两手 ─────────────────────────────────
print('\n--- B 端到端不干扰 ---')
print('  说明：本层只在「Top1 被判 dead」时动手。r57.94 / r57.95 那两手')
print('        的 Top1 都是守门认可的安全牌（2筒 危险0 / 4万 危险9 但阈值9），')
print('        所以本层必须原样放过 —— 这里直接用它们的现场参数验证判据。')

# r57.94 17:51:33：全候选都危险（阈值6，最安全 6）⇒ dead 覆盖全部
a94 = C('5万', 0)
b94 = C('2筒', 0)
b94['new_ukeire'] = 3
r = pick([a94, b94], a94, {id(a94), id(b94)}, sh_of)
check(r is None, 'B1 r57.94 那手（全候选 >= 阈值6）⇒ 本层不动，仍交给 r57.94b')

# r57.95 17:57:16：3筒/4万 危险9 >= 阈值8 ⇒ dead；8筒 危险3 非 dead 但退向听
a95 = C('3筒', 0)
b95 = C('4万', 0)
c95 = C('8筒', 1)
r = pick([a95, b95, c95], a95, {id(a95), id(b95)}, sh_of)
check(r is None,
      'B2 r57.95 那手（安全牌 8筒 会退向听）⇒ 本层不动，仍交给 r57.95 保听牌')

# 反例：如果安全牌不退向听，本层就该换
d95 = C('8条', 0)
r = pick([a95, d95], a95, {id(a95)}, sh_of)
check(r is d95, 'B3 同样局面但安全牌不退向听 ⇒ 本层应当换（证明判据是活的）')

# ── C 开关 ───────────────────────────────────────────────────────────
print('\n--- C 开关 ---')
print('  TOP1_SAFETY_GATE =', mod.TOP1_SAFETY_GATE)
check(bool(mod.TOP1_SAFETY_GATE),
      'C1 ★开关默认必须是开的（`!= "0"`），否则整组断言都是假绿灯★')
print('  TOP1_SHANTEN_GUARD =', mod.TOP1_SHANTEN_GUARD)
check(bool(mod.TOP1_SHANTEN_GUARD),
      'C2 r57.87 后置闸门也必须默认开（曾被误改成 `== "never"` 静默关死）')

print('\n' + '=' * 74)
if FAILS:
    print('❌ FAIL %d 项：' % len(FAILS))
    for f in FAILS:
        print('   -', f)
    sys.exit(1)
print('✅ ALL PASS')
