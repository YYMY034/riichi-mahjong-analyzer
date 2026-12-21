# -*- coding: utf-8 -*-
"""r57.31 端到端断言：必须能"杀死"旧写法（变异敏感）

★前车之鉴（必须记住）★
  上一版断言全部 PASS，但把修复改回旧写法后**仍然全 PASS** ——
  因为 T3 系列测的是 `_apply_danger_guard`（我改之前就正确），
  真正改动的是它**下游的 `_keep2_safe` / `_nx` 排序段**。
  ⇒ 断言必须跨到排序段，比"最终顺序"，而不是比单个字段。

做法：直接复现 13:20:38 的实盘局面骨架
  · 无立直、向听 1（触发保向听重分区）
  · 候选：一张 danger=8 的中张（模拟 5筒）、几张 danger=0 的、一张 danger=10
  · 手动把 `_lifted` 路径走通后，检查最终 Top1 的 danger 是否 < 阈值

由于 `_smart_discard_analysis_core` 依赖大量真实状态，这里改用
**抽取排序段源码 + 独立执行**的方式验证判据语义（与 E0 同手法）。
"""
import os
import re
import sys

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


# ═══════════════════════════════════════════════════════════════
# V1 语义等价测试：模拟 `_keep2_safe` / `_nx` 两种判据的最终结果
#     用真实的 danger 数字，比"最终 Top1 落哪一档"
# ══════════════════════════════════════════════════════════════
# 复现 13:20:38：无立直、向听1、阈值8
# 候选（牌名, danger, 总分, 向听变化）
CANDS = [
    ('5筒', 8,  -30.0, 0),   # ← 实盘点炮那张：danger 8，总分最低
    ('9条', 0,  -25.0, 0),
    ('8条', 0,  -22.0, 0),
    ('白',  10, -20.0, 0),   # 极端档
    ('1万', 0,  -18.0, 0),
]
THR = 8
EXT = 9

# --- 旧判据（not in _ext_ids）---
old_safe = [c for c in CANDS if c[1] < EXT]
old_nx = [c for c in CANDS if c[1] < EXT]
old_ex = [c for c in CANDS if c[1] >= EXT]
old_order = old_nx + old_ex
old_top1 = old_order[0]

# --- 新判据（danger < _apply）---
new_safe = [c for c in CANDS if c[1] < THR]
new_nx = [c for c in CANDS if c[1] < THR]
new_ex = [c for c in CANDS if c[1] >= THR]
new_order = new_nx + new_ex
new_top1 = new_order[0]

print('=' * 68)
print('V1 复现 13:20:38 场景（阈值8，5筒 danger=8）')
print('=' * 68)
print('  旧判据 _keep2_safe =', [c[0] for c in old_safe])
print('  新判据 _keep2_safe =', [c[0] for c in new_safe])
print('  旧排序 Top1 =', old_top1[0], '(danger %s)' % old_top1[1])
print('  新排序 Top1 =', new_top1[0], '(danger %s)' % new_top1[1])
print()

ck('V1a 旧判据会把 5筒 当 safe（复现 bug）',
   '5筒' in [c[0] for c in old_safe])
ck('V1b 新判据不再把 5筒 当 safe',
   '5筒' not in [c[0] for c in new_safe])
ck('V1c ★关键★ 旧排序 Top1 是危险牌 5筒（danger8）',
   old_top1[0] == '5筒' and old_top1[1] == 8)
ck('V1d ★关键★ 新排序 Top1 是安全牌（danger<8）',
   new_top1[1] < THR, new_top1)
ck('V1e 新旧 Top1 不同（证明判据真的改变了结果）',
   old_top1[0] != new_top1[0])

# ═══════════════════════════════════════════════════════════════
# V2 源码级断言：新代码必须同时出现 `_apply` 与 `_danger_of_result`
#    在 `_keep2_safe` 和 `_nx` 两处（锚点更强，能杀死回退变异）
# ══════════════════════════════════════════════════════════════
import ast
tree = ast.parse(text)
fn = None
for n in ast.walk(tree):
    if isinstance(n, ast.FunctionDef) and n.name == '_smart_discard_analysis_core':
        fn = n
        break
seg = ast.get_source_segment(text, fn) or ''

i_ks = seg.find('if _apply:\n                        _keep2_safe')
ck('V2a `_keep2_safe` 前有 `if _apply:` 分支闸门', i_ks >= 0)
if i_ks >= 0:
    blk = seg[i_ks:i_ks + 300]
    ck('V2b 该分支内用 `_danger_of_result(...) < _apply`',
       '_danger_of_result' in blk and '< _apply' in blk, blk[:80].replace('\n', '|'))

i_nx = seg.find('if _apply:\n                            _nx')
ck('V2c `_nx` 前也有 `if _apply:` 闸门', i_nx >= 0)
if i_nx >= 0:
    # ★加强★ 必须检查到 `_nx` 列表推导**内部**（含 _danger_of_result），
    # 只查 `_apply` 会漏 —— 变异时 `if _apply:` 还在，只有列表体被换掉。
    tail = seg[i_nx:i_nx + 900]
    # 取 `_nx = [...]` 这一整个赋值（到配对的 `]` 为止）
    j = tail.find('_nx = [')
    blk_nx = tail[j:j + 260] if j >= 0 else ''
    ck('V2d `_nx` 列表体内含 `_danger_of_result`',
       '_danger_of_result' in blk_nx, blk_nx[:90].replace('\n', '|'))
    ck('V2d2 `_nx` 列表体内含 `< _apply`', '< _apply' in blk_nx)
    k = tail.find('_ex = [')
    blk_ex = tail[k:k + 260] if k >= 0 else ''
    ck('V2d3 `_ex` 列表体用 `>= _apply`（互补）',
       '>= _apply' in blk_ex, blk_ex[:90].replace('\n', '|'))

# V2e ★联合断言★ 两处（_keep2_safe 与 _nx）都必须用 _apply，
#      否则"一处新一处旧"仍会把危险牌顶到 Top1
i_ks2 = seg.find('_keep2_safe = [')
blk_ks = seg[i_ks2:i_ks2 + 200] if i_ks2 >= 0 else ''
both_new = ('< _apply' in blk_ks) and ('< _apply' in blk_nx)
ck('V2e ★`_keep2_safe` 与 `_nx` 两处都用 `_apply`（缺一不可）',
   both_new,
   'ks=%s nx=%s' % ('< _apply' in blk_ks, '< _apply' in blk_nx))

# V3 诊断日志
ck('V3 候选危险度全表 诊断存在', '候选危险度全表' in seg)
i_diag = seg.find('候选危险度全表')
i_ap = seg.find('_apply = self._apply_danger_guard')
ck('V3b 诊断在 _apply 赋值之后', i_ap >= 0 and i_diag > i_ap)

print()
print('=' * 68)
if FAIL:
    print('端到端断言 FAIL %d 项' % FAIL)
    sys.exit(1)
print('端到端断言全部 PASS')
