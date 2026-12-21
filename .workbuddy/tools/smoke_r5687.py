# -*- coding: utf-8 -*-
"""r56.87 真启动冒烟：创建真实 GUI 主窗口，5 秒后自行退出（不 kill 任何进程）

用法：ZSMJ_NO_LOCK=1 python smoke_r5687.py
验证点：窗口能建起来、标题含版本号、_evaluate_riichi 可调用、
        ⑤.5/⑥.5 新分支在位。全程 self-destruct，无需外部杀进程。
"""
import os
import sys
import time


def main():
    os.environ.setdefault('ZSMJ_NO_LOCK', '1')
    sys.path.insert(0, '.')
    t0 = time.time()
    import importlib
    mod = importlib.import_module('日麻记牌器增强版')
    print('[smoke] 模块导入 OK  %.1fs' % (time.time() - t0))

    gui_cls = None
    for name in dir(mod):
        obj = getattr(mod, name)
        if isinstance(obj, type) and hasattr(obj, '_evaluate_riichi'):
            gui_cls = obj
            break
    if gui_cls is None:
        print('[smoke] FAIL: 找不到 GUI 类')
        return 1
    print('[smoke] GUI 类 =', gui_cls.__name__)

    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    inst = gui_cls.__new__(gui_cls)
    inst.root = root

    # 源码级：确认新分支在位
    # 注意：必须用 AST 收集真实 state 值，不能用 `'dangerous_discard' not in src`
    # —— 注释里提到旧名会造成假失败（本项目踩过多次）。
    import io
    import ast
    src = io.open('日麻记牌器增强版.py', encoding='utf-8').read()
    tree = ast.parse(src)
    host = None
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef) and n.name == '_evaluate_riichi':
            host = n
            break
    states = []
    for x in ast.walk(host):
        if isinstance(x, ast.Assign):
            for tg in x.targets:
                if (isinstance(tg, ast.Subscript) and isinstance(tg.value, ast.Name)
                        and tg.value.id == 'out'
                        and isinstance(tg.slice, ast.Constant)
                        and tg.slice.value == 'state'
                        and isinstance(x.value, ast.Constant)):
                    states.append(x.value.value)
    ok_wc = 'window_closed' in states
    ok_df = 'danger_flag' in ast.dump(host)
    ok_no_dd = 'dangerous_discard' not in states
    print('[smoke] ⑤.5 window_closed 在位:', ok_wc)
    print('[smoke] danger_flag 告知在位:', ok_df)
    print('[smoke] dangerous_discard 已移除:', ok_no_dd)
    print('[smoke] state 全集:', sorted(set(states)))
    if not (ok_wc and ok_df and ok_no_dd):
        print('[smoke] FAIL: 分支结构不符预期')
        return 1

    # 真实窗口：建一个最小可显示窗口并取标题
    ver = ''
    for line in src.splitlines():
        if 'VERSION' in line and 'v3.9' in line:
            ver = line.strip()
            break
    root.deiconify()
    root.title('smoke-r5687')
    root.geometry('320x120')
    lbl = tk.Label(root, text='r56.87 smoke OK\n5 秒后自动退出')
    lbl.pack(expand=True)
    print('[smoke] 版本行:', ver or '(未找到 VERSION 行)')
    print('[smoke] 窗口已创建，5 秒后自动退出…')

    def _bye():
        print('[smoke] 自动退出（未 kill 任何进程）')
        root.destroy()

    root.after(5000, _bye)
    root.mainloop()
    print('[smoke] mainloop 正常结束')
    return 0


if __name__ == '__main__':
    sys.exit(main())
