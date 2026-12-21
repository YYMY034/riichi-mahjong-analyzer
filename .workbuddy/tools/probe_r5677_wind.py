#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""r56.77 / P1 探针：风位标签（庄家轮转）正确性。

走 argv[1] 加载源码（变异体可测）。断言分五组：

  A. 源码结构（静态）
     A1 `_seat_wind_cn` 方法存在且是类体直接子节点（AST）
     A2 生产代码里**不再有** `{0:'东',1:'南',2:'西',3:'北'}` 固定表
     A3 全部风位调用点都走 `_seat_wind_cn`（无残留 `pos_names.get`）
     A4 `_seat_wind_cn` 真被调用（AST 统计调用点，>=5）
     A5 `_absorb_dealer_seat` 存在且是类体直接子节点（AST）
     A6 new_round 分支真的调用了 `_absorb_dealer_seat`
     A7 `_absorb_dealer_seat` 内部有 `self._dealer_seat =` 赋值（AST）
     A8 `_absorb_dealer_seat` 显式排除 bool（dealer=True 不能当座位 1）

  B. 轮转公式正确性 —— ★每条都必须有区分度★
     B1 dealer=0 ⇒ 东南西北
     B2 dealer=1 ⇒ 座位0=北/1=东/2=南/3=西   ← 区分 ± 公式的关键样本
     B3 完备性：每个 dealer 下四家风位互不相同且恰为东南西北
     B4 领域硬规则：**庄家座位恒为"东"**（麻将定义，任何反了的公式都过不了）
     B5 与**拦截器生产代码里的另一份独立实现**对照（16 组合全一致）

  C. 降级路径（拿不到 dealer 时不许瞎编）
     C1 dealer=None ⇒ 回落 turn_manager 绝对方位
     C2 dealer=None 且 turn_manager 也不可用 ⇒ 回落相对方位（不是风位）
     C3 非法 seat（-1/99/None/'x'）⇒ 返回字符串，绝不抛异常
     C3b seat=99 ⇒ 'P99'

  D. 行为测试（真实 GUI 实例上）
     D1 真实实例设 dealer=1 ⇒ 座位0 得"北"（区分度样本）
     D2 真实实例把 dealer 清掉 ⇒ 不抛异常，返回字符串
     D3 真实实例 seat=99 ⇒ 'P99'

  E. 庄家落盘链（★杀"落盘被摘掉"变异的唯一入口★）
     E1 `_absorb_dealer_seat({'dealer':2})` ⇒ _dealer_seat == 2
     E2 越界值 {'dealer':9} ⇒ _dealer_seat is None
     E3 缺 key {} ⇒ _dealer_seat is None
     E4 上一局有值、本局缺 ⇒ 必须被清成 None（不许沿用上一局）
     E5 {'dealer':True} ⇒ None（bool 不是合法座位号）
     E6 端到端：落盘后 `_seat_wind_cn` 用的是新庄家
