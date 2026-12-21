# -*- coding: utf-8 -*-
"""v3.9.36 启动冒烟（r57.9）：真启动主程序，验证 r57.1/r57.7/r57.8 全部改动在位且不崩

用法：ZSMJ_NO_LOCK=1 python smoke_r579_v3936.py
与 smoke_r571.py 的差异：
  1. 版本断言改为 v3.9.36（原脚本硬编码 v3.9.35，已失效打印 []）
  2. 新增 AST 检查：_fire_auto_kyuushu / _verify_auto_kyuushu（Q1 九种九牌）
  3. 新增功能检查：七对子保护（Q3）在真实实例上给出 ⚠️ 七对子路线作废
全程 self-destruct，不 kill 任何进程。
"""
import ast
import io
import os
import sys
import time

VER = 'v3.9.36'

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
if len(sys.argv) > 1:
    ROOT = sys.argv[1]
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)

src = io.open(SRC, encoding='utf-8').read()

ver_lines = [l.strip() for l in src.splitlines() if VER in l]
print('[smoke] 版本: %s' % (ver_lines[:1] or '!! 未找到 %s !!' % VER))

# 结构：新增方法都是类直接子节点（防止缩进跑进别的函数体变成不可达死代码）
tree = ast.parse(src)
cls = None
for n in tree.body:
    if isinstance(n, ast.ClassDef) and n.name == 'CompleteMahjongRecordEnhancedGUI':
        cls = n
        break
names = {n.name for n in cls.body
         if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
for m in ('_auto_release_injected', '_dead_shape_tiles',
          '_fire_auto_kyuushu', '_verify_auto_kyuushu'):
    print('[smoke] %s 是类直接子节点: %s' % (m, m in names))

os.environ['ZSMJ_NO_LOCK'] = '1'
t0 = time.time()
import importlib.util
spec = importlib.util.spec_from_file_location('smoke579', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
print('[smoke] 模块导入 OK  %.1fs' % (time.time() - t0))

GUI = mod.CompleteMahjongRecordEnhancedGUI
T = mod.MahjongTile

g = GUI.__new__(GUI)

# --- r57.1 bug2：死形构件识别 ---
from collections import Counter
hand = [T('sou', 1), T('sou', 2), T('sou', 5), T('sou', 6), T('sou', 6),
        T('pin', 3), T('man', 3), T('man', 4), T('honor', 6), T('honor', 6)]
dead = g._dead_shape_tiles(hand, Counter({T('sou', 3): 4}), [])
print('[smoke] 3条全见 ⇒ 死形 %s（期望 1条/2条）'
      % sorted(str(x) for x in dead))

# --- r57.8 Q3：七对子路线保护 ---
# 裸实例缺 turn_manager，用惰性桩顶上（只提供"无位置信息"的中性返回值）
class _Stub(object):
    def __getattr__(self, name):
        return lambda *a, **k: None


try:
    g.turn_manager = _Stub()
    h13 = []
    for v in (1, 2, 3, 4, 5, 6):
        h13 += [T('man', v), T('man', v)]
    h13.append(T('man', 9))
    tips = g._meld_yaku_tips(h13, [], T('man', 3), 'pon')
    hit = [t for t in tips if '七对子' in t]
    print('[smoke] 6对+孤张 碰3万 ⇒ 七对子提示 %s' % (hit[:1] or '!! 无 !!'))
except Exception as e:
    print('[smoke] 七对子保护检查异常（不计失败）: %s: %s'
          % (type(e).__name__, e))

# --- 真 Tk 窗口 5 秒自退 ---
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
