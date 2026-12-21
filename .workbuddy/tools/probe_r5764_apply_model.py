# -*- coding: utf-8 -*-
"""probe_r5764_apply_model.py —— 模型常量注入通道（类属性版）

为什么单独钉这个
----------------
`bb_sim2.BlackBox._apply_model` 旧实现只认 `hasattr(self.mod, k)`，
而 `RIICHI_CRAFT_TY` / `RIICHI_BIG_HAND_POT` 这类常量是**挂在 GUI 类上**的
（代码里写 `self.RIICHI_CRAFT_TY`）。于是：

    model = {'RIICHI_CRAFT_TY': True}
    → hasattr(mod, 'RIICHI_CRAFT_TY') == False
    → **静默跳过**
    → A/B 两臂跑的是同一个版本
    → Δ ≈ 0
    → 结论"这个常量没用"

这和"400 seed Δ 全 0"是同一个陷阱：**参数没生效，测具不报错。**
所以本探针要钉三件事：① 类属性也能写进去；② 写进去能被别处读到（写穿透）；
③ 真写不进去时必须留下痕迹（`unapplied`），不许静默。

★纪律★
  · 用 `SimpleNamespace` 当 self，不用 MagicMock（MagicMock 的 hasattr
    永远为 True，会把"找不到"这条路径整个吃掉 ⇒ 变异体杀不掉）。
  · A9/A10 走真实模块（`日麻记牌器增强版.py`），因为这条 bug 的根因
    就在真实模块的属性挂载位置上。
  · 源码文本断言前先剥注释（踩过：注释里写着旧字符串会假绿）。

用法：python probe_r5764_apply_model.py
"""
import ast
import importlib.util
import io
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
MK_PATH = os.path.join(ROOT, '日麻记牌器增强版.py')
# ★支持 argv 覆盖★ 变异测试要把变异体当参数传进来（否则变异体跑的是
# 原文件 ⇒ "全绿"是假的）。
SIM_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'bb_sim2.py')
ARENA_PATH = (sys.argv[2] if len(sys.argv) > 2
              else os.path.join(HERE, 'bb_arena.py'))

PASS = FAIL = 0


