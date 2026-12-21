# -*- coding: utf-8 -*-
"""r58.81 探针：心跳埋点必须真能输出，且关窗流程有分段标记。

背景（2026-11-10 用户："为啥打几把就自己退出了呢"）：
  crash_log.txt 当天**一条崩溃记录都没有**，auto_debug 里有 6 次正常关窗
  记录、另有 3 次退出**连 EXIT 都没写** ⇒ 不是 Python 异常。
  需要独立于 UI 的存活信号来分辨"进程被杀 / 窗口关闭 / 主循环卡死"。
"""
import ast
import io
import os
import re
import sys
import time

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
SRC = os.path.join(ROOT, "日麻记牌器增强版.py")
P = 0
F = 0


def chk(name, cond, detail=""):
    global P, F
    if cond:
        P += 1
        print("  [PASS] " + name + (("  " + detail) if detail else ""))
    else:
        F += 1
        print("  [FAIL] " + name + (("  " + detail) if detail else ""))


src = io.open(SRC, encoding="utf-8", errors="replace").read()

print("[A] 静态")
chk("A1 常量 HEARTBEAT_ON", "HEARTBEAT_ON = os.environ.get(" in src)
chk("A2 常量 HEARTBEAT_SEC", "HEARTBEAT_SEC = int(os.environ.get(" in src)
chk("A3 _start_heartbeat 方法存在", "def _start_heartbeat(self):" in src)
chk("A4 用独立线程（daemon）", "daemon=True" in src and "name='hb'" in src)
chk("A5 在 patrol 之后启动", "_start_heartbeat()" in src)
chk("A6 关窗有 CLOSE_1", "[CLOSE_1] 收到关窗请求" in src)
chk("A7 关窗有 CLOSE_2", "[CLOSE_2] 存盘完成" in src)

# AST 级检查：去掉 docstring 后，函数体里不许出现 root.after
tree = ast.parse(src)
hb = None
for n in ast.walk(tree):
    if isinstance(n, ast.FunctionDef) and n.name == "_start_heartbeat":
        hb = n
        break
chk("A8 找到 _start_heartbeat 函数体", hb is not None)
if hb is not None:
    stmts = list(hb.body)
    # 丢掉 docstring
    if (stmts and isinstance(stmts[0], ast.Expr)
            and isinstance(getattr(stmts[0], "value", None), ast.Constant)
            and isinstance(stmts[0].value.value, str)):
        stmts = stmts[1:]
    parts = []
    for st in stmts:
        seg = ast.get_source_segment(src, st)
        if seg:
            parts.append(seg)
    code_src = "\n".join(parts)
    chk("A8a 函数体（去 docstring）不用 root.after",
        "root.after" not in code_src,
        "否则主循环卡死时心跳也停，失去诊断意义")
    chk("A8b 函数体里用了 threading.Thread", "_th.Thread" in code_src)

print("[B] 行为：真跑一次心跳线程")
import importlib.util
spec = importlib.util.spec_from_file_location("mjmod", SRC)
m = importlib.util.module_from_spec(spec)
sys.modules["mjmod"] = m
spec.loader.exec_module(m)
C = m.CompleteMahjongRecordEnhancedGUI

outs = []
m.auto_diag = lambda msg, tag=None: outs.append((tag, msg))
m.HEARTBEAT_SEC = 5

obj = C.__new__(C)
C._start_heartbeat(obj)
time.sleep(0.3)
started = [o for o in outs if "心跳已启动" in o[1]]
chk("B1 启动时有一行『心跳已启动』", len(started) == 1, str(started[:1]))

time.sleep(6.2)
beats = [o for o in outs if "[ALIVE] pid=" in o[1]]
chk("B2 6 秒内至少 1 条跳动", len(beats) >= 1, "实际 %d 条" % len(beats))
if beats:
    b = beats[0][1]
    pat = r"\[ALIVE\] pid=\d+ n=\d+ uptime=\d+s stage=\S+ timer=\S+"
    chk("B3 格式正确", re.search(pat, b) is not None, b[:80])

print("[C] 幂等")
before = len(outs)
C._start_heartbeat(obj)
time.sleep(0.2)
dup = [o for o in outs[before:] if "心跳已启动" in o[1]]
chk("C1 第二次调用不起新线程", len(dup) == 0, "多出 %d 条" % len(dup))

print("[D] 开关关闭")
m.HEARTBEAT_ON = False
outs2 = []
m.auto_diag = lambda msg, tag=None: outs2.append((tag, msg))
obj2 = C.__new__(C)
C._start_heartbeat(obj2)
time.sleep(0.2)
chk("D1 开关=0 无输出", len(outs2) == 0, "实际 %d 条" % len(outs2))

print("-" * 60)
print("PASS=%d FAIL=%d" % (P, F))
sys.exit(1 if F else 0)
