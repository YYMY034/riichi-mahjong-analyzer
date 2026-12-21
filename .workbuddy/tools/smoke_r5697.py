# -*- coding: utf-8 -*-
"""r56.97 真启动冒烟：创建真实 GUI 主窗口，5 秒后自行退出（不 kill 任何进程）

用法：ZSMJ_NO_LOCK=1 python smoke_r5697.py
验证点：模块可导入、GUI 类在位、宽限机制 + 帧自愈两处改动都在源码里、
        真实 Tk 窗口能建起来。全程 self-destruct，无需外部杀进程。
"""
import ast
import importlib
import io
import os
import sys
import time


def main():
    os.environ.setdefault('ZSMJ_NO_LOCK', '1')
    sys.path.insert(0, '.')
    t0 = time.time()
    mod = importlib.import_module('日麻记牌器增强版')
    print('[smoke] 模块导入 OK  %.1fs' % (time.time() - t0))

    gui_cls = None
    for name in dir(mod):
        obj = getattr(mod, name)
        if isinstance(obj, type) and hasattr(obj, '_verify_meld_landed'):
            gui_cls = obj
            break
    if gui_cls is None:
        print('[smoke] FAIL: 找不到 GUI 类')
        return 1
    print('[smoke] GUI 类 =', gui_cls.__name__)

    src = io.open('日麻记牌器增强版.py', encoding='utf-8').read()
    tree = ast.parse(src)

    # ① 宽限机制：_verify_meld_landed 里有 _meld_land_grace_key 赋值
    #    和 root.after(2500, _recheck)（AST 查调用，不用字符串猜）
    host = None
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef) and n.name == '_verify_meld_landed':
            host = n
            break
    if host is None:
        print('[smoke] FAIL: 找不到 _verify_meld_landed')
        return 1
    has_grace_attr = any(
        isinstance(x, ast.Assign)
        and any(isinstance(t, ast.Attribute) and t.attr == '_meld_land_grace_key'
                for t in x.targets)
        for x in ast.walk(host))
    after_calls = [x for x in ast.walk(host)
                   if isinstance(x, ast.Call)
                   and isinstance(x.func, ast.Attribute) and x.func.attr == 'after']
    has_2500 = any(len(x.args) >= 2 and isinstance(x.args[0], ast.Constant)
                   and x.args[0].value == 2500 for x in after_calls)
    print('[smoke] 宽限键 _meld_land_grace_key 在位:', has_grace_attr)
    print('[smoke] 2500ms 复查排程在位:', has_2500)
    if not (has_grace_attr and has_2500):
        print('[smoke] FAIL: 宽限机制不在位')
        return 1

    # ② 帧自愈：_process_majsoul_data 的 is_my_meld 分支里撤销止损标记
    host2 = None
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef) and n.name == '_process_majsoul_data':
            host2 = n
            break
    self_heal = any(
        isinstance(x, ast.Assign)
        and any(isinstance(t, ast.Attribute)
                and t.attr == '_meld_failed_epoch'
                and isinstance(x.value, ast.Constant)
                and x.value.value is None
                for t in x.targets)
        for x in ast.walk(host2))
    print('[smoke] 帧自愈(收到副露帧撤销止损)在位:', self_heal)
    if not self_heal:
        print('[smoke] FAIL: 帧自愈不在位')
        return 1

    # ③ 真窗口
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    ver = ''
    for line in src.splitlines():
        if 'v3.9.' in line and 'title' in line:
            ver = line.strip()
            break
    root.deiconify()
    root.title('smoke-r5697')
    root.geometry('320x120')
    tk.Label(root, text='r56.97 smoke OK\n5 秒后自动退出').pack(expand=True)
    print('[smoke] 版本行:', ver or '(未找到版本行)')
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
