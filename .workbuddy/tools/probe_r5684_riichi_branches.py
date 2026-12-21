# -*- coding: utf-8 -*-
"""r56.84 探针：_evaluate_riichi 分支顺序 + (state, verdict) 全集 AST 审计

用户问题："日志里有个对局，上面说无役快做立直，下面说愚型听牌要谨慎，然后就不立直了"
关键疑点：auto_debug 日志里有 8 次 `裁决 ⚠️谨慎（state=ok）`，
而当前源码 _evaluate_riichi 的 verdict 全部是 '⚠️谨慎立直'（带"立直"两字）。

本探针用 AST 静态列出：
  ① 所有 if 守卫的执行顺序（谁先 return）
  ② 每个分支写入的 (state, verdict) 对
  ③ '⚠️谨慎'（裸，无"立直"）是否可能被写出
  ④ 'bad_shape' 分支的相对位置（在 noyaku 之前还是之后）
"""
import ast
import io
import sys

SRC = '日麻记牌器增强版.py'


def load_fn(path, name):
    tree = ast.parse(io.open(path, encoding='utf-8').read())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    return None


def const_str(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def main():
    fn = load_fn(SRC, '_evaluate_riichi')
    if fn is None:
        print('FATAL: 找不到 _evaluate_riichi')
        return 1

    # 收集顺序执行的 if 守卫（函数体顶层，逐个 return）
    seq = []
    for st in fn.body:
        if isinstance(st, ast.If):
            guard = ast.unparse(st.test)
            states, verdicts = [], []
            # 在该 if 块内（含嵌套）找 out['state'] / out['verdict'] 赋值
            for sub in ast.walk(st):
                if isinstance(sub, ast.Assign):
                    for t in sub.targets:
                        if (isinstance(t, ast.Subscript)
                                and isinstance(t.value, ast.Name)
                                and t.value.id == 'out'):
                            key = const_str(t.slice)
                            val = const_str(sub.value)
                            if val is None and isinstance(sub.value, ast.JoinedStr):
                                val = '<f-string: %s>' % ast.unparse(sub.value)[:60]
                            if key == 'state':
                                states.append(val)
                            elif key == 'verdict':
                                verdicts.append(val)
            # return 只在该 if 的直接 body 里算"短路分支"
            short = any(isinstance(s, ast.Return) for s in st.body)
            seq.append((guard, states, verdicts, short))
        elif isinstance(st, ast.Assign):
            pass
        elif isinstance(st, ast.FunctionDef):
            # 嵌套 def（如 _riichi_yaku_text）不参与分支顺序
            pass

    print('=== _evaluate_riichi 顶层 if 守卫顺序（共 %d 个）===' % len(seq))
    for i, (g, st, vd, short) in enumerate(seq, 1):
        print('%2d. %s' % (i, g[:88]))
        print('     写入 state=%s  verdict=%s  短路return=%s'
              % (st or '-', vd or '-', short))
    print()

    # ① 是否有裸 '⚠️谨慎'（无"立直"）
    all_v = []
    for _, _, vd, _ in seq:
        all_v += [v for v in vd if v]
    bare = [v for v in all_v if v.startswith('⚠') and '立直' not in v]
    print('① 裸 ⚠️  verdict（无"立直"字样）：%s'
          % (bare if bare else '无 —— 源码不可能写出'))

    # ② state='ok' 时配的 verdict
    ok_v = []
    for _, st, vd, _ in seq:
        if 'ok' in (st or []) :
            ok_v += [v for v in vd if v]
    print("② state='ok' 时配的 verdict：%s" % (ok_v or '（该分支未同写 verdict）'))

    # ③ bad_shape 在 noyaku 之前还是之后
    order = {}
    for i, (g, st, vd, short) in enumerate(seq, 1):
        for s in (st or []):
            order.setdefault(s, i)
    keys = ['noyaku', 'bad_shape']
    if all(k in order for k in keys):
        rel = '之前' if order['noyaku'] < order['bad_shape'] else '之后'
        print('③ noyaku(⑥无役→✅) 位于 bad_shape(⑨愚形→⚠️) 的 %s '
              '（第%d个 vs 第%d个 if）'
              % (rel, order['noyaku'], order['bad_shape']))
    print()

    # ④ noyaku 与 bad_shape 是否互斥
    n_guard = [g for g, st, _, _ in seq if 'noyaku' in (st or [])]
    b_guard = [g for g, st, _, _ in seq if 'bad_shape' in (st or [])]
    print('④ noyaku 守卫：%s' % (n_guard[0][:80] if n_guard else '?'))
    print('   bad_shape 守卫：%s' % (b_guard[0][:80] if b_guard else '?'))
    if n_guard and b_guard and order.get('noyaku', 99) < order.get('bad_shape', 0):
        print('   ⇒ noyaku 先 return ⇒ 同一手牌两者互斥，永远只有一条文案')

    return 0


if __name__ == '__main__':
    sys.exit(main())
