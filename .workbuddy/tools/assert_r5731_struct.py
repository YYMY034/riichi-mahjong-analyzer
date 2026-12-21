# -*- coding: utf-8 -*-
"""结构断言：本次改动只动了 `_apply_danger_guard` 调用之后的排序段，
必须确认 `_smart_discard_analysis_core` 的方法体完整、没有被中途打断。

检查 3 件事：
  1) 改动段落确实在 `_smart_discard_analysis_core` 函数体内
  2) 该函数体内仍包含改动后的关键调用（不能被截断成死代码）
  3) 所有 ClassDef 的方法都是直接子节点（无缩进误插）
"""
import ast
import sys
import os

sys.stdout.reconfigure(encoding='utf-8')
SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), '日麻记牌器增强版.py')

tree = ast.parse(open(SRC, encoding='utf-8').read())

FAIL = 0


def check(label, cond, detail=''):
    global FAIL
    ok = 'PASS' if cond else 'FAIL'
    if not cond:
        FAIL += 1
    print('[%s] %s%s' % (ok, label, ('  ' + detail) if detail else ''))


# ---- 1) 找 _smart_discard_analysis_core ----
target = None
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name == '_smart_discard_analysis_core':
        target = node
        break
check('找到 _smart_discard_analysis_core', target is not None)
if target is None:
    sys.exit(1)

src_seg = ast.get_source_segment(open(SRC, encoding='utf-8').read(), target) or ''
check('函数体含 _apply_danger_guard 调用', '_apply_danger_guard' in src_seg)
check('函数体含 r57.31 判据修正', 'r57.31' in src_seg)
check('函数体含 候选危险度全表 诊断', '候选危险度全表' in src_seg)
check('函数体含 按守门阈值 日志', '按守门阈值' in src_seg)
check('函数体含 _last_discard_results 赋值（尾部未被截断）',
      '_last_discard_results' in src_seg)

# ---- 2) 关键顺序断言：修正段在 _apply 调用之后 ----
i_apply = src_seg.find('_apply = self._apply_danger_guard')
i_fix = src_seg.find('r57.31')
check('判据修正位于 _apply 赋值之后', 0 < i_apply < i_fix,
      'apply@%d fix@%d' % (i_apply, i_fix))

# ---- 3) 类体直接子节点（防"方法误插进函数体"）----
bad = []
for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef):
        for item in node.body:
            if isinstance(item, ast.FunctionDef):
                pass
# 反向检查：有没有 FunctionDef 藏在 FunctionDef 里（说明误插）
nested = []


class V(ast.NodeVisitor):
    def __init__(self):
        self.stack = []

    def visit_FunctionDef(self, node):
        if self.stack:
            nested.append((self.stack[-1], node.name, node.lineno))
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()


V().visit(tree)
check('无方法嵌套在方法体内', not nested,
      str(nested[:3]) if nested else '')

print()
print('=' * 60)
if FAIL:
    print('结构断言 FAIL %d 项' % FAIL)
    sys.exit(1)
print('结构断言全部 PASS')
