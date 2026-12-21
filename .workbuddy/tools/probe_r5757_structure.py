# -*- coding: utf-8 -*-
"""r57.57 源码结构断言（py_compile 查不出的那类）。

★为什么要单独跑★ 项目踩过九次：方法被误插进另一个函数体中间时，
缩进仍然合法（类体同级 4 空格 / 函数体同级 8 空格都能通过 py_compile），
但宿主函数在此**提前结束**，其后的代码全变成不可达死代码。
本脚本断言：
  ① `_riichi_craft_window` / `_evaluate_riichi_core` 是**类体直接子节点**；
  ② 两个新常量 `RIICHI_CRAFT_TY` / `RIICHI_BIG_HAND_POT` 也是类体直接子节点；
  ③ 宿主函数体**仍然完整**（仍含其后的关键调用 —— 防"提前结束"）；
  ④ `_riichi_craft_window` 里 'ty' 的 append 受 `RIICHI_CRAFT_TY` 保护。
"""
import ast
import sys

# ★必须支持 argv[1]★ —— 变异体落在项目根、文件名不同，
# 硬编码文件名会让探针永远读原文件 ⇒ 变异体全部"存活"（假绿）。
SRC = sys.argv[1] if len(sys.argv) > 1 else '日麻记牌器增强版.py'


def strip_docstrings(node):
    """★必须剥离 docstring★ —— `ast.dump` 会把函数文档字符串一并 dump 出来，
    而 `_riichi_craft_window` 的 docstring 里就写着 "'min_tiles': int"。
    不剥离的话，"函数体仍含 min_tiles" 这条断言会**被自己的注释喂饱**，
    把"返回字典被截断"的变异体判成存活（r57.57 变异 M5 实测踩到）。
    """
    for n in ast.walk(node):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                          ast.ClassDef, ast.Module)):
            if (n.body and isinstance(n.body[0], ast.Expr)
                    and isinstance(n.body[0].value, ast.Constant)
                    and isinstance(n.body[0].value.value, str)):
                n.body = n.body[1:]


def main():
    src = open(SRC, 'r', encoding='utf-8').read()
    print('源: %s' % SRC)
    tree = ast.parse(src)
    strip_docstrings(tree)

    target = None
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            names = [b.name for b in node.body if isinstance(b, ast.FunctionDef)]
            if '_riichi_craft_window' in names:
                target = node
                break
    if target is None:
        print('FAIL 找不到含 _riichi_craft_window 的类')
        return 1

    fails = []
    fnames = [b.name for b in target.body if isinstance(b, ast.FunctionDef)]
    anames = [b.targets[0].id for b in target.body
              if isinstance(b, ast.Assign) and isinstance(b.targets[0], ast.Name)]

    def ck(name, cond, detail=''):
        print(('PASS ' if cond else 'FAIL ') + name + ('  ' + detail if detail else ''))
        if not cond:
            fails.append(name)

    ck('① _riichi_craft_window 是类体直接子节点', '_riichi_craft_window' in fnames)
    ck('① _evaluate_riichi_core 是类体直接子节点', '_evaluate_riichi_core' in fnames)
    ck('② RIICHI_CRAFT_TY 是类体直接子节点', 'RIICHI_CRAFT_TY' in anames)
    ck('② RIICHI_BIG_HAND_POT 是类体直接子节点', 'RIICHI_BIG_HAND_POT' in anames)

    craft = next(b for b in target.body
                 if isinstance(b, ast.FunctionDef) and b.name == '_riichi_craft_window')
    core = next(b for b in target.body
                if isinstance(b, ast.FunctionDef) and b.name == '_evaluate_riichi_core')
    ctxt = ast.dump(craft)
    ktxt = ast.dump(core)

    # ③ 宿主函数完整性：craft 后面的关键语句还在
    for key in ('_evaluate_big_yaku_strength', 'min_tiles', 'tiles_left'):
        ck('③ craft 函数体仍含 %s（没被提前截断）' % key, key in ctxt)
    # core 里 craft 窗口与 big_hand 守门都还在
    for key in ('_riichi_craft_window', '_craft_target', 'RIICHI_BIG_HAND_POT',
                'big_hand'):
        ck('③ core 函数体仍含 %s' % key, key in ktxt)

    # ④ 'ty' 的 append 受常量保护：源码切片里 append('ty') 的近邻必须出现常量名
    lines = src.split('\n')
    idx = None
    for i, ln in enumerate(lines):
        if "append('ty')" in ln:
            idx = i
            break
    if idx is None:
        ck("④ 找到 append('ty')", False)
    else:
        ck("④ 找到 append('ty')", True, '行 %d' % (idx + 1))
        window = '\n'.join(lines[max(0, idx - 6):idx + 1])
        ck('④ append(\'ty\') 受 RIICHI_CRAFT_TY 保护',
           'RIICHI_CRAFT_TY' in window)

    print('\n汇总: %d FAIL' % len(fails))
    if fails:
        print('FAILED:', fails)
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
