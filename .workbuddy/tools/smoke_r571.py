# -*- coding: utf-8 -*-
"""r57.1 冒烟：真启动主程序，验证三项修复在位且不崩"""
import ast
import io
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
if len(sys.argv) > 1:
    ROOT = sys.argv[1]
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)

src = io.open(SRC, encoding='utf-8').read()

print('[smoke] 版本: %s' % [l.strip() for l in src.splitlines()
                            if 'v3.9.35' in l][:1])

# 结构：新增方法都是类直接子节点
tree = ast.parse(src)
cls = None
for n in tree.body:
    if isinstance(n, ast.ClassDef) and n.name == 'CompleteMahjongRecordEnhancedGUI':
        cls = n
        break
names = {n.name for n in cls.body
         if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
print('[smoke] _auto_release_injected 是类直接子节点: %s'
      % ('_auto_release_injected' in names))
print('[smoke] _dead_shape_tiles 是类直接子节点: %s'
      % ('_dead_shape_tiles' in names))

os.environ['ZSMJ_NO_LOCK'] = '1'
t0 = time.time()
import importlib.util
spec = importlib.util.spec_from_file_location('smoke571', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
print('[smoke] 模块导入 OK  %.1fs' % (time.time() - t0))

GUI = mod.CompleteMahjongRecordEnhancedGUI
T = mod.MahjongTile

g = GUI.__new__(GUI)
hand = [T('sou', 1), T('sou', 2), T('sou', 5), T('sou', 6), T('sou', 6),
        T('pin', 3), T('man', 3), T('man', 4), T('honor', 6), T('honor', 6)]
from collections import Counter
dead = g._dead_shape_tiles(hand, Counter({T('sou', 3): 4}), [])
print('[smoke] 3条全见 ⇒ 死形 %s（期望 1条/2条）'
      % sorted(str(x) for x in dead))

# 真 Tk 窗口 5 秒自退
print('[smoke] 启动真 Tk 窗口（5 秒后自退）...')
try:
    app = GUI()
    app.root.after(5000, app.root.destroy)
    app.root.mainloop()
    print('[smoke] 真启动 OK（未崩溃）')
except Exception as e:
    print('[smoke] 真启动失败: %s: %s' % (type(e).__name__, e))
    sys.exit(1)

print('[smoke] OK')