def ck(name, cond, extra=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  PASS  %s  %s' % (name, extra))
    else:
        FAIL += 1
        print('  FAIL  %s  %s' % (name, extra))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


print('=' * 78)
print('probe_r5764_apply_model —— 常量注入通道（类属性 / 静默失败）')
print('=' * 78)

# ── 用假的 self 拿到三个未绑定方法，避免建 Tk ────────────────
S = load(SIM_PATH, 'bb_sim2_probe')
BB = S.BlackBox
_owner = BB._model_owner
_apply = BB._apply_model
_restore = BB._restore_model


class FakeClass(object):
    CLS_A = 'cls-old'
    CLS_B = 111


class FakeInst(object):
    INST_A = 'inst-old'


fake_mod = types.SimpleNamespace(MOD_A='mod-old', MOD_B=7,
                                 CompleteMahjongRecordEnhancedGUI=FakeClass)


def mk_self(**kw):
    o = types.SimpleNamespace(mod=fake_mod, unapplied=[], app=None)
    for k, v in kw.items():
        setattr(o, k, v)
    return o


print('\n【A】_model_owner 的查找顺序')
o = mk_self()
ow, kind = _owner(o, 'MOD_A')
ck('A1 模块级优先', ow is fake_mod and kind == 'module', '[%s]' % kind)
ow, kind = _owner(o, 'CLS_A')
ck('A2 模块没有、类有 ⇒ 返回类', ow is FakeClass and kind.startswith('class:'),
   '[%s]' % kind)
ow, kind = _owner(o, 'NOPE_X')
ck('A3 到处都没有 ⇒ (None, "")', ow is None and kind == '', '[%r %r]' % (ow, kind))
o2 = mk_self(app=types.SimpleNamespace(INST_A='inst-old'))
ow, kind = _owner(o2, 'INST_A')
ck('A4 只在实例上 ⇒ 返回实例', kind == 'instance', '[%s]' % kind)

# ★A5：第二个类也要能查到★
#   只测第一个类的话，"循环被改成只试第一个"这种退化会全绿（变异体 M2 存活过）。
class FakeOverlay(object):
    OVL_A = 'ovl-old'


mod2 = types.SimpleNamespace(MOD_A='mod-old',
                             CompleteMahjongRecordEnhancedGUI=FakeClass,
                             MajsoulMiniOverlay=FakeOverlay)
o3 = types.SimpleNamespace(mod=mod2, unapplied=[], app=None)
ow, kind = _owner(o3, 'OVL_A')
ck('A5 只挂在第二个类上也能查到', ow is FakeOverlay and kind.endswith('MajsoulMiniOverlay'),
   '[%s]' % kind)

print('\n【B】_apply_model 的写入与快照')
o = mk_self()
snap = _apply(o, {'MOD_A': 'mod-new', 'CLS_A': 'cls-new'})
ck('B1 模块级写穿透', fake_mod.MOD_A == 'mod-new', '[%s]' % fake_mod.MOD_A)
ck('B2 类属性写穿透', FakeClass.CLS_A == 'cls-new', '[%s]' % FakeClass.CLS_A)
ck('B3 快照是 (owner, 旧值) 二元组',
   isinstance(snap.get('CLS_A'), tuple) and snap['CLS_A'][0] is FakeClass
   and snap['CLS_A'][1] == 'cls-old', '[%r]' % (snap.get('CLS_A'),))
ck('B4 快照记的是旧值不是新值', snap['MOD_A'][1] == 'mod-old', '[%r]' % (snap['MOD_A'][1],))

print('\n【C】_restore_model 的回填')
_restore(o, snap)
ck('C1 模块级复原', fake_mod.MOD_A == 'mod-old', '[%s]' % fake_mod.MOD_A)
ck('C2 类属性复原', FakeClass.CLS_A == 'cls-old', '[%s]' % FakeClass.CLS_A)
o = mk_self()
_restore(o, {'MOD_B': 9})            # 旧格式（纯值）
ck('C3 兼容旧快照格式（裸值）', fake_mod.MOD_B == 9, '[%d]' % fake_mod.MOD_B)
_restore(o, None)
ck('C4 空快照不炸', True)

print('\n【D】写不进去时**必须留痕**（不许静默）')
o = mk_self()
snap = _apply(o, {'MOD_A': 'x', 'NOPE_X': 1, 'NOPE_Y': 2})
ck('D1 找不到的键进 unapplied',
   sorted(o.unapplied) == ['NOPE_X', 'NOPE_Y'], '[%r]' % (o.unapplied,))
ck('D2 找得到的键照常生效', fake_mod.MOD_A == 'x', '[%s]' % fake_mod.MOD_A)
ck('D3 快照里不含没写进去的键', 'NOPE_X' not in (snap or {}), '[%r]' % (list(snap or {}),))

# ★D4：属性存在但 setattr 抛异常★（只读属性 / 冻结类 / property 无 setter）
#   这条专治"except: pass"式退化 —— 写失败却当成功，比不写更坏。
class _Meta(type):
    def __setattr__(cls, k, v):
        raise RuntimeError('frozen')


class _Frozen(object, metaclass=_Meta):
    CLS_F = 1


mod_f = types.SimpleNamespace(CompleteMahjongRecordEnhancedGUI=_Frozen)
o_f = types.SimpleNamespace(mod=mod_f, unapplied=[], app=None)
snap_f = _apply(o_f, {'CLS_F': 99})
ck('D4 setattr 抛异常 ⇒ 必须记进 unapplied', 'CLS_F' in o_f.unapplied,
   '[%r]' % (o_f.unapplied,))
ck('D5 且不能留在快照里（不是"改成功了"）', 'CLS_F' not in (snap_f or {}),
   '[%r]' % (list(snap_f or {}),))

print('\n【E】真实模块：这条 bug 的根因位置')
MK = load(MK_PATH, 'MK_probe')
G = MK.CompleteMahjongRecordEnhancedGUI
ck('E1 模块级**没有** RIICHI_CRAFT_TY（根因）',
   not hasattr(MK, 'RIICHI_CRAFT_TY'))
ck('E2 类上**有** RIICHI_CRAFT_TY（所以旧实现才会静默跳过）',
   hasattr(G, 'RIICHI_CRAFT_TY'), '[%r]' % (getattr(G, 'RIICHI_CRAFT_TY', 'MISSING'),))

o5 = types.SimpleNamespace(mod=MK, unapplied=[], app=None)
_old = getattr(G, 'RIICHI_CRAFT_TY')
snap5 = _apply(o5, {'RIICHI_CRAFT_TY': (not _old)})
ck('E3 修好后能写进真实类', getattr(G, 'RIICHI_CRAFT_TY') == (not _old),
   '[%r]' % (getattr(G, 'RIICHI_CRAFT_TY'),))
ck('E4 且没有记成 unapplied', o5.unapplied == [], '[%r]' % (o5.unapplied,))
_restore(o5, snap5)
ck('E5 回填后与原始值一致', getattr(G, 'RIICHI_CRAFT_TY') == _old,
   '[%r]' % (getattr(G, 'RIICHI_CRAFT_TY'),))

print('\n【F】源码结构（防退回静默版）')
src = io.open(SIM_PATH, encoding='utf-8').read()
tree = ast.parse(src)
for node in ast.walk(tree):                       # 先剥 docstring/注释
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                         ast.Module)) and node.body:
        f = node.body[0]
        if isinstance(f, ast.Expr) and isinstance(f.value, ast.Constant) \
                and isinstance(f.value.value, str):
            node.body = node.body[1:] or [ast.Pass()]
code = ast.unparse(tree) if hasattr(ast, 'unparse') else src

ck('F1 _apply_model 里不再有 `hasattr(self.mod, k)` 单点判断',
   'hasattr(self.mod, k)' not in code)
ck('F2 保留了 unapplied 留痕',
   'unapplied' in code and 'self.unapplied.append(k)' in code)
ck('F3 _model_owner 是 BlackBox 的直接方法（不是被误插进别的函数体）',
   any(isinstance(n, ast.ClassDef) and n.name == 'BlackBox'
       and any(isinstance(c, ast.FunctionDef) and c.name == '_model_owner'
               for c in n.body) for n in ast.parse(src).body))
ck('F4 _restore_model 会还原类属性（引用快照里的 owner）',
   '_restore_model' in code and 'setattr(owner, k, v)' in code)

arena_src = io.open(ARENA_PATH, encoding='utf-8').read()
_arena_tree = ast.parse(arena_src)
ck("F5 bb_arena 的行里带 unapplied 字段",
   "'unapplied':" in arena_src or '"unapplied":' in arena_src)
ck('F6 bb_arena 有"常量没写进去 ⇒ 作废"的判据',
   '本轮数字不可用' in arena_src and 'unapplied' in arena_src)
ck('F7 且判定的作废分支字符串在位（不是只留打印）',
   '没能写进去，两臂可能是同一版本' in arena_src)

print('\n' + '=' * 78)
print('汇总: %d PASS / %d FAIL' % (PASS, FAIL))
print('=' * 78)
sys.exit(1 if FAIL else 0)
