# -*- coding: utf-8 -*-
"""r57.61b 探针：守门漏判归因 `_guard_leak_reason`。

要修的病
--------
离线标定（`audit_danger_calibration.py`，444 局 / **5016 手**实际打牌）：

    Top1 危险度 >=8 的点 427 个
      其中 378 个（88.5%）**桌上存在 <8 的安全候选**，却仍让 >=8 的当 Top1
      这 378 手贡献 15 次放铳 = **全部放铳的 30%**
      剩余 49 个是"全部候选都 >=8"（无安全牌，合理）

守门 `_apply_danger_guard` 的判据是
    max(danger_score, 非立直对手最大危险度) >= 阈值 ⇒ 进 dead 组
只会**大于等于**记录值 ⇒ 档 8 一定 dead。它还能当 Top1，只能是
dead 段被下游层抬回来了 —— 与 r57.60（役可达性被向听硬约束推翻）同类。

本轮**只归因、不改顺序**：先分清是"保役豁免（有意）"、"全候选都超线（合理）"
还是"被下游层抬回（要修）"，再决定动不动。

断言分组
--------
  T1 结构（staticmethod 在类体直接子节点 / 调用点带 tag='GUARD' / 零改序）
  T2 三种归因各命中一次
  T3 优先级：保役豁免 > 全超线 > 下游抬回
  T4 守门生效时返回 None（不许误报）
  T5 口径一致：必须走 `_danger_of_result`（含非立直对手的 opp_danger）
  T6 边界（空表 / 阈值 0 / None / 非数字）
"""
import ast
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)

FAILS = []
PASSES = []
SRC = sys.argv[1] if len(sys.argv) > 1 else '日麻记牌器增强版.py'


def ok(name, cond, detail=''):
    if cond:
        PASSES.append(name)
        print('  PASS %s %s' % (name, detail))
    else:
        FAILS.append(name + ('  ' + detail if detail else ''))
        print('  FAIL %s %s' % (name, detail))


