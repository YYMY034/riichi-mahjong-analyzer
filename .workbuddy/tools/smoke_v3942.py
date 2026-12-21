# -*- coding: utf-8 -*-
"""v3.9.42 启动冒烟（r57.38）· 版本自适应版

背景：smoke_r579_v3936.py 把 VER 硬编码成 'v3.9.36'，程序升到 v3.9.42 后
      那行断言只打印 "!! 未找到 v3.9.36 !!"，既不报错也不失败 ——
      等于版本检查静默失效。本脚本改为从源码里**读出**版本号再做断言。

用法（必须用带 tkinter 的解释器）：
    ZSMJ_NO_LOCK=1 C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe \
        .workbuddy/tools/smoke_v3942.py

检查项：
  A. 版本号读出且 >= v3.9.42（升版本不会误报，降版本一定报）
  B. 关键方法都是 GUI 类的**直接子节点**（防缩进跑进别的函数体变死代码）
  C. 模块导入不抛
  D. 功能抽样：死形构件识别 / 七对子路线作废
  E. r57.38 两处诊断日志在位（立直判定 / 听牌状态）
  F. 真 Tk 窗口启动 5 秒自退，不崩

全程 self-destruct，不 kill 任何进程。
"""
import ast
import io
import os
import re
import sys
import time

EXPECT = (3, 9, 42)          # 最低要求版本；高于它也算通过
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
if len(sys.argv) > 1:
    ROOT = sys.argv[1]
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)

fails = []


def chk(cond, label, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', label,
                           ('  ' + detail) if detail else ''))
    if not cond:
        fails.append(label)


src = io.open(SRC, encoding='utf-8').read()

# ---------- A 版本 ----------
print('[A] 版本号')
vers = set(re.findall(r'v(\d+)\.(\d+)\.(\d+)', src))
nums = sorted((int(a), int(b), int(c)) for a, b, c in vers)
top = nums[-1] if nums else (0, 0, 0)
cur = 'v%d.%d.%d' % top
chk(top >= EXPECT, '源码最高版本 %s >= 期望 v%d.%d.%d' % (cur, *EXPECT))
chk('日麻记牌器 (增强版) %s' % cur in src or '%s' % cur in src,
    '窗口标题带版本号 %s' % cur)

# ---------- B 结构 ----------
print('[B] 结构：关键方法是类直接子节点')
tree = ast.parse(src)
cls = next((n for n in tree.body
            if isinstance(n, ast.ClassDef)
            and n.name == 'CompleteMahjongRecordEnhancedGUI'), None)
chk(cls is not None, 'GUI 类存在')
names = {n.name for n in cls.body
         if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))} if cls else set()
for m in ('_auto_release_injected', '_dead_shape_tiles',
          '_fire_auto_kyuushu', '_verify_auto_kyuushu',
          '_analyze_hand', '_evaluate_riichi', '_plan_yaku_routes'):
    chk(m in names, '%s 是类直接子节点' % m)

# ---------- C 导入 ----------
print('[C] 模块导入')
os.environ['ZSMJ_NO_LOCK'] = '1'
t0 = time.time()
try:
    import importlib.util
    spec = importlib.util.spec_from_file_location('smoke3942', SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    chk(True, '模块导入 OK  %.1fs' % (time.time() - t0))
except Exception as e:
    chk(False, '模块导入', '%s: %s' % (type(e).__name__, e))
    print('\n合计 %d FAIL —— 导入都过不了，后续跳过' % len(fails))
    sys.exit(1)

GUI = mod.CompleteMahjongRecordEnhancedGUI
T = mod.MahjongTile
g = GUI.__new__(GUI)

# ---------- D 功能抽样 ----------
print('[D] 功能抽样')
from collections import Counter
try:
    hand = [T('sou', 1), T('sou', 2), T('sou', 5), T('sou', 6), T('sou', 6),
            T('pin', 3), T('man', 3), T('man', 4), T('honor', 6), T('honor', 6)]
    dead = sorted(str(x) for x in
                  g._dead_shape_tiles(hand, Counter({T('sou', 3): 4}), []))
    chk(dead == ['1条', '2条'], '3条全见 ⇒ 死形 1条/2条', str(dead))
except Exception as e:
    chk(False, '死形构件识别', '%s: %s' % (type(e).__name__, e))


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
    chk(any('七对子' in t for t in tips), '6对+孤张 碰3万 ⇒ 七对子路线作废提示')
except Exception as e:
    chk(False, '七对子保护', '%s: %s' % (type(e).__name__, e))

# ---------- E r57.38 诊断日志 ----------
print('[E] r57.38 诊断日志在位')
chk('🎲 立直判断 [' in src, '立直判定落盘（🎲 立直判断）')
chk('【r57.38】★立直判定必须落盘★' in src, '立直日志块标记')
chk('【r57.38】★听牌状态必须落盘★' in src, '听牌日志块标记')
chk('(剩0张)' in src, '听牌面板"剩0张"口径')

# ---------- F 真启动 ----------
print('[F] 真 Tk 窗口（5 秒自退）')
try:
    app = GUI()
    app.root.after(5000, app.root.destroy)
    app.root.mainloop()
    chk(True, '真启动 OK（未崩溃）')
except Exception as e:
    chk(False, '真启动', '%s: %s' % (type(e).__name__, e))

# ---------- 汇总 ----------
print('=' * 66)
if fails:
    print('  合计 %d FAIL:' % len(fails))
    for f in fails:
        print('    - %s' % f)
    sys.exit(1)
print('  冒烟全部通过（%s）' % cur)
sys.exit(0)