"""
import os
import sys
import ast
import re as _re
import importlib.util

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
SRC = os.path.join(ROOT, "日麻记牌器增强版.py")
INTERCEPTOR = os.path.join(ROOT, "majsoul_interceptor.py")
target = sys.argv[1] if len(sys.argv) > 1 else SRC

FAILS = []
NPASS = 0


def ck(name, cond, detail=""):
    global NPASS
    if cond:
        NPASS += 1
        print("PASS %s" % name)
    else:
        FAILS.append(name)
        print("FAIL %s  %s" % (name, detail))


# ---------------------------------------------------------------- A 静态
src = open(target, 'r', encoding='utf-8').read()
tree = ast.parse(src)

cls = None
for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef) and node.name == 'CompleteMahjongRecordEnhancedGUI':
        cls = node
        break


def class_method(c, name):
    """取类体直接子节点里的方法（8 空格缩进误插进函数体的形态查不出来）。"""
    if c is None:
        return None
    for b in c.body:
        if isinstance(b, ast.FunctionDef) and b.name == name:
            return b
    return None


# A1 方法是类体直接子节点
meth = class_method(cls, '_seat_wind_cn')
ck("A1 _seat_wind_cn 是类体直接子节点", meth is not None)

# A2 "座位→风位"语境的固定表已彻底消失。
#    ★两个坑：
#    ① 源码里还有**同形但语义不同**的固定表 —— 那是**场风 chang**
#       （0=东场/1=南场/2=西场/3=北场），是**正确的**，不能改。
#    ② 文档字符串里**引用了旧代码的写法**（"旧代码三处硬编码固定表 {...}"），
#       那只是说明文字，不是可执行代码 ⇒ 必须先剥掉 docstring/注释再查。
def _strip_docstrings_and_comments(text, tree_):
    """返回"剥掉 docstring 与注释"的源码文本（逐行替换成空白，保持行号）。"""
    lines = text.split("\n")
    kill = set()
    for node in ast.walk(tree_):
        if isinstance(node, (ast.Module, ast.ClassDef,
                             ast.FunctionDef, ast.AsyncFunctionDef)):
            ds = ast.get_docstring(node, clean=False)
            if ds is None:
                continue
            first = node.body[0]
            end = getattr(first, 'end_lineno', first.lineno)
            for ln in range(first.lineno, end + 1):
                kill.add(ln)
    for node in ast.walk(tree_):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                kill.add(ln)
    out = []
    for i, ln in enumerate(lines, 1):
        if i in kill:
            out.append("")
            continue
        q = None
        cut = None
        for j, ch in enumerate(ln):
            if q:
                if ch == q and (j == 0 or ln[j - 1] != "\\"):
                    q = None
            elif ch in "'\"":
                q = ch
            elif ch == "#":
                cut = j
                break
        out.append(ln[:cut] if cut is not None else ln)
    return "\n".join(out)


code_only = _strip_docstrings_and_comments(src, tree)
_seat_fixed = 0
_sf_detail = []
for _m in _re.finditer(
        r"\{0:\s*'东',\s*1:\s*'南',\s*2:\s*'西',\s*3:\s*'北'\}", code_only):
    _ctx = code_only[max(0, _m.start() - 260):_m.end() + 120]
    if _re.search(r"chang|场风|round_wind", _ctx):
        continue
    _seat_fixed += 1
    _sf_detail.append(_ctx[-160:].replace("\n", " | "))
ck("A2 座位→风位 固定表已清零（场风 chang 表 / 文档字符串不在其列）",
   _seat_fixed == 0, "残留 %d 处: %s" % (_seat_fixed, _sf_detail[:2]))

# A3 无残留 pos_names.get 调用
n_pn = src.count("pos_names.get(seat")
ck("A3 无残留 pos_names.get(seat 调用", n_pn == 0, "残留 %d 处" % n_pn)

# A4 真被调用（AST 统计调用点）
n_call = sum(1 for node in ast.walk(tree)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and node.func.attr == '_seat_wind_cn')
ck("A4 _seat_wind_cn 有 >=5 处真实调用点", n_call >= 5, "实际 %d 处" % n_call)

# A5 落盘方法存在且是类体直接子节点
am = class_method(cls, '_absorb_dealer_seat')
ck("A5 _absorb_dealer_seat 是类体直接子节点", am is not None)

# A6 new_round 分支真的调用了它
n_abs_call = sum(1 for node in ast.walk(tree)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                 and node.func.attr == '_absorb_dealer_seat')
ck("A6 new_round 路径调用了 _absorb_dealer_seat", n_abs_call >= 1,
   "实际 %d 处" % n_abs_call)

# A7 落盘方法内部有 `self._dealer_seat =` 赋值
_a7_ok = False
_a7_detail = ""
if am is not None:
    for node in ast.walk(am):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if (isinstance(tgt, ast.Attribute)
                        and tgt.attr == '_dealer_seat'):
                    _a7_ok = True
                    _a7_detail = "L%d" % node.lineno
ck("A7 _absorb_dealer_seat 内部有 self._dealer_seat 赋值", _a7_ok, _a7_detail)

# A8 显式排除 bool（dealer=True 会被当成座位 1 ⇒ 静默错风位）
_a8_ok = False
if am is not None:
    _am_src = ast.get_source_segment(src, am) or ""
    _a8_ok = bool(_re.search(r"not\s+isinstance\([^)]*bool\)", _am_src))
ck("A8 _absorb_dealer_seat 显式排除 bool", _a8_ok)

# ---------------------------------------------------------------- 导入
# ★★ 加载路径纪律：target != SRC 时**只**加载变异体，
#    绝不 import 原始模块（否则行为断言测的是未变异源码）。
sys.path.insert(0, ROOT)
if target == SRC:
    import 日麻记牌器增强版 as APP
else:
    spec = importlib.util.spec_from_file_location("mutil_r5677", target)
    APP = importlib.util.module_from_spec(spec)
    sys.modules["mutil_r5677"] = APP
    spec.loader.exec_module(APP)
APP.auto_diag = lambda msg, tag='AUTO': None

POS = ('东', '南', '西', '北')


class _FakeTM:
    """最小 turn_manager 替身：player_wind 决定绝对方位映射。"""
    def __init__(self, player_wind='东'):
        self.player_wind = player_wind
        self.wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        self._map = {
            '东': {'self': 'east', 'next': 'south', 'opposite': 'west', 'prev': 'north'},
            '南': {'self': 'south', 'next': 'west', 'opposite': 'north', 'prev': 'east'},
            '西': {'self': 'west', 'next': 'north', 'opposite': 'east', 'prev': 'south'},
            '北': {'self': 'north', 'next': 'east', 'opposite': 'south', 'prev': 'west'},
        }

    def get_my_position(self):
        return self._map[self.player_wind]['self']

    def get_relative_positions(self):
        return self._map[self.player_wind]


def mk_app(player_wind='东', dealer=None, my_seat=0):
    """造一个只带必要属性的轻量壳（不建 GUI）。"""
    class _A:
        pass
    a = _A()
    a.turn_manager = _FakeTM(player_wind)
    a._dealer_seat = dealer
    a._get_my_abs_seat_num = lambda: my_seat
    a._build_abs_to_relative_seat_map = \
        APP.CompleteMahjongRecordEnhancedGUI._build_abs_to_relative_seat_map.__get__(a)
    a._seat_wind_cn = APP.CompleteMahjongRecordEnhancedGUI._seat_wind_cn.__get__(a)
    a._rel_pos_cn_for_abs_seat = \
        APP.CompleteMahjongRecordEnhancedGUI._rel_pos_cn_for_abs_seat.__get__(a)
    a._absorb_dealer_seat = \
        APP.CompleteMahjongRecordEnhancedGUI._absorb_dealer_seat.__get__(a)
    a.player_count = 4
    a.is_sanma = False
    return a


# ---------------------------------------------------------------- B 公式
# ★★ 区分度纪律：dealer=0 和 dealer=2 都**无法区分** (seat-dealer) 与 (seat+dealer)
#    （dealer=0 时相同；dealer=2 时 2 ≡ -2 mod 4 也相同）。
#    ⇒ 区分 ± 的关键样本是 **dealer=1 或 dealer=3**。上一版探针 B1/B2/B3
#    恰好全落在等价区，M1 变异因此存活。**B2 改用 dealer=1。**

# B1 dealer=0 ⇒ 座位0=东,1=南,2=西,3=北
a = mk_app(dealer=0)
got = tuple(a._seat_wind_cn(s) for s in range(4))
ck("B1 dealer=0 ⇒ 东南西北", got == POS, "实际 %s" % (got,))

# B2 dealer=1 ⇒ (seat-1)%4 ⇒ 座位0=北/1=东/2=南/3=西
#    ★这是唯一能杀死 M1（公式反成 seat+dealer）的样本。
a = mk_app(dealer=1, my_seat=0)
g = tuple(a._seat_wind_cn(s) for s in range(4))
ck("B2 dealer=1 ⇒ 北东南西（区分 ± 公式的关键样本）",
   g == ('北', '东', '南', '西'), "实际 %s" % (g,))

# B3 完备性：每个 dealer 下四家风位互不相同且恰为东南西北
allok = True
detail = []
for d in range(4):
    a = mk_app(dealer=d)
    gs = tuple(a._seat_wind_cn(s) for s in range(4))
    if sorted(gs) != sorted(POS):
        allok = False
        detail.append("d=%d %s" % (d, gs))
ck("B3 4×4 组合完备（每 dealer 四家恰为东南西北）", allok, "; ".join(detail))

# B4 **领域硬规则**：庄家座位恒为"东"。
#    这是麻将定义级的硬规则（庄家起手 14 张、坐庄位），与实现无关。
#    ⇒ 任何把公式写反的变异都过不了这一条（dealer=1/3 时 ± 不等价）。
hard_ok = True
hdetail = []
for d in range(4):
    a = mk_app(dealer=d)
    g = a._seat_wind_cn(d)
    if g != '东':
        hard_ok = False
        hdetail.append("dealer=%d ⇒ %r（应为东）" % (d, g))
ck("B4 领域硬规则：庄家座位恒为东", hard_ok, "; ".join(hdetail))

# B5 与**拦截器生产代码里的另一份独立实现**对照。
#    ★★ 基准不能来自探针自己内联的公式 —— 那是"自证"（假测量）。
#    这里从 majsoul_interceptor.py 源码里**读出**它自己算自风的公式
#    （`_get_state_summary`：`(self.my_seat - self.dealer_seat + 4) % 4`
#    + seat_wind_map），用它当独立参照，与主程序逐一对账。
#    这两份实现在**不同文件、不同作者上下文**里，且拦截器那份
#    已被实盘 45 局验证过 ⇒ 是真独立基准。
interp_src = open(INTERCEPTOR, 'r', encoding='utf-8').read()
# ★★ 必须**成对提取**：拦截器里有 3 人场（%3 + 东南西）和 4 人场（%4 + 东南西北）
#    两组 "seat_wind_map / relative_seat"。只抓"第一个匹配"会拿到 3 人场那张表，
#    拿去当 4 人场基准 ⇒ 全是假失配。⇒ 用正则把 **map 和公式抓在同一次匹配里**。
_pairs_raw = _re.findall(
    r"seat_wind_map\s*=\s*\{([^}]*)\}\s*\n\s*"
    r"relative_seat\s*=\s*\(self\.my_seat\s*-\s*self\.dealer_seat\s*\+\s*(\d+)\)\s*%\s*(\d+)",
    interp_src)
if _pairs_raw:
    # 找到 4 人场那组（mod == 4）
    _ref4 = None
    for _body, _k, _mod in _pairs_raw:
        if int(_mod) == 4:
            _ref4 = (dict(_re.findall(r"(\d+)\s*:\s*'([^']+)'", _body)),
                     int(_k), int(_mod))
    if _ref4 is None:
        ck("B5 与拦截器独立实现对照（16×4 组合全一致）", False,
           "拦截器里没解析出 4 人场那组公式")
    else:
        _map4, _k4, _mod4 = _ref4
        cross_ok = True
        cdetail = []
        for dealer in range(4):
            for my_seat in range(4):
                a = mk_app(dealer=dealer, my_seat=my_seat)
                for seat in range(4):
                    got = a._seat_wind_cn(seat)
                    ref = _map4.get(str((seat - dealer + _k4) % _mod4))
                    if got != ref:
                        cross_ok = False
                        cdetail.append("d=%d s=%d 主=%r 拦截器=%r"
                                       % (dealer, seat, got, ref))
        ck("B5 与拦截器独立实现对照（16×4 组合全一致）", cross_ok,
           "; ".join(cdetail[:4]))
else:
    ck("B5 与拦截器独立实现对照（16×4 组合全一致）", False,
       "没从拦截器源码里解析出公式/映射")

# B6 **三人场对照**：3 人麻只有东/南/西三轮（无北家），
#    轮转必须用 mod 3。基准同样取自拦截器 3 人场那组公式。
_ref3 = None
for _body, _k, _mod in _pairs_raw:
    if int(_mod) == 3:
        _ref3 = (dict(_re.findall(r"(\d+)\s*:\s*'([^']+)'", _body)),
                 int(_k), int(_mod))
if _ref3 is None:
    ck("B6 三人场与拦截器独立实现对照（3×3 全一致）", False,
       "拦截器里没解析出 3 人场那组公式")
else:
    _map3, _k3, _mod3 = _ref3
    san_ok = True
    sdetail = []
    for dealer in range(3):
        a = mk_app(dealer=dealer, my_seat=0)
        a.player_count = 3
        a.is_sanma = True
        for seat in range(3):
            got = a._seat_wind_cn(seat)
            ref = _map3.get(str((seat - dealer + _k3) % _mod3))
            if got != ref:
                san_ok = False
                sdetail.append("d=%d s=%d 主=%r 拦截器=%r" % (dealer, seat, got, ref))
    ck("B6 三人场与拦截器独立实现对照（3×3 全一致）", san_ok, "; ".join(sdetail[:3]))
    # B6b 三人场庄家恒为东（mod 3 下同样成立）
    hard3 = True
    for d in range(3):
        a = mk_app(dealer=d)
        a.player_count = 3
        a.is_sanma = True
        if a._seat_wind_cn(d) != '东':
            hard3 = False
    ck("B6b 三人场庄家座位恒为东", hard3)
    # B6c 三人场不得出现"北"（北家不存在）
    no_north = True
    for d in range(3):
        for s in range(3):
            a = mk_app(dealer=d)
            a.player_count = 3
            a.is_sanma = True
            if a._seat_wind_cn(s) == '北':
                no_north = False
    ck("B6c 三人场绝不出现'北'（北家不存在）", no_north)

# ---------------------------------------------------------------- C 降级
# C1 dealer=None ⇒ 回落 turn_manager 绝对方位
a = mk_app(player_wind='西', dealer=None, my_seat=0)
g = a._seat_wind_cn(0)
ck("C1 dealer=None ⇒ 回落 turn_manager 绝对方位", g == '西', "实际 %r" % (g,))

# C2 dealer=None 且 turn_manager 映射不可用 ⇒ 回落相对方位（不是风位）
a = mk_app(player_wind='西', dealer=None, my_seat=0)
a._build_abs_to_relative_seat_map = lambda: {}
g = a._seat_wind_cn(0)
ck("C2 turn_manager 也不可用 ⇒ 回落相对方位", g in ('我', '上家', '下家', '对家'),
   "实际 %r" % (g,))

# C3 非法 seat 不抛异常、返回 P<seat>
a = mk_app(dealer=0)
ok3 = True
d3 = []
for s in (-1, 99, None, 'x'):
    try:
        g = a._seat_wind_cn(s)
        if not isinstance(g, str):
            ok3 = False
            d3.append("%r⇒%r" % (s, g))
    except Exception as e:
        ok3 = False
        d3.append("%r 抛异常 %r" % (s, e))
ck("C3 非法 seat 返回字符串不抛异常", ok3, "; ".join(d3))
g99 = a._seat_wind_cn(99)
ck("C3b seat=99 ⇒ 'P99'", g99 == 'P99', "实际 %r" % (g99,))

# ---------------------------------------------------------------- D 真实实例
try:
    import tkinter
    real = APP.CompleteMahjongRecordEnhancedGUI()
    try:
        real.root.withdraw()
    except Exception:
        pass
    # D1 设 dealer=1 ⇒ 座位0 得"北"（用区分度样本，不是等价区的 dealer=2）
    real._dealer_seat = 1
    g = real._seat_wind_cn(0)
    ck("D1 真实实例 dealer=1 ⇒ 座位0='北'", g == '北', "实际 %r" % (g,))
    # D2 清掉 dealer 不抛
    real._dealer_seat = None
    g = real._seat_wind_cn(0)
    ck("D2 真实实例 dealer=None 返回字符串", isinstance(g, str) and len(g) > 0,
       "实际 %r" % (g,))
    # D3 seat=99
    g = real._seat_wind_cn(99)
    ck("D3 真实实例 seat=99 ⇒ 'P99'", g == 'P99', "实际 %r" % (g,))
    try:
        real.root.quit()
        real.root.destroy()
    except Exception:
        pass
except Exception:
    import traceback
    traceback.print_exc()
    ck("D 组 真实实例测试", False, "GUI 建不起来")

# ---------------------------------------------------------------- E 落盘链
# ★★ 这是杀 M3（"落盘被摘掉"）的**唯一**入口。
#    上一版探针只用 A5/A6 做**文本/AST 匹配** ⇒ 把赋值藏进 `if False:`
#    照样能过（假通过）。必须**真的调用**落盘方法并断言结果。
a = mk_app(dealer=None)
a._absorb_dealer_seat({'dealer': 2})
ck("E1 _absorb_dealer_seat({'dealer':2}) ⇒ _dealer_seat==2",
   getattr(a, '_dealer_seat', None) == 2, "实际 %r" % (getattr(a, '_dealer_seat', None),))

a = mk_app(dealer=None)
a._absorb_dealer_seat({'dealer': 9})
ck("E2 越界 dealer=9 ⇒ _dealer_seat is None",
   getattr(a, '_dealer_seat', None) is None,
   "实际 %r" % (getattr(a, '_dealer_seat', None),))

a = mk_app(dealer=None)
a._absorb_dealer_seat({})
ck("E3 缺 dealer key ⇒ _dealer_seat is None",
   getattr(a, '_dealer_seat', None) is None,
   "实际 %r" % (getattr(a, '_dealer_seat', None),))

# E4 上一局有值、本局缺 ⇒ 必须被清成 None（不许沿用上一局的庄家）
a = mk_app(dealer=3)
a._absorb_dealer_seat({})
ck("E4 上一局有值本局缺 ⇒ 必清成 None（不许沿用旧庄家）",
   getattr(a, '_dealer_seat', None) is None,
   "实际 %r" % (getattr(a, '_dealer_seat', None),))

# E5 bool 不是合法座位号（True 会被 isinstance(int) 放行 ⇒ 静默当成座位1）
a = mk_app(dealer=None)
a._absorb_dealer_seat({'dealer': True})
ck("E5 dealer=True ⇒ _dealer_seat is None（bool 不算座位号）",
   getattr(a, '_dealer_seat', None) is None,
   "实际 %r" % (getattr(a, '_dealer_seat', None),))

# E6 端到端：落盘后风位标签用新庄家
a = mk_app(dealer=None)
a._absorb_dealer_seat({'dealer': 1})
g = a._seat_wind_cn(0)
ck("E6 端到端：落盘 dealer=1 ⇒ 座位0='北'",
   g == '北', "实际 %r" % (g,))

print("=" * 60)
# ★汇总行**不要以 "PASS" 开头** —— 回归运行器用 `^[ \t]*PASS\b` 数 PASS 行，
#   "PASS=29 FAIL=0" 会被当成第 30 条 PASS ⇒ 基线对不上（假 BAD）。
print("TOTAL: PASS=%d FAIL=%d" % (NPASS, len(FAILS)))
if FAILS:
    for f in FAILS:
        print("  FAILED:", f)
sys.exit(1 if FAILS else 0)
