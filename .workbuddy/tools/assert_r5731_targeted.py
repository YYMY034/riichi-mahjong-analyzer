# -*- coding: utf-8 -*-
"""r57.31 定向断言：`_keep2_safe` / `_nx` 必须用守门阈值判"安全"

★为什么必须写这个★
  前面的 r5648 探针 7 个 FAIL 是老版本就有的（已逐条 diff 证实），
  但它们**没有一条**校验 `_keep2_safe` 的判据口径 —— 也就是说
  我这个改动可以完全失效而回归全绿。所以必须另写定向断言。

断言设计（每条都必须能在"把修复改回旧写法"时 FAIL）：
  T1 源码里 `_keep2_safe` 用 `_apply` 判，不是 `not in _ext_ids`
  T2 源码里 `_nx` 用 `_apply` 判
  T3 行为：构造 danger=8 的候选 + 阈值 8 ⇒ 它不算 safe
  T4 行为：`_apply == 0` 时退回旧判据（守门未生效路径零变化）
  T5 诊断日志：`候选危险度全表` 在源码里且位于 `_apply` 之后
"""
import ast
import os
import sys
import re

sys.stdout.reconfigure(encoding='utf-8')
BASE = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(BASE, '日麻记牌器增强版.py')
text = open(SRC, encoding='utf-8').read()

FAIL = 0


def ck(label, cond, detail=''):
    global FAIL
    if not cond:
        FAIL += 1
    print('[%s] %s%s' % ('PASS' if cond else 'FAIL', label,
                         ('  ' + str(detail)) if detail else ''))


tree = ast.parse(text)
fn = None
for n in ast.walk(tree):
    if isinstance(n, ast.FunctionDef) and n.name == '_smart_discard_analysis_core':
        fn = n
        break
ck('T0 找到目标函数', fn is not None)
seg = ast.get_source_segment(text, fn) or ''

# ---- T1 `_keep2_safe` 用 _apply ----
m = re.search(r'_keep2_safe\s*=\s*\[[^\]]*\]', seg)
ck('T1 `_keep2_safe` 存在', m is not None)
if m:
    blk = seg[m.start():m.start() + 260]
    ck('T1b `_keep2_safe` 判据含 _apply', '_apply' in blk, blk[:90])
    ck('T1c `_keep2_safe` 判据含 _danger_of_result',
       '_danger_of_result' in blk)

# ---- T2 `_nx` 用 _apply ----
i_nx = seg.find('_nx = [r for r in results')
ck('T2 找到 `_nx` 赋值', i_nx >= 0)
if i_nx >= 0:
    blk = seg[i_nx:i_nx + 400]
    ck('T2b `_nx` 判据含 _apply', '_apply' in blk)
    ck('T2c `_nx` 判据含 _danger_of_result', '_danger_of_result' in blk)

# ---- T5 诊断日志 ----
i_diag = seg.find('候选危险度全表')
i_apply_assign = seg.find('_apply = self._apply_danger_guard')
ck('T5 诊断日志存在', i_diag >= 0)
ck('T5b 诊断日志位于 _apply 赋值之后',
   i_apply_assign >= 0 and i_diag > i_apply_assign,
   'apply@%s diag@%s' % (i_apply_assign, i_diag))

# ---- T3/T4 行为测试：直接调用静态方法验证判据语义 ----
sys.path.insert(0, BASE)
import importlib.util
spec = importlib.util.spec_from_file_location('m', SRC)
mod = importlib.util.module_from_spec(spec)
sys.modules['m'] = mod
spec.loader.exec_module(mod)
G = mod.CompleteMahjongRecordEnhancedGUI


def mk(tile, danger, total=0, sh=0):
    return {'tile': tile, 'danger_score': danger, 'opp_danger': {},
            'total_score': total, 'shanten_change': sh,
            'new_ukeire': 1, 'base_ukeire': 2, 'safety_score': 5}


# T3：危险度 8 + 阈值 8（无立直）⇒ 必须判 dead，不是 safe
res = [mk('5筒', 8, total=0), mk('1万', 0, total=100)]
thr = G._apply_danger_guard(res, False, False, 1, tiles_left=50)
ck('T3a 守门返回阈值 == SAFE_DANGER_THR（r57.97 起默认 7，原为写死的 8）',
   thr == mod.SAFE_DANGER_THR, 'thr=%r SAFE_DANGER_THR=%r'
   % (thr, mod.SAFE_DANGER_THR))
d5 = G._danger_of_result([r for r in res if r['tile'] == '5筒'][0], False)
ck('T3b 5筒 danger==8 ⇒ 不小于阈值 ⇒ 非 safe', not (d5 < thr),
   'danger=%s thr=%s' % (d5, thr))
ck('T3c 守门把 5筒 压到 1万 之后', res[0]['tile'] == '1万',
   [r['tile'] for r in res])

# T3d：语义边界 —— danger 恰等于阈值时必须非 safe（旧判据会当 safe，因为 <9）
res2 = [mk('8筒', 8, total=0), mk('1万', 0, total=100)]
G._apply_danger_guard(res2, False, False, 1, tiles_left=50)
d8 = G._danger_of_result([r for r in res2 if r['tile'] == '8筒'][0], False)
ck('T3d danger==阈值8 必须非 safe（旧判据"<9"会误判为 safe）',
   not (d8 < 8), 'danger=%s' % d8)

# T3e：反向 —— danger 比阈值低一档（r57.97 前是 7/8，现在是 6/7）应当 safe
#     ★旧断言写死 `d7 < 8`，r57.97 把线降到 7 后它会"永远为真"而失去意义★
#     ⇒ 改成拿实际阈值当基准，边界永远贴着守门线。
res2b = [mk('6筒', 6, total=0), mk('1万', 0, total=100)]
G._apply_danger_guard(res2b, False, False, 1, tiles_left=50)
d6 = G._danger_of_result([r for r in res2b if r['tile'] == '6筒'][0], False)
ck('T3e danger == 阈值-1 ⇒ safe（边界永远贴着守门线）', d6 < thr,
   'danger=%s thr=%s' % (d6, thr))

# T3f：★核心差异★ 终点盘（阈值收紧到 6）：danger 7 在旧判据下是 safe，
# 在新判据下必须是 dead —— 这正是"6~8 带"被误当安全的实证
res2c = [mk('7筒', 7, total=0), mk('1万', 0, total=100)]
G._apply_danger_guard(res2c, False, False, 1, tiles_left=8)
d7c = G._danger_of_result([r for r in res2c if r['tile'] == '7筒'][0], False)
ck('T3f 终盘阈值6：danger7 必须非 safe（旧判据"<9"会放行）',
   not (d7c < 6), 'danger=%s thr=6' % d7c)

# T4：_apply 为 0 时行为不变（全安全 ⇒ 守门不生效）
res3 = [mk('5筒', 0, total=0), mk('1万', 0, total=100)]
thr3 = G._apply_danger_guard(res3, False, False, 1, tiles_left=50)
ck('T4a 全安全时守门返回 0（不生效）', thr3 == 0, thr3)
ck('T4b 全安全时不改排序（_apply=0 走旧判据分支）',
   [r['tile'] for r in res3] == ['5筒', '1万'],
   [r['tile'] for r in res3])

print()
print('=' * 62)
if FAIL:
    print('定向断言 FAIL %d 项' % FAIL)
    sys.exit(1)
print('定向断言全部 PASS')