def strip_docstrings(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                node.body = node.body[1:]
    return tree


def R(d, opp=None):
    return {'danger_score': d, 'opp_danger': dict(opp or {}), 'tile': 'x%d' % d}


def main():
    os.chdir(ROOT)
    modname = os.path.basename(SRC)
    if modname.endswith('.py'):
        modname = modname[:-3]
    mod = importlib.import_module(modname)
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    f = GUI._guard_leak_reason

    print('=' * 76)
    print('r57.61b 守门漏判归因   源: %s' % SRC)
    print('=' * 76)

    # ---------------- T1 结构 ----------------
    print('\n=== T1 结构 ===')
    with open(os.path.join(ROOT, SRC), 'r', encoding='utf-8') as fh:
        src_text = fh.read()
    tree = strip_docstrings(ast.parse(src_text))
    _cls = None
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == 'CompleteMahjongRecordEnhancedGUI':
            _cls = node
            break
    ok('T1a 找到 GUI 类', _cls is not None)
    _direct = set()
    if _cls is not None:
        _direct = set(n.name for n in _cls.body
                      if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
    ok('T1b _guard_leak_reason 是类体直接子节点',
       '_guard_leak_reason' in _direct)

    # 是 staticmethod（守门同类设计：纯函数便于单测）
    _is_static = False
    if _cls is not None:
        for n in _cls.body:
            if isinstance(n, ast.FunctionDef) and n.name == '_guard_leak_reason':
                for dd in n.decorator_list:
                    if isinstance(dd, ast.Name) and dd.id == 'staticmethod':
                        _is_static = True
    ok('T1c 是 staticmethod（纯函数，与守门同口径）', _is_static)

    ok('T1d 调用点带 tag=\'GUARD\' 留痕', "tag='GUARD'" in src_text)
    ok('T1e 守门漏调用点仍带 tag=GUARD（锚定 _lk_rsn 行；r57.87 新增了第二处 GUARD 调用点）',
       "'downstream': '★被下游层抬回★'}.get(_lk_rsn, _lk_rsn))," + chr(10)
       + "                    tag='GUARD')" in src_text)
    # 【r58.9】豁免集从 `_yaku_keep_ids` 变成 `_guard_keep_ids`
    # （= 保役 ∪ 死待保听牌）。断言跟着改成"任意 `_*_keep_ids`"：
    # 这条断言本来要钉的是"调用点把**当前生效的豁免集**传进去了"，
    # 而不是某个具体变量名 —— 钉死名字会让每次扩豁免维度都假红一次
    # （纪律：断言要拿变量/结构当基准，别抄字面量）。
    import re as _re
    ok('T1e 调用点传了 _apply 与当前豁免集（r58.9 起 _guard_keep_ids）',
       _re.search(
           r'self\._guard_leak_reason\(\s*\n\s*results, _apply, riichi_now,'
           r'\s*_\w*keep_ids\)', src_text) is not None)

    # ★零改序★：函数体内不许出现 results 被写回
    _body_src = ''
    if _cls is not None:
        for n in _cls.body:
            if isinstance(n, ast.FunctionDef) and n.name == '_guard_leak_reason':
                _body_src = ast.unparse(n) if hasattr(ast, 'unparse') else ''
    ok('T1f ★零改序★（函数体不含 results[:] / results.sort / results.remove）',
       ('results[' not in _body_src.replace('results[0]', '')
        and 'results.sort' not in _body_src
        and 'results.remove' not in _body_src),
       '→ 检查是否偷偷改了顺序')

    # ---------------- T2 三种归因 ----------------
    print('\n=== T2 三种归因 ===')
    r_down = f([R(9), R(3), R(5)], 8)
    ok('T2a 有安全牌却仍打高危 ⇒ downstream',
       r_down is not None and r_down[0] == 'downstream', '→ %r' % (r_down,))
    ok('T2b 带回 Top1 危险度与最安全值',
       r_down == ('downstream', 9, 3), '→ %r' % (r_down,))

    r_all = f([R(9), R(8), R(10)], 8)
    ok('T2c 全部候选都超线 ⇒ alldead',
       r_all is not None and r_all[0] == 'alldead', '→ %r' % (r_all,))

    _keep = [R(9), R(3)]
    r_keep = f(_keep, 8, keep_ids={id(_keep[0])})
    ok('T2d Top1 在保役豁免集里 ⇒ keep',
       r_keep is not None and r_keep[0] == 'keep', '→ %r' % (r_keep,))

    # ---------------- T3 优先级 ----------------
    print('\n=== T3 优先级（保住"有意为之"的分类，别把它当 bug 报）===')
    _k2 = [R(9), R(8)]      # 既在 keep_ids 里，又全部超线
    r_both = f(_k2, 8, keep_ids={id(_k2[0])})
    ok('T3a keep 优先于 alldead（在豁免集里且全超线 ⇒ keep）',
       r_both is not None and r_both[0] == 'keep', '→ %r' % (r_both,))

    # 豁免集里但不是 Top1 ⇒ 不该被当成 keep
    _k3 = [R(9), R(3)]
    r_not_top = f(_k3, 8, keep_ids={id(_k3[1])})
    ok('T3b Top1 不在豁免集 ⇒ 仍然报 downstream（豁免只管被豁免那张）',
       r_not_top is not None and r_not_top[0] == 'downstream',
       '→ %r' % (r_not_top,))

    # ---------------- T4 不许误报 ----------------
    print('\n=== T4 守门生效时不许误报 ===')
    ok('T4a Top1 低于阈值 ⇒ None', f([R(3), R(9)], 8) is None)
    ok('T4b Top1 恰好等于阈值 ⇒ 报警（守门判据是 >=）',
       f([R(8), R(2)], 8) is not None)
    ok('T4c 阈值 0（守门未启用）⇒ None', f([R(9), R(3)], 0) is None)
    ok('T4d 阈值 None ⇒ None', f([R(9), R(3)], None) is None)
    ok('T4e 表为空 ⇒ None', f([], 8) is None)
    ok('T4f 表为 None ⇒ None', f(None, 8) is None)
    # 阈值 0 其实被第一条 `not threshold` 拦掉了（`not 0` 为真）⇒ `thr <= 0`
    # 真正负责的是这两种：负阈值、以及被 `int()` 截断成 0 的小数阈值。
    # 这两条是 M09 变异（删掉 `thr <= 0`）唯一能杀死的地方。
    ok('T4g 负阈值（配置写错）⇒ None，不许报警',
       f([R(9), R(3)], -1) is None)
    ok('T4h 防御性：阈值 0.4 被 int() 截断成 0 ⇒ None（守门实际未启用）',
       f([R(9), R(3)], 0.4) is None)

    # ---------------- T5 口径一致 ----------------
    print('\n=== T5 口径必须与守门一致（含非立直对手 opp_danger）===')
    # danger_score 只有 2，但非立直对手给出 9 ⇒ 守门看到 9
    r_opp = f([R(2, {'S': 9}), R(1)], 8)
    ok('T5a danger_score=2 但 opp_danger=9 ⇒ 按 9 报漏',
       r_opp is not None and r_opp[1] == 9, '→ %r' % (r_opp,))
    # 该对手立直了 ⇒ 由 danger_score 计，opp_danger 不重复计入
    r_opp2 = f([R(2, {'S': 9}), R(1)], 8, riichi_now=('S',))
    ok('T5b 该对手已立直 ⇒ opp_danger 不再计入（回到 2 ⇒ 不报）',
       r_opp2 is None, '→ %r' % (r_opp2,))

    # ---------------- T6 边界 ----------------
    print('\n=== T6 边界 ===')
    ok('T6a 阈值是非数字字符串 ⇒ None', f([R(9), R(3)], 'abc') is None)
    ok('T6b 只有 1 个候选且超线 ⇒ alldead（不是 downstream）',
       (lambda x: x is not None and x[0] == 'alldead')(f([R(9)], 8)),
       '→ %r' % (f([R(9)], 8),))
    ok('T6c danger_score 缺失按 0 处理（不崩）',
       f([{'opp_danger': {}}, R(2)], 8) is None)

    print('\n' + '=' * 76)
    print('汇总：PASS %d / FAIL %d' % (len(PASSES), len(FAILS)))
    if FAILS:
        for x in FAILS:
            print('  FAILED: %s' % x)
        print('=' * 76)
        sys.exit(1)
    print('全部通过')
    print('=' * 76)


if __name__ == '__main__':
    main()